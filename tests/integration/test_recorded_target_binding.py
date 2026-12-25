"""Real trace codec, synthetic app hierarchy and screenshot. No device/model."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from aiqa.recording.mobile_agent_frames import FrameDrift, recorded_tap_binding
from aiqa.replay.android_native_trace import native_event, parse_native_trace, compile_native_source, SCHEMA
from aiqa.replay.android_plan import TypedAndroidAction, PlanRejected
from aiqa.replay.readiness import readiness_condition
from test_rx_34 import _observation

PACKAGE = 'com.example.app'
TAP = TypedAndroidAction('tap', x=25, y=50)


def screen(*, x=10, product='item Red', name='details', duplicate=False, overlay='', flags='', app=PACKAGE):
    button = (f'<node package="{app}" resource-id="{app}:id/{name}" class="android.widget.Button" '
              f'clickable="true" enabled="true" bounds="[{x},40][{x+30},60]" text="Details" {flags}/>')
    xml = (f'<hierarchy rotation="0"><node package="{app}" resource-id="{app}:id/product_row" '
           f'class="android.view.ViewGroup" bounds="[0,0][100,100]">'
           f'<node package="{app}" resource-id="{app}:id/title" text="{product}"/>'
           f'{button}{button if duplicate else ""}</node>{overlay}</hierarchy>')
    return replace(_observation(), dom=xml)


def event_for(frame, action=TAP):
    binding = recorded_tap_binding(frame, frame, action, PACKAGE)
    return native_event(action, frame, action_id='step-1', line=1,
                        readiness=readiness_condition(frame.png, action), target_binding=binding)


def encode(event):
    return json.dumps(dict(schema=SCHEMA, native_action_count=1, events=[event]))


def test_recorded_tap_keeps_only_selector_and_pinned_hashes():
    frame = screen()
    event = event_for(frame)
    pin = parse_native_trace(encode(event))[0].target_binding
    assert pin['resource'] == 'details' and pin['mode'] == 'element'
    assert pin['image'] == 'sha256:' + sha256(frame.png).hexdigest()
    assert not any(text in encode(event) for text in ('item Red', 'Details', '<node', '<hierarchy'))
    assert recorded_tap_binding(frame, frame, replace(TAP, kind='text'), PACKAGE) is None
    with pytest.raises(FrameDrift):
        recorded_tap_binding(frame, screen(product='item Blue'), TAP, PACKAGE)


@pytest.mark.parametrize('change', [dict(name=''), dict(duplicate=True), dict(flags='password="true"'),
                                     dict(name='user123456789'), dict(app='com.other.app')])
def test_untrusted_selector_never_grants_movement(change):
    frame = screen(**change)
    assert recorded_tap_binding(frame, frame, TAP, PACKAGE) is None


def test_binding_changes_the_sealed_package_and_is_not_backfilled():
    event = event_for(screen())
    def source(mapping):
        digest = sha256(mapping.encode()).hexdigest()
        return SimpleNamespace(manifest_id=manifest, body_hash='original', action_mapping=mapping,
                               source_artifact_hashes=json.dumps([digest]))
    manifest = uuid4()
    original = source(encode(event))
    bound = compile_native_source(original)
    old = dict(event)
    old.pop('target_binding')
    legacy = source(encode(old))
    old_hash = compile_native_source(legacy).body_hash
    assert parse_native_trace(legacy.action_mapping)[0].target_binding is None
    assert old_hash != bound.body_hash and old_hash == compile_native_source(legacy).body_hash
    event['target_binding']['resource'] = 'delete'
    with pytest.raises(PlanRejected):
        parse_native_trace(encode(event))
    with pytest.raises(PlanRejected):
        compile_native_source(SimpleNamespace(**{**vars(original), 'action_mapping': legacy.action_mapping}))


def review_example():
    import sqlite3
    from aiqa.recording.review_manifest import replay_permissions
    c = sqlite3.connect(':memory:')
    c.executescript("""
        CREATE TABLE automation_cases(project_id,case_id,current_approval_id);
        CREATE TABLE approval_events(project_id,case_id,approval_id,case_version_id,event_kind);
        CREATE TABLE case_versions(project_id,case_id,version_id,source_manifest_id);
        CREATE TABLE recording_manifests(project_id,case_id,manifest_id,action_mapping);
        INSERT INTO automation_cases VALUES ('p','c','a');
        INSERT INTO approval_events VALUES ('p','c','a','old','approved');
        INSERT INTO case_versions VALUES ('p','c','old','m1'),('p','c','new','m2');
    """)
    event = event_for(screen())
    old = dict(event)
    old.pop('target_binding')
    c.executemany("INSERT INTO recording_manifests VALUES ('p','c',?,?)",
                  [('m1', encode(old)), ('m2', encode(dict(event,wait_limit_seconds=8)))])
    assert replay_permissions(c, 'p', 'other', 'new') == []
    result = replay_permissions(c, 'p', 'c', 'new')
    c.close()
    return result


def test_review_shows_policy_change_without_source_text():
    from pathlib import Path
    import jinja2
    html = Path('src/aiqa/web/templates/case_review.html').read_text('utf8')
    fragment = html[html.index('{% if replay_permissions %}'):html.index('<div class="review-workspace">')]
    output = jinja2.Template(fragment, autoescape=True).render(replay_permissions=review_example())
    assert '기존 승인본 · 고정 좌표' in output and '요소 이동 허용' in output and '최대 8초' in output
    assert 'item Red' not in output
    return_none = jinja2.Template(fragment).render(replay_permissions=[])
    assert not return_none.strip()


def test_sealing_requires_the_same_acknowledged_before_image():
    import sqlite3
    from aiqa.recording.service import _require_native_source, PreflightRejected
    event = event_for(screen())
    mapping = encode(event)
    c = sqlite3.connect(':memory:')
    c.executescript("""
        CREATE TABLE attempts(project_id,attempt_id,job_id,generation);
        CREATE TABLE jobs(project_id,job_id,purpose,recording_id);
        CREATE TABLE artifact_objects(project_id,attempt_id,job_id,generation,owner_kind,owner_id,
            artifact_id,role,media_type,action_id,status,acked,content_hash,byte_length);
        INSERT INTO attempts VALUES ('p','a','j',1);
        INSERT INTO jobs VALUES ('p','j','recording','rec');
    """)
    c.execute("""INSERT INTO artifact_objects VALUES
        ('p','a','j',1,'REC','rec','s','source','text/plain','source','ready',1,?,?)""",
        ('sha256:'+sha256(mapping.encode()).hexdigest(), len(mapping.encode())))
    spec = SimpleNamespace(recording_id='rec',artifact_ids=('s',))
    with pytest.raises(PreflightRejected):
        _require_native_source(c,'p',spec,mapping)
    c.execute("""INSERT INTO artifact_objects VALUES
        ('p','a','j',1,'REC','rec','b','before','image/png','step-1','ready',1,?,1)""",
        (event['target_binding']['image'],))
    _require_native_source(c,'p',spec,mapping)
    c.close()
