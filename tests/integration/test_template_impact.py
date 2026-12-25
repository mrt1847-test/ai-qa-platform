"""Only an explicit update creates a new draft, even with shared templates."""
from dataclasses import replace

import pytest

from aiqa.domain.versions import StaleHead, _stored_definition, save_case_revision
from aiqa.domain.step_templates import apply_template, template_library
from test_step_templates import context, publish, insert


def test_preview_and_selective_update_with_partial_conflict(context):
    store, actor, source, revision, _ = context
    doc, request = publish(context)
    first, _, first_use = insert(context, doc, 'A')
    second, _, second_use = insert(context, doc, 'B')
    template = doc['template_id']
    head_a = _stored_definition(actor,first)[1]
    head_b = _stored_definition(actor,second)[1]
    apply_template(actor, source.case_id, dict(request,template_id=template,revision=1,
                   step_ids=['s1']), 'publish-2')
    preview = template_library(actor, source.case_id, template, 2)
    assert _stored_definition(actor,first)[1] == head_a and _stored_definition(actor,second)[1] == head_b
    assert {r['name'] for r in preview['uses']} == {'A','B'}
    assert all(r['kind']=='draft' and r['revision']==1 and r['can_update'] for r in preview['uses'])
    assert preview['selected']['body']['variables'] == ['product']
    assert preview['previous']['1']['steps'][1]['instruction'] == '상세 열기'
    definition, _, settings, _ = _stored_definition(actor, second)
    newer = save_case_revision(actor,second,replace(revision,definition=definition,settings=settings),head_b)
    def update(case, head, use, key):
        return apply_template(actor,case,dict(action='update_template',template_id=template,revision=2,
            expected_head=str(head),use=use['version_id'],hash=preview['selected']['hash'],
            mapping={'product':'item'}),key)
    receipt = update(first,head_a,first_use,'a')
    with pytest.raises(StaleHead):
        update(second,head_b,second_use,'b')
    assert update(first,head_a,first_use,'a')['replayed']
    assert str(_stored_definition(actor,first)[1]) == receipt['version_id']
    assert len(_stored_definition(actor,first)[0].steps) == 2
    assert _stored_definition(actor,second)[1] == newer.id
    remaining = template_library(actor,second,template,2)['uses']
    assert [(r['name'], r['revision']) for r in remaining] == [('A',2),('B',1)]
    update(second,newer.id,second_use,'retry-b')
    assert not any(r['can_update'] for r in template_library(actor,second,template,2)['uses'])
    with store.read_transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM approval_events").fetchone()[0] == 0
        assert not c.execute("""SELECT 1 FROM case_versions v JOIN step_template_uses u
            ON v.version_id=u.version_id WHERE v.replay_package_id IS NOT NULL
            OR v.source_manifest_id IS NOT NULL OR v.recorded_steps_json != '[]'""").fetchone()


def test_template_does_not_export_secret_reference_or_protected_check(context):
    from aiqa.domain.step_templates import _selected
    from aiqa.contracts.cases import CheckSpec, PathPolicy
    definition = context[3].definition
    step = replace(definition.steps[0], instruction='입력 {{account}}')
    with pytest.raises(ValueError):
        _selected(replace(definition, variables={'account':'x'}, secret_refs={'account':'ref'}, steps=(step,)), ['s1'])
    step = replace(step, instruction='확인', expected=(CheckSpec('e','text','확인'),))
    with pytest.raises(ValueError):
        _selected(replace(definition, steps=(step,), path_policy=PathPolicy(('e',),())), ['s1'])


def test_impact_keeps_selected_approved_and_suite_versions_separate():
    import sqlite3
    import json
    from aiqa.domain.step_templates import _impact
    c = sqlite3.connect(':memory:')
    c.executescript("""
        CREATE TABLE automation_cases(project_id,case_id,name,latest_draft_version_id,current_approval_id);
        CREATE TABLE approval_events(project_id,case_id,approval_id,event_kind,case_version_id);
        CREATE TABLE suites(project_id,suite_id,name,head_version_id,archived_at);
        CREATE TABLE suite_entries(project_id,suite_version_id,case_id,case_version_id);
        CREATE TABLE suite_versions(project_id,suite_id,suite_version_id);
        CREATE TABLE case_versions(project_id,case_id,version_id,definition_json);
        CREATE TABLE step_template_uses(project_id,case_id,version_id,revision,step_ids,variables,template_id);
        INSERT INTO automation_cases VALUES ('p','c','my case','head','approved'),
            ('p','other','unrelated','head',NULL),('q','c','foreign','head','approved');
        INSERT INTO approval_events VALUES ('p','c','approved','approved','tested');
        INSERT INTO suites VALUES ('p','s','release','live',NULL);
        INSERT INTO suite_versions VALUES ('p','s','live'),('p','s','old');
        INSERT INTO suite_entries VALUES ('p','live','c','pinned'),('p','old','c','tested');
        INSERT INTO step_template_uses VALUES ('p','c','draft',1,'["shared"]','{}','t');
    """)
    doc = json.dumps({'steps':[{'id':'shared','instruction':'visit','expected':[]} ]})
    c.executemany("INSERT INTO case_versions VALUES (?,?,?,?)",
                  [('p','c',v,doc) for v in ['head','tested','pinned']]+[('p','other','head',doc),('q','c','head',doc)])
    rows,_ = _impact(c,'p','t',1)
    assert {(r['kind'],r['head'],r['suite']) for r in rows} == {
        ('draft','head',''),('approved','tested',''),('suite','pinned','release')}
    assert all(r['name']=='my case' and not r['can_update'] for r in rows)
    assert not _impact(c,'q','t',1)[0]
    c.close()
