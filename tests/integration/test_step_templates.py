from dataclasses import replace
from uuid import uuid4

import pytest
from aiqa.contracts.cases import StepSpec, CheckSpec
from aiqa.domain.versions import save_case_revision, create_case, _stored_definition, StaleHead
from aiqa.domain.step_templates import apply_template, _revision, _selected
from test_review_domain import context


def publish(context):
    store, actor, case, revision, version = context
    steps = (StepSpec('s1','검색 {{product}}',(CheckSpec('e1','text','결과 {{product}}'),)),
             StepSpec('s2','상세 열기',()))
    definition = replace(revision.definition, steps=steps,variables={'product':'not copied'})
    head = save_case_revision(actor,case.case_id,replace(revision,definition=definition),version.id)
    body = dict(action='publish_template',template_id='',revision=0,expected_head=str(head.id),
                name='상품 조회',step_ids=['s1','s2'])
    result = apply_template(actor,case.case_id,body,'publish')
    with store.read_transaction() as c:
        doc = _revision(c,str(actor.project_scope),result['template_id'],1)
    return doc, body


def insert(context, doc, name):
    store, actor, _, revision, _ = context
    target = create_case(actor,name,None)
    draft = replace(revision,definition=replace(revision.definition,variables={'item':'keep'}))
    head = save_case_revision(actor,target.case_id,draft,None)
    payload = dict(action='insert_template', template_id=doc['template_id'], revision=1,
                   expected_head=str(head.id),mapping={'product':'item'}, hash=doc['hash'])
    result = apply_template(actor,target.case_id,payload,'insert-'+name)
    return target.case_id, payload, result


def test_independent_insertions_have_fresh_ids_and_no_recording(context):
    store, actor, case, _, _ = context
    doc, body = publish(context)
    assert 'not copied' not in str(doc) and 'tap' not in str(doc)
    assert apply_template(actor,case.case_id,body,'publish')['replayed']
    ids = set()
    for name in ['one','two']:
        target, payload, result = insert(context,doc,name)
        assert apply_template(actor,target,payload,'insert-'+name)['version_id'] == result['version_id']
        definition, version, _, recorded = _stored_definition(actor,target)
        assert str(version)==result['version_id'] and not recorded and len(definition.steps)==3
        step = definition.steps[1]
        assert step.instruction == '검색 {{item}}' and step.expected[0].expected == '결과 {{item}}'
        assert step.id not in ids and step.expected[0].id not in ids
        ids.update((step.id,step.expected[0].id))
        with pytest.raises(StaleHead):
            apply_template(actor,target,payload,'different-'+name)
        with pytest.raises(ValueError):
            apply_template(actor,target,dict(payload,expected_head=str(version),mapping={'product':'missing'}),'ref'+name)
    with store.read_transaction() as c, pytest.raises(ValueError):
        _revision(c,str(uuid4()),doc['template_id'],1)


@pytest.mark.parametrize('bad', ['password=private', 'session id copied','adb shell input', 'login.png',
                                 'token=abc','{{missing}}','eval(code)','{{secret}}','admin@example.com'])
def test_template_rejects_sensitive_executable_and_unbound_text(bad):
    from types import SimpleNamespace
    definition = SimpleNamespace(steps=(StepSpec('id',bad,()),),variables={})
    with pytest.raises(ValueError):
        _selected(definition,['id'])
