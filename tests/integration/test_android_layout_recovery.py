from uuid import uuid4

import pytest

from aiqa.worker.step_evidence import StepEvidenceCommitter
from test_android_bound_dispatch import bound_job, screen
from test_rx95_worker_healing_pin import healing_claim, admitted_healing, healing_execution, healing_metadata, ux_app


@pytest.mark.parametrize('scenario', ['stable', 'moved', 'wrong_area', 'duplicate', 'cancel', 'late', 'moved_again', 'spoof'])
def test_registered_port_layout_proof(tmp_path, healing_claim, scenario):
    handler, calls, claim, clock = bound_job(tmp_path)
    snapshot = claim['snapshot']
    snapshot.pop('action_id')
    for field in ('limits','policy_ref','self_healing_enabled','purpose'):
        snapshot[field] = healing_claim['snapshot'][field]
    for field in ('dataset_version_id','execution_snapshot','dataset_pin'):
        snapshot['limits'].pop(field, None)
    for field in ('replay_package_id','replay_package_hash'):
        snapshot['limits'][field] = snapshot[field]
    seen = []
    reads = []

    class Port:
        def commit_evidence(self, **packet):
            seen.append('commit')
            return dict(attempt_id=claim['attempt_id'], late=False, contiguous_seq=len(packet['events']),
                        prefix_hash='sha256:'+'0'*64, artifact_ids=[str(uuid4()) for _ in packet['artifacts']])

        def reserve_healing_episode(self, *, payload, timeout):
            assert not calls and payload['action_id'].endswith('-lookup')
            seen.append('reserve')
            return dict(eligible=True, replayed=scenario == 'duplicate', episode_id=str(uuid4()),
                        reserved_calls=1, reserved_seconds=1)

        def request_layout_proposal(self, *, payload, timeout):
            assert not calls and 0 < timeout <= 1
            seen.append('model')
            if scenario == 'cancel':
                handler.context.cancelled = True
            if scenario == 'late':
                clock[0] += 2
            bounds = [0,0,1000,1000] if scenario == 'wrong_area' else [450,200,750,300]
            result = dict(provider_dispatched=True, replayed=False, episode_id=payload['episode_id'], bounds=bounds)
            if scenario == 'spoof':
                result['action'] = 'tap'
            return result

    def capture():
        reads.append(1)
        if len(reads) < 3 or scenario == 'stable':
            return screen()
        return screen(x=50 if scenario == 'moved_again' and len(reads) >= 4 else 45)

    port = Port()
    handler.context.live_capture = capture
    handler.context.episode_transport = port
    handler.context.step_evidence_commit = StepEvidenceCommitter(port, claim)
    result = handler.handle(claim)
    assert handler.authoring_calls_seen == 0
    assert seen.count('reserve') == int(scenario != 'stable'), (handler.stopped_reason, seen)
    assert seen.count('model') == int(scenario not in {'stable', 'duplicate'}), (handler.stopped_reason, seen)
    if scenario in {'stable', 'moved'}:
        assert len(calls) == result.actions == 1, (handler.stopped_reason, seen, handler.recovery_reason)
        assert calls[0][-2:] == ('25' if scenario == 'stable' else '60', '50')
        assert result.outcome == 'completed'
        assert handler.package_digest_after == snapshot['replay_package_hash']
    else:
        assert not calls and result.outcome == 'error'
    assert handler._episode is None


def test_layout_service_receives_only_stored_evidence_and_charges_once(admitted_healing, monkeypatch):
    """Real HTTP, DB, lease, evidence and broker. Substitute the sealed source and model only."""
    from dataclasses import asdict, replace
    from datetime import datetime, timezone
    import sqlite3
    from types import SimpleNamespace
    from uuid import UUID
    from aiqa.api.auth import bound_auth_store, enroll_worker
    from aiqa.models import replay_healing
    from aiqa.models.broker import ServerModelGateway
    from aiqa.store.models import Actor
    from aiqa.worker.android_evidence import android_evidence_artifacts
    from aiqa.worker.healing_episode import ClaimedEpisode
    from aiqa.worker.http_client import WorkerHttpClient, WorkerClientSettings, SyncASGITransport, WorkerHttpError
    from test_replay_visual_evaluations import VisualProvider

    fixture = admitted_healing
    app, project = fixture['app'], fixture['project']
    store = app.state.open_store()
    try:
        with bound_auth_store(store):
            token = enroll_worker(Actor(uuid4(), UUID(project), True), 'worker-w2002', 'regression')
    finally:
        store.close()
    provider = VisualProvider()
    provider.reply = '{"bounds":[450,200,750,300]}'
    resolver = SimpleNamespace(resolve_for_server=lambda *a: SimpleNamespace(value='test-only-key'))
    gateway = ServerModelGateway(provider=provider, resolver=resolver)
    app.state.model_gateway = gateway
    app.state.settings = replace(app.state.settings, model_price_mode='estimate')
    now = lambda: datetime.now(timezone.utc).isoformat()
    with WorkerHttpClient(WorkerClientSettings('https://127.0.0.1', token), transport=SyncASGITransport(app)) as http:
        job = http.claim(boot_id='fixture-boot', now=now(), idempotency_key='layout-claim', project_id=project)
        http.acknowledge(project_id=project, job_id=job['job_id'], generation=job['generation'],
                         runner_nonce=str(uuid4()), now=now(), idempotency_key='layout-ack')
        identity = 'replay-' + job['attempt_id'] + '-lookup'
        frame = screen(x=45)
        parts = android_evidence_artifacts(attempt_id=job['attempt_id'], before=frame, after=None,
            action_id=identity, action_seq=1, owner_kind='ITEM', include_observation_text=False, failure='layout_shift')
        ack = StepEvidenceCommitter(http, job, namespace='lookup')(action_id=identity, action_seq=1,
            events=[], artifacts=list(parts))
        grant = ClaimedEpisode(http, job).reserve(reason='layout_shift', action_id=identity, max_calls=1, timeout=12)
        assert grant.eligible
        payload = {key:job[key] for key in ('project_id','job_id','attempt_id','generation')}
        payload.update(action_id=identity, episode_id=str(grant.episode_id), artifact_id=ack['artifact_ids'][0],
                       image_hash=parts[0]['declared_hash'], geometry=asdict(frame.geometry), captured_at=frame.captured_at)
        with pytest.raises(WorkerHttpError):
            http.request_layout_proposal(payload=payload, timeout=10)
        assert not provider.calls
        limits = job['snapshot']['limits']
        from json import dumps
        source = SimpleNamespace(native=SimpleNamespace(package_id=limits['replay_package_id'],
            package_hash=limits['replay_package_hash'], steps=[SimpleNamespace(target_binding={
                'mode':'element', 'resource':'details', 'role':'android.widget.Button'})]), context={'context_hash':'test'})
        row = ('regression','running',dumps(limits),now(),job['generation'],now(),str(uuid4()))
        monkeypatch.setattr(replay_healing,'authorize_replay_source',lambda *args:(row,source))
        for damage in ({'artifact_id':str(uuid4())}, {'episode_id':str(uuid4())}, {'expected':'anything'}):
            with pytest.raises(WorkerHttpError):
                http.request_layout_proposal(payload={**payload, **damage}, timeout=10)
        assert not provider.calls
        first = http.request_layout_proposal(payload=payload, timeout=10)
        assert first['bounds'] == [450,200,750,300] and not first['replayed']
        assert http.request_layout_proposal(payload=payload, timeout=10)['replayed']
        assert len(provider.calls) == 1 and not gateway.has_policy(UUID(project), job['attempt_id'])
        with sqlite3.connect(fixture['database']) as db:
            assert db.execute("SELECT role,action_id FROM model_call_facts").fetchall() == [('healing', identity)]


from test_rx87_check_bindings import recorded


def test_approved_native_layout_end_to_end(healing_metadata, monkeypatch, request, tmp_path):
    """Stored candidate -> approval -> execution -> worker -> API -> DB and server fixture provider."""
    import asyncio
    from dataclasses import replace
    from datetime import datetime, timezone
    import json
    from types import SimpleNamespace
    import httpx
    from aiqa.api.auth import bound_auth_store, enroll_worker
    from aiqa.models.broker import ServerModelGateway
    from aiqa.worker.http_client import WorkerHttpClient, WorkerClientSettings, SyncASGITransport
    from test_replay_visual_evaluations import VisualProvider
    from test_recorded_target_binding import event_for
    from test_ma05b2_same_package import approve_package
    from test_rx_34 import _replay
    from test_rx86_healing_execution import _common
    from test_rx87_native_trace import mapping
    from worker_presence_support import seed_presence
    from ux_support import session
    import test_rx87_check_bindings as sources

    project, _, _, _, _, settings = healing_metadata
    trace = json.loads(mapping())
    trace['events'][0] = {**event_for(screen()), 'action_id':'a1'}
    monkeypatch.setattr(sources, 'mapping', lambda:json.dumps(trace, sort_keys=True, separators=(',',':')))
    seed = sources._seed_artifact
    def with_before(db, project_id, recording_id, artifact_id, **kwargs):
        seed(db, project_id, recording_id, artifact_id, **kwargs)
        before = str(uuid4())
        image = screen().png
        image_path = healing_metadata[1].parent.parent / 'artifacts' / before
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(image)
        attempt = db.execute("SELECT attempt_id FROM artifact_objects WHERE artifact_id=?", (str(artifact_id),)).fetchone()[0]
        db.execute("""INSERT INTO actions(project_id,attempt_id,action_seq,step_id,action_id,proposal_hash,
            dispatch_state,case_id,case_version_id,outcome_known)
            SELECT project_id,?,2,'s1','a1','hash','observed',case_id,input_case_version_id,1
            FROM recordings WHERE recording_id=?""",(attempt, str(recording_id)))
        db.execute("INSERT INTO artifact_refs(project_id,artifact_id,attempt_id,action_id) VALUES(?,?,?,'a1')",
                   (str(project_id),before,attempt))
        db.execute("""INSERT INTO artifact_objects(project_id,artifact_id,object_key,content_hash,byte_length,
            media_type,owner_id,status,acked,custody,stored_at,owner_kind,attempt_id,action_id,role,job_id,generation)
            SELECT project_id,?,?,?,?,'image/png',owner_id,status,acked,custody,stored_at,owner_kind,
                attempt_id,'a1','before',job_id,generation FROM artifact_objects WHERE artifact_id=?""",
            (before,before,trace['events'][0]['target_binding']['image'],len(image),str(artifact_id)))
    monkeypatch.setattr(sources, '_seed_artifact', with_before)
    monkeypatch.setattr(sources, 'SETTINGS', {**settings, **sources.SETTINGS})
    data = request.getfixturevalue('recorded')
    app = data['app']
    with monkeypatch.context() as clock:
        version, approval, package, digest = approve_package(data, clock, -1)
    provider = VisualProvider()
    provider.reply = '{"bounds":[450,200,750,300]}'
    resolver = SimpleNamespace(resolve_for_server=lambda *a: SimpleNamespace(value='test-only-key'))
    app.state.model_gateway = ServerModelGateway(provider=provider, resolver=resolver)
    app.state.settings = replace(app.state.settings, model_price_mode='estimate')
    resource, environment = str(uuid4()), str(uuid4())
    with bound_auth_store(data['store']):
        token = enroll_worker(data['actor'], 'layout-worker', 'regression')
    with data['store'].transaction() as db:
        db.execute("INSERT INTO physical_resource_keys VALUES(?,'layout-worker','emulator-5580')", (resource,))
        db.execute("INSERT INTO resource_aliases(project_id,physical_key_id,display_name,target_kind) VALUES(?,?,'Android','android')", (project,resource))
        seed_presence(db, project, 'layout-worker')
        db.execute("INSERT INTO resource_inventory VALUES(?,'ready','','','[]','','2026-11-17')", (resource,))
        db.execute("INSERT INTO environments(project_id,environment_id,name,next_revision,latest_revision_id) VALUES(?,'layout-env','Local',2,?)", (project,environment))
        db.execute("INSERT INTO environment_revisions(project_id,environment_id,revision_id,revision,body_json,content_hash,actor_id,created_at) VALUES(?,'layout-env',?,1,?,'env-hash','actor','2026-11-17T00:00:00+00:00')",
                   (project,environment,json.dumps(dict(target_kind='android',package='com.example.app'))))

    async def enqueue():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            headers = await session(client,project)
            item = dict(entry_id='entry-1',case_version_id=version,approval_id=approval,
                        environment_revision_id=environment,resource_id=resource)
            common = _common(release_label='layout')
            preview = await client.post(f'/api/v1/projects/{project}/execution-previews',
                                        json={**common,'selection':{'items':[item]}},headers=headers)
            assert preview.status_code == 200 and preview.json()['ready'], preview.text
            created = await client.post(f'/api/v1/projects/{project}/executions',
                json={**common,'preview_hash':preview.json()['preview_hash'],'items':preview.json()['resolved_items']},
                headers={**headers,'Idempotency-Key':'layout-exec'})
            assert created.status_code == 201, created.text

    asyncio.run(enqueue())
    now = lambda: datetime.now(timezone.utc).isoformat()
    with WorkerHttpClient(WorkerClientSettings('https://127.0.0.1',token), transport=SyncASGITransport(app)) as http:
        job = http.claim(boot_id='fixture-boot', now=now(), idempotency_key='layout-claim', project_id=project)
        assert job
        http.acknowledge(project_id=project, job_id=job['job_id'], generation=job['generation'],
                         runner_nonce=str(uuid4()), now=now(), idempotency_key='layout-ack')
        handler, calls = _replay(tmp_path, digest=digest)
        handler.context.episode_transport = http
        handler.context.step_evidence_commit = StepEvidenceCommitter(http, job)
        handler.context.readiness_enabled = True
        handler.context.before = handler.context.after = None
        frames = []
        def capture():
            frames.append(1)
            return screen(x=10 if len(frames) < 3 else 45)
        handler.context.live_capture = capture
        handler.context.remote_checkpoint = lambda phase:SimpleNamespace(allowed=True)
        handler.context.require_case_context = True
        result = handler.handle(job)
        assert len(calls) == 1 and calls[0][-2:] == ('60','50'), (handler.stopped_reason, handler.recovery_reason)
        assert len(provider.calls) == handler.healer_calls == 1 and not handler.authoring_calls_seen
        assert result.outcome == 'error'  # No fixture for the next step. A recovered tap cannot manufacture PASS.
        assert handler.package_digest_after == digest
        assert result.diagnostics['recovery'] == 'same_target'
        with data['store'].transaction() as db:
            rows = db.execute("""SELECT action_id,role FROM artifact_objects
                WHERE attempt_id=? AND status='ready' AND acked=1""", (job['attempt_id'],)).fetchall()
            original = 'replay-' + job['attempt_id'] + '-1'
            assert {role for action, role in rows if action == original} == {'before','after','log'}
            assert {role for action, role in rows if action == original+'-lookup'} == {'before','log'}
            assert db.execute("SELECT current_approval_id FROM automation_cases WHERE case_id=?",
                              (data['case'],)).fetchone()[0] == approval
