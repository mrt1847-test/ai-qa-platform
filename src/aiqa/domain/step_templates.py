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
            if check.kind not in {'text','visual','visible','enabled','exists'}:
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
    return _definition(definition.steps[first:first+len(ids)], definition.variables)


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
    pos = _block(definition,ids)
    old = _revision(c,project,template,row[0])['body']
    expected = _expand(old,json.loads(row[2]),definition.variables)
    actual = definition.steps[pos:pos+len(ids)]
    if _definition(actual,definition.variables) != _definition(expected,definition.variables):
        raise StaleHead('block edited')
    for step in actual:
        _require_check_kept(definition,step.id)
        if step.id in definition.path_policy.must_use or step.id in definition.path_policy.forbidden:
            raise ValueError('referenced step cannot be replaced')
    return pos, len(ids)


def apply_template(actor, case, request, key):
    if not actor.project_scope or not key or len(key)>128 or type(request) is not dict:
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
            block = _expand(document['body'],request['mapping'],definition.variables)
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
