"""Immutable logical procedures, never recorded instructions or account values."""
from dataclasses import replace
import json
import re
from uuid import UUID, uuid4

from aiqa.contracts.cases import CaseRevisionInput, StepSpec, CheckSpec
from aiqa.domain.hashing import canonical_hash, SCHEMA_VERSION
from aiqa.domain.projects import require_project_capability
from aiqa.domain.versions import (StaleHead, _bound_store, _stored_definition,
                                  _require_check_kept, save_case_revision)
from aiqa.store.models import Transaction

_VAR = re.compile(r'\{\{([A-Za-z_가-힣][\w]{0,47})\}\}')
_FORBIDDEN = re.compile(
    r'password|passcode|비밀\s*번호|비번|세션|session|authorization|bearer|cookie|api[_ -]?key|'
    r'secret|token|otp\b|credential|https?://|file:|[/\\]|<[^>]+>|[{};]|'
    r'\w+\s*\(|(?:\.apk|\.png|\.har|\.mp4|\.zip)\b|(?:^|\s)(?:adb|curl|powershell|eval|import|exec|select)\s|'
    r'[\w.+-]+@[\w.-]+|(?:sk-|key_)\S+|\d{10,}|[\x00-\x1f]', re.I)


def _text(value, variables, *, name=False):
    if type(value) is not str or not value.strip() or len(value) > (80 if name else 800):
        raise ValueError('invalid procedure text')
    for key in _VAR.findall(value):
        if name or _FORBIDDEN.search(key):
            raise ValueError('invalid variable')
        variables.add(key)
    if _FORBIDDEN.search(_VAR.sub('', value)):
        raise ValueError('sensitive or executable content')
    return value.strip()


def _definition(steps, variables):
    keys, body = set(), []
    for step in steps:
        if step.point is not None or len(step.expected) > 20:
            raise ValueError('logical steps only')
        checks = []
        for check in step.expected:
            if check.kind not in {'text','visual','visible','enabled','exists','state'}:
                raise ValueError('unsupported check')
            checks.append(dict(kind=check.kind, expected=_text(check.expected,keys)))
        body.append(dict(instruction=_text(step.instruction,keys), expected=checks))
    if keys - set(variables):
        raise ValueError('unresolved input')
    return dict(schema='procedure-v1', steps=body, variables=sorted(keys))


def _selected(definition, ids):
    if type(ids) is not list or not 1 <= len(ids) <= 50:
        raise ValueError('invalid selection')
    all_ids = [s.id for s in definition.steps]
    first = all_ids.index(ids[0])
    if all_ids[first:first+len(ids)] != ids:
        raise ValueError('select consecutive steps')
    chosen = definition.steps[first:first+len(ids)]
    body = _definition(chosen, definition.variables)
    if set(body['variables']).intersection(getattr(definition, 'secret_refs', {})):
        raise ValueError('secret reference cannot be exported')
    policy = getattr(definition, 'path_policy', None)
    if policy:
        constraints = set(policy.must_use) | set(policy.forbidden)
        if any(step.id in constraints or any(ch.id in constraints or ch.expected in constraints
                                             for ch in step.expected) for step in chosen):
            raise ValueError('case-specific path constraint')
    return body


def _revision(c, project, template, rev):
    if type(rev) is not int or rev < 1:
        raise ValueError('revision required')
    row = c.execute("""SELECT name,body,content_hash FROM step_template_versions
        WHERE project_id=? AND template_id=? AND revision=?""",(project,template,rev)).fetchone()
    if not row:
        raise ValueError('unknown revision')
    body = json.loads(row[1])
    version = dict(template_id=template, revision=rev, name=row[0], body=body)
    if canonical_hash(version,SCHEMA_VERSION) != row[2]:
        raise ValueError('invalid stored definition')
    return {**version,'hash':row[2]}


def _expand(body, mapping, variables):
    if type(mapping) is not dict or set(mapping) != set(body['variables']):
        raise ValueError('incomplete mapping')
    for destination in mapping.values():
        if (type(destination) is not str or not _VAR.fullmatch('{{'+destination+'}}')
                or _FORBIDDEN.search(destination) or destination not in variables):
            raise ValueError('unresolved mapping')
    def render(value):
        return _VAR.sub(lambda m: '{{'+mapping[m[1]]+'}}', value)
    return tuple(StepSpec(str(uuid4()), render(step['instruction']),
                 tuple(CheckSpec(str(uuid4()), check['kind'], render(check['expected']))
                       for check in step['expected'])) for step in body['steps'])


def _ids(steps):
    return [s.id for s in steps]


def _block(definition, ids):
    existing = _ids(definition.steps)
    if not ids or ids[0] not in existing:
        raise StaleHead('block missing')
    pos = existing.index(ids[0])
    if existing[pos:pos+len(ids)] != ids:
        raise StaleHead('block edited')
    return pos


def _previous(c, project, case, use, template, revision, definition):
    row = c.execute("""SELECT revision,step_ids,variables FROM step_template_uses
        WHERE project_id=? AND case_id=? AND version_id=? AND template_id=?""",
        (project,str(case),use,template)).fetchone()
    if not row or revision <= row[0]:
        raise ValueError('invalid update')
    ids = json.loads(row[1])
    old = _revision(c,project,template,row[0])['body']
    return _require_unchanged(definition,ids,old,json.loads(row[2]))


def _require_unchanged(definition,ids,old,mapping):
    pos = _block(definition,ids)
    expected = _expand(old,mapping,_inputs(definition))
    actual = definition.steps[pos:pos+len(ids)]
    if _definition(actual,definition.variables) != _definition(expected,definition.variables):
        raise StaleHead('block edited')
    for step in actual:
        _require_check_kept(definition,step.id)
        if (step.id in definition.path_policy.must_use or step.id in definition.path_policy.forbidden
                or any(ch.id in definition.path_policy.forbidden or ch.expected in definition.path_policy.forbidden
                       for ch in step.expected)):
            raise ValueError('referenced step cannot be replaced')
    return pos, len(ids)


def apply_template(actor, case, request, key):
    if not actor.project_scope or type(key) is not str or not key.strip() or len(key)>128 or type(request) is not dict:
        raise ValueError('invalid request')
    project, who = str(actor.project_scope), str(actor.actor_id)
    operation = request.get('action')
    common = {'action','expected_head','template_id','revision'}
    publish = operation == 'publish_template'
    if operation not in ('publish_template','insert_template','update_template'):
        raise ValueError('invalid operation')
    fields = {'step_ids','name'} if publish else {'mapping','hash'}
    if operation == 'update_template':
        fields.add('use')
    if set(request) != common | fields:
        raise ValueError('unexpected fields')
    fingerprint = canonical_hash([str(case),request],SCHEMA_VERSION)
    with _bound_store().transaction() as c:
        require_project_capability(Transaction(c),actor,actor.project_scope,'step_templates')
        for table in ('step_template_versions','step_template_uses'):
            prior = c.execute(f"""SELECT request_hash,template_id,revision,version_id FROM {table}
                WHERE project_id=? AND actor_id=? AND request_key=?""",(project,who,key)).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    raise StaleHead('idempotency conflict')
                return dict(template_id=prior[1],revision=prior[2],version_id=prior[3],replayed=True)
        loaded = _stored_definition(actor,case,transaction=c)
        if not loaded or str(loaded[1]) != request['expected_head']:
            raise StaleHead('draft changed')
        definition, head, settings, _ = loaded
        template, rev = request['template_id'], request['revision']
        if type(template) is not str or type(rev) is not int:
            raise ValueError('invalid reference')
        if template:
            template = str(UUID(template))
        if publish:
            name = _text(request['name'],set(),name=True)
            body = _selected(definition,request['step_ids'])
            if not template and rev == 0:
                template = str(uuid4())
            elif not template or rev < 1 or c.execute("""SELECT MAX(revision) FROM step_template_versions
                    WHERE project_id=? AND template_id=?""",(project,template)).fetchone()[0] != rev:
                raise StaleHead('template changed')
            rev += 1
            digest = canonical_hash(dict(template_id=template,revision=rev,name=name,body=body), SCHEMA_VERSION)
            c.execute("""INSERT INTO step_template_versions(project_id,template_id,revision,name,body,
                content_hash,case_id,version_id,actor_id,request_key,request_hash)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (project,template,rev,name,json.dumps(body,ensure_ascii=False),digest,str(case),str(head),who,key,fingerprint))
            version = head
        else:
            document = _revision(c,project,template,rev)
            if request['hash'] != document['hash']:
                raise StaleHead('template changed')
            block = _expand(document['body'],request['mapping'],_inputs(definition))
            pos, size = len(definition.steps), 0
            if operation == 'update_template':
                if type(request['use']) is not str:
                    raise ValueError('use required')
                pos, size = _previous(c,project,case,request['use'],template,rev,definition)
            steps = definition.steps[:pos] + block + definition.steps[pos+size:]
            if len(steps)>200:
                raise ValueError('too many steps')
            view = save_case_revision(actor,case,CaseRevisionInput(replace(definition,steps=steps),
                settings,recorded_steps=(),parent_version_id=head,reason=operation),head,transaction=c)
            version = view.id
            c.execute("""INSERT INTO step_template_uses(project_id,template_id,revision,case_id,
                version_id,step_ids,variables,actor_id,request_key,request_hash) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (project,template,rev,str(case),str(version),json.dumps(_ids(block)),json.dumps(request['mapping']),
                 who,key,fingerprint))
        return dict(template_id=template,revision=rev,version_id=str(version),replayed=False)


def _inputs(definition):
    return {key for key in definition.variables if key not in definition.secret_refs
            and _VAR.fullmatch('{{'+key+'}}') and not _FORBIDDEN.search(key)}


def template_library(actor, case, template=None, revision=None):
    """Read an operator's project library. Never return a variable value or raw case document."""
    from aiqa.domain.versions import CaseNotFound
    project = str(actor.project_scope)
    with _bound_store().read_transaction() as c:
        require_project_capability(Transaction(c),actor,actor.project_scope,'step_templates')
        loaded = _stored_definition(actor,case,transaction=c)
        if not loaded:
            raise CaseNotFound('draft missing')
        data = dict(head=str(loaded[1]), variables=sorted(_inputs(loaded[0])))
        if not template:
            rows = c.execute("""SELECT template_id,revision,name FROM step_template_versions
                WHERE project_id=? ORDER BY template_id,revision DESC""",(project,)).fetchall()
            data['versions'] = [dict(template_id=t, revision=r, name=n) for t,r,n in rows]
            return data
        template = str(UUID(template))
        data['selected'] = _revision(c,project,template,revision)
        data['uses'], data['previous'] = _impact(c,project,template,revision)
        return data


def _impact(c,project,template,revision):
    from aiqa.domain.versions import definition_from_document
    # Check actual IDs in each live head, not just the historical insertion revision.
    uses = {}
    for case, origin, rev, ids, variables in c.execute("""
        SELECT case_id, version_id, revision, step_ids, variables FROM step_template_uses
        WHERE project_id=? AND template_id=?""", (project,template)).fetchall():
        uses.setdefault(case,[]).append((origin,rev,json.loads(ids),json.loads(variables)))
    if not uses:
        return [], {}
    rows = c.execute("""
        WITH current_versions AS (
            SELECT project_id,case_id,latest_draft_version_id AS version_id,'draft' AS kind,'' AS suite
            FROM automation_cases WHERE project_id=?
            UNION ALL
            SELECT a.project_id,a.case_id,a.case_version_id,'approved',''
            FROM automation_cases c JOIN approval_events a ON a.project_id=c.project_id
                AND a.case_id=c.case_id AND a.approval_id=c.current_approval_id
            WHERE c.project_id=? AND a.event_kind='approved'
            UNION ALL
            SELECT e.project_id,e.case_id,e.case_version_id,'suite',s.name FROM suite_entries e
            JOIN suite_versions sv ON e.project_id=sv.project_id AND e.suite_version_id=sv.suite_version_id
            JOIN suites s ON sv.project_id=s.project_id AND sv.suite_id=s.suite_id
                AND sv.suite_version_id=s.head_version_id
            WHERE e.project_id=? AND s.archived_at IS NULL
        )
        SELECT DISTINCT h.case_id,c.name,h.kind,h.suite,v.version_id,v.definition_json
        FROM current_versions h JOIN case_versions v ON v.project_id=h.project_id AND v.case_id=h.case_id
            AND v.version_id=h.version_id
        JOIN automation_cases c ON c.project_id=h.project_id AND c.case_id=h.case_id
        WHERE EXISTS (SELECT 1 FROM step_template_uses u WHERE u.project_id=h.project_id
                      AND u.case_id=h.case_id AND u.template_id=?)
        ORDER BY c.name,h.case_id,h.kind,h.suite""",(project,project,project,template)).fetchall()
    output, previous = [], {}
    for case,name,kind,suite,version,raw in rows:
        definition = definition_from_document(json.loads(raw))
        present = set(_ids(definition.steps))
        for origin,rev,ids,mapping in uses[case]:
            if not present.intersection(ids):
                continue
            editable = kind == 'draft' and rev < revision
            if editable:
                if str(rev) not in previous:
                    previous[str(rev)] = _revision(c,project,template,rev)['body']
                try:
                    _require_unchanged(definition, ids, previous[str(rev)], mapping)
                except (ValueError, StaleHead):
                    editable = False
            output.append(dict(case_id=case,name=name,kind=kind,suite=suite,revision=rev,
                               use=origin,head=version,can_update=editable,
                               variables=sorted(_inputs(definition)) if editable else [],
                               mapping=mapping if editable else {}))
    return output,previous
