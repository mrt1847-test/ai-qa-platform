"""Run the HTTP evidence path with a local device and model fixture."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from aiqa.api.artifacts import EvidenceViewerSelection, _viewer
from aiqa.contracts.check_evidence import visual_basis, xml_basis
from aiqa.worker.android_jobs import build_approved_android_replay_handler
from aiqa.worker.recording_limits import resolve_recording_limits
from aiqa.worker.replay_limits import resolve_replay_limits
from test_android_hierarchy_reader import PACKAGE, RESOURCE, SUFFIX, XML, source
from test_assertion_readiness_runtime import loading_handler
from test_replay_visual_evaluations import visual_job, recorded, post, ux_app
from test_replay_check_results import coverage, replay
from test_rx87_recording_limits import snapshot
from ux_support import session


def test_ordinary_replay_shows_only_the_two_pre_action_frames():
    from aiqa.api.artifacts import _ActionView, _Shot
    from aiqa.recording.action_evidence_display import ActionEvidenceDetail
    from aiqa.web.routes import _jinja
    def view(action_id, **extra):
        return _ActionView(action_id, action_id, _Shot('stored',action_id+'-before','',''),
            _Shot('stored',action_id+'-after','',''), '', '', '',
            ActionEvidenceDetail('탭', '기록', action_name='탭'), **extra)
    src = view('ma-source')
    run = view('replay-run', reference=src,source_action_id=src.action_id, recording_id='rec')
    html = _jinja().get_template('components/evidence_panel.html').render(
        project_id='p', actions=[run],selection=EvidenceViewerSelection('ITEM','item','run',run.action_id))
    assert html.count('<img ') == 2
    assert 'ma-source-before' in html and 'replay-run-before' in html
    assert 'ma-source-after' not in html and 'replay-run-after' not in html
    assert '어설션 판정 화면' not in html


def test_xml_capture_pairs_exact_screen_without_uploading_raw_tree(source, tmp_path):
    fake, _ = source
    fake.xml = XML.replace(b'enabled="true"', b'enabled="true" bounds="[1,2][20,30]"') + SUFFIX
    handler = build_approved_android_replay_handler(
        adb_path=Path('C:/sdk/adb.exe'), serial='emulator-5580', expected_avd='AIQA_API36',
        runtime_root=tmp_path, approved_digest='', approved_plan='')
    pair = handler.context.hierarchy_capture(package=PACKAGE, resource_ids=(RESOURCE,),
                                             checkpoint=lambda:True, timeout=4)
    assert pair.snapshot.targets[0].bounds == (1,2,20,30)
    assert pair.observation.png and 'Ready' not in pair.observation.dom
    assert fake.calls.count(('exec-out','screencap','-p')) == 1
    from aiqa.worker.bound_check_evaluation import _xml_basis
    basis = _xml_basis(pair.snapshot.targets[0], pair.observation)
    assert 'Ready' not in basis
    digest = json.loads(basis)['image_hash']
    assert json.loads(xml_basis(basis, RESOURCE, digest))['resource_id'] == RESOURCE
    assert xml_basis(basis, RESOURCE, 'other') == ''
    assert xml_basis('password=private', RESOURCE, digest) == ''


def test_visual_result_tied_to_original_action_and_rendered_on_run_page(visual_job):
    f = visual_job
    f['provider'].reply = json.dumps({'status':'violated', 'reason':'PRIVATE DEVICE PROSE',
        'evidence':[{'subject':'visible', 'finding':'differs', 'bounds':[35,40,200,100]}]})
    reply = post(f)
    assert reply.status_code == 200
    assert 'PRIVATE DEVICE PROSE' not in reply.text
    attempt = f['job']['attempt_id']
    run = f['job']['snapshot']['case_context']['owner_id']
    selected = EvidenceViewerSelection('ITEM', run, attempt, f['payload']['action_id'])
    with f['store'].transaction() as c:
        # The recorded action belongs to a different attempt and has a different ID.
        old, job = c.execute("SELECT t.attempt_id,j.job_id FROM attempts t JOIN jobs j ON t.job_id=j.job_id WHERE j.recording_id=?",
                             (str(f['recording']),)).fetchone()
        c.execute("""INSERT INTO actions(project_id,attempt_id,action_seq,step_id,action_id,proposal_hash,
            dispatch_state,case_id,case_version_id,outcome_known) VALUES(?,?,8,'a5','a5','hash','observed',?,?,1)""",
            (str(f['project']), old, f['case'], f['input_version']))
        for role in ('before','after'):
            artifact = str(uuid4())
            c.execute("INSERT INTO artifact_refs(project_id,artifact_id,attempt_id,action_id) VALUES(?,?,?,'a5')",
                      (str(f['project']),artifact,old))
            c.execute("""INSERT INTO artifact_objects(project_id,artifact_id,object_key,content_hash,byte_length,
                media_type,owner_id,status,acked,custody,stored_at,owner_kind,attempt_id,action_id,role,job_id,generation)
                SELECT project_id,?,object_key,content_hash,byte_length,media_type,?,'ready',1,'stored',stored_at,
                'REC',?,'a5',?,?,1 FROM artifact_objects WHERE artifact_id=?""",
                (artifact,str(f['recording']),old,role,job,f['payload']['artifact_id']))
        # A second, later image of the same action must not steal the verdict.
        other = str(uuid4())
        c.execute("INSERT INTO artifact_refs(project_id,artifact_id,attempt_id,action_id) VALUES(?,?,?,?)",
                  (str(f['project']),other,attempt,selected.action_id))
        c.execute("""INSERT INTO artifact_objects(project_id,artifact_id,object_key,content_hash,byte_length,
            media_type,owner_id,status,acked,custody,stored_at,owner_kind,attempt_id,action_id,role,job_id,generation)
            SELECT project_id,?,?,?,byte_length,media_type,owner_id,status,acked,custody,
            '2099-01-01T00:00:00+00:00',owner_kind,attempt_id,action_id,role,job_id,generation
            FROM artifact_objects WHERE artifact_id=?""", (other,other,'sha256:'+'b'*64,f['payload']['artifact_id']))
        view = _viewer(c, f['store'].config.artifacts_dir, f['project'], selected, datetime.now(timezone.utc))
        action = next(a for a in view.actions if a.action_id == selected.action_id)
        assert action.source_action_id == 'a5' and action.reference.action_id == 'a5'
        assert action.reference.before.artifact_id != action.after.artifact_id
        assert action.markers[0]['bounds'] == [35,40,200,100]
        assert action.checks[0]['artifact'] == f['payload']['artifact_id']
        assert view.first_failure == selected.action_id
        c.execute("""INSERT INTO check_results(project_id,attempt_id,action_id,check_id,status,method,
            expected_snapshot,sanitized_observed,reason,artifact_refs,observed_at)
            SELECT project_id,attempt_id,action_id,'z-second','satisfied',method,'other expectation','',
            'ai_visual_satisfied',artifact_refs,observed_at FROM check_results WHERE attempt_id=?""", (attempt,))
    async def page():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f['app']),base_url='http://127.0.0.1') as client:
            headers = await session(client, str(f['project']))
            url = f"/ui/projects/{f['project']}/case-runs/{run}"
            panel = await client.get(url+"?panel=steps", headers=headers)
            assert panel.status_code == 200
            assert 'data-panel-content' in panel.text and '최종 어설션' in panel.text
            assert 'visible · 내용이 기대와 다름' in panel.text and 'PRIVATE DEVICE PROSE' not in panel.text
            assert panel.text.count('alt="판정 화면"') == 1
            assert f'alt="녹화 · {action.detail.action_name} 직전"' in panel.text
            # The fixture only committed an assertion frame for this replay.
            assert f'class="tc-missing">실행 · {action.detail.action_name} 직전' in panel.text
            assert panel.text.count(f'data-artifact="{action.after.artifact_id}"') == 1
            return await client.get(url,headers=headers)
    response = asyncio.run(page())
    assert response.status_code == 200
    assert action.detail.action_name in {'탭','스와이프','키 입력','텍스트 입력'}
    for origin in ('녹화', '실행'):
        assert f'<strong>{origin} · {action.detail.action_name} 직전</strong>' in response.text
    assert 'data-role="assertion"' in response.text
    assert 'data-role="recorded-after"' not in response.text and 'data-role="after"' not in response.text
    assert 'alt="어설션 판정 화면"' in response.text
    assert 'data-marks=' in response.text and 'visible · 내용이 기대와 다름' in response.text
    assert 'other expectation' in response.text and 'PRIVATE DEVICE PROSE' not in response.text
    assert f'data-first-failure="{selected.action_id}"' in response.text


@pytest.mark.parametrize('bounds', [[-1,0,100,100],[0,0,0,20],[1,True,5,6],[0,0,2000,2000]])
def test_untrusted_visual_annotations_rejected(bounds):
    with pytest.raises(ValueError):
        visual_basis({'evidence':[dict(subject='Done',finding='visible',bounds=bounds)]},'Done','digest')


@pytest.mark.parametrize('ready', [True,False])
def test_recording_waits_only_while_loading_and_respects_deadline(source, monkeypatch, ready):
    from types import SimpleNamespace
    from aiqa.worker.android_jobs import AndroidLiveCapture
    from aiqa.environments.android_hierarchy_reader import AndroidHierarchyReadError
    device, observer = source
    device.xml = XML.replace(b'enabled="true"', b'class="android.widget.ProgressBar"') + SUFFIX
    clock = [0.]
    def tick(seconds):
        clock[0] += seconds
        if ready:
            device.xml = XML + SUFFIX
    monkeypatch.setattr('aiqa.worker.android_jobs.time', SimpleNamespace(monotonic=lambda:clock[0], sleep=tick))
    capture = AndroidLiveCapture(observer).for_recording(
        package=PACKAGE, allowed=lambda:True, remaining=lambda:60, element_wait_seconds=2)
    if ready:
        assert 'Ready' in capture().dom and clock[0] == .25
    else:
        with pytest.raises(AndroidHierarchyReadError, match='loading_timeout'):
            capture()
        assert clock[0] == 2
    assert not any(cmd[:2] == ('shell', 'input') for cmd in device.calls)


def test_wait_pin_stops_before_dispatch_and_keeps_last_image(tmp_path, monkeypatch):
    handler,calls,reads,clock,job = loading_handler(tmp_path, monkeypatch, never=True)
    handler.context.readiness_timeout = 30
    job['snapshot']['limits'] = dict(max_actions=10,max_model_calls=5,timeout_seconds=60,element_wait_seconds=3)
    result = handler.handle(job)
    assert not calls and clock[0] == 3 and handler.stopped_reason == 'loading_timeout'
    assert [part['role'] for part in result.evidence_artifacts] == ['before','log']
    assert not result.evidence_events and not result.evidence_complete


def test_wait_honors_frozen_recording_and_replay_claims():
    for parse in (resolve_recording_limits,resolve_replay_limits):
        for invalid in (0,31,True,1.5,'2'):
            with pytest.raises(ValueError):
                parse(snapshot(element_wait_seconds=invalid),worker_actions=50,worker_seconds=None)
        assert parse(snapshot(element_wait_seconds=4),worker_actions=50,worker_seconds=None).element_wait_seconds == 4
        assert parse(snapshot(),worker_actions=50,worker_seconds=None).element_wait_seconds == 30
    changed = snapshot(element_wait_seconds=4)
    changed['limits']['element_wait_seconds'] = 8
    with pytest.raises(ValueError):
        resolve_recording_limits(changed,worker_actions=50,worker_seconds=None)


def test_xml_box_only_persists_for_the_same_image_and_approved_resource(replay):
    from dataclasses import replace
    from aiqa.store.replay_check_results import persist_replay_check_results
    item = coverage(replay)
    with replay['r']['store'].transaction() as c:
        digest = c.execute("""SELECT content_hash FROM artifact_objects
            WHERE action_id='runtime-2' AND role='after' AND media_type='image/png'""").fetchone()[0]
        item['result']['sanitized_observed'] = json.dumps(
            dict(source='xml', image_hash=digest, bounds=[20,40,80,130],size=[100,200]))
        persist_replay_check_results(c, replace(replay['finish'],check_results=(item,)))
        proof = json.loads(c.execute("SELECT sanitized_observed FROM check_results WHERE check_id='c1'").fetchone()[0])
        assert proof['resource_id'] == RESOURCE and proof['image_hash'] == digest
        assert proof['bounds'] == [20,40,80,130]


def test_preview_and_job_keep_the_same_element_wait(visual_job):
    from acceptance.test_w17 import _selection
    f = visual_job
    project = str(f['project'])
    job = f['job']
    limits = job['snapshot']['limits']
    selection = _selection(job['snapshot']['case_context']['case_version_id'],
                           limits['environment_revision_id'],limits['resource_id'],False)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=f['app']),base_url='http://127.0.0.1') as client:
            headers = await session(client,project)
            base = f'/api/v1/projects/{project}'
            async def preview(seconds):
                return await client.post(base+'/execution-previews',headers=headers,
                                         json={**selection,'element_wait_seconds':seconds})
            assert (await preview(0)).status_code == 422
            assert (await preview(1.5)).status_code == 422
            frozen = (await preview(7)).json()
            assert frozen['confirmation']['items'][0]['execution_limits']['element_wait_seconds'] == 7
            assert (await preview(9)).json()['preview_hash'] != frozen['preview_hash']
            body = {**selection,'preview_hash':frozen['preview_hash'],'items':frozen['resolved_items']}
            body.pop('selection')
            stale = await client.post(base+'/executions',headers={**headers,'Idempotency-Key':'stale'},
                                      json={**body,'element_wait_seconds':9})
            assert stale.status_code == 409
            saved = await client.post(base+'/executions',headers={**headers,'Idempotency-Key':'ok'},
                                      json={**body,'element_wait_seconds':7})
            assert saved.status_code == 201, saved.text
    asyncio.run(run())
    with f['store'].transaction() as c:
        waits = [json.loads(text).get('element_wait_seconds') for text, in c.execute("SELECT limits FROM jobs WHERE purpose='trial'")]
        assert 7 in waits


def test_recovery_counts_only_finalized_complete_results():
    from aiqa.healing.proposals import recovery_stage
    from aiqa.contracts.diagnostics import validate_diagnostics, read_diagnostics
    assert recovery_stage(False, 'same_target', 'PASS', True) == 'located'
    assert recovery_stage(True, 'same_target', 'FAIL', True) == 'applied'
    assert recovery_stage(True, 'same_target', 'PASS', False) == 'applied'
    assert recovery_stage(True, 'same_target', 'PASS', True) == 'verified'
    assert recovery_stage(False, 'target_not_proven', None, False) == 'rejected'
    with pytest.raises(ValueError):
        validate_diagnostics({'recovery':'raw exception'})
    assert not read_diagnostics('{"diagnostics":{"stop":"private"}}')
