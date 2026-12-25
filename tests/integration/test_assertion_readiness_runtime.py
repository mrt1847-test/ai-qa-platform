from dataclasses import replace
from types import SimpleNamespace
import pytest
from aiqa.worker.case_context import CaseStep
from aiqa.worker.check_binding_pin import WorkerCheckBindingPin
from aiqa.environments.android_hierarchy import AndroidHierarchy,AndroidHierarchyTarget
from test_rx87_check_coverage import model_job,pin_with_checks,recording,ux_app
from test_rx_34 import _replay,_observation


def loading_handler(tmp_path,monkeypatch,*,never=False,after_changing=False,signature=True):
    from test_rx_34 import _claim
    from aiqa.replay.android_plan import TypedAndroidAction
    from aiqa.replay.android_native_trace import NativeStep
    from aiqa.replay.readiness import readiness_condition
    from io import BytesIO
    from PIL import Image
    frame=_observation();buffer=BytesIO();Image.new('RGB',(100,200),'white').save(buffer,format='PNG')
    placeholder=replace(frame,png=buffer.getvalue())
    action=TypedAndroidAction('tap',x=25,y=50)
    ready=readiness_condition(frame.png,action) if signature else None
    source=SimpleNamespace(steps=(NativeStep('source',1,100,200,0,action,ready,.25),))
    monkeypatch.setattr('aiqa.worker.android_replay.resolve_claim_native_source',lambda *a,**kw:source)
    handler,calls=_replay(tmp_path);clock=[0.0];reads=[]
    def capture():
        reads.append(len(calls))
        if never or len(reads)==1:return placeholder
        if after_changing and calls:return placeholder if len(reads)%2 else frame
        return frame
    handler.context.live_capture=capture;handler.context.before=handler.context.after=None
    handler.context.readiness_enabled=True;handler.context.readiness_timeout=1
    handler.context.readiness_clock=lambda:clock[0]
    handler.context.readiness_pause=lambda n:clock.__setitem__(0,clock[0]+n)
    return handler,calls,reads,clock,_claim()


def test_replay_waits_for_target_then_settles_without_repeating_tap(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch)
    result=handler.handle(job)
    assert result.outcome=='completed' and result.actions==len(calls)==1
    assert reads[:2]==[0,0] and len(reads)>=5 and clock[0]>=1


def test_never_ready_stops_before_native_input(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch,never=True)
    result=handler.handle(job)
    assert result.outcome=='error' and result.actions==0 and calls==[]
    assert handler.stopped_reason=='loading_timeout'


def test_after_loading_timeout_retains_known_single_dispatch(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch,after_changing=True)
    result=handler.handle(job)
    assert result.outcome=='error' and result.actions==len(calls)==1
    assert not result.ambiguous_dispatch and handler.stopped_reason=='loading_timeout'


def test_cancel_while_loading_never_dispatches(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch,never=True)
    handler.context.cancelled=lambda:clock[0]>=.25
    result=handler.handle(job)
    assert result.outcome=='cancelled' and result.actions==0 and calls==[]


def test_tap_without_a_stored_signature_still_waits_inside_the_action(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch,signature=False)
    result=handler.handle(job)
    assert result.outcome=='completed' and result.actions==len(calls)==1
    assert reads[0]==0 and len(reads)>=3 and clock[0]>=.5


def test_each_later_tap_waits_for_its_own_target_after_a_static_loading_screen(tmp_path,monkeypatch):
    from test_rx_34 import _claim
    from aiqa.replay.android_plan import TypedAndroidAction
    from aiqa.replay.android_native_trace import NativeStep
    from aiqa.replay.readiness import readiness_condition
    from PIL import Image
    from io import BytesIO
    import subprocess
    first=_observation();buffer=BytesIO();Image.new('RGB',(100,200),'blue').save(buffer,format='PNG')
    ready=replace(first,png=buffer.getvalue());buffer=BytesIO()
    Image.new('RGB',(100,200),'white').save(buffer,format='PNG');loading=replace(first,png=buffer.getvalue())
    a1=TypedAndroidAction('tap',x=25,y=50);a2=TypedAndroidAction('tap',x=75,y=150)
    source=SimpleNamespace(steps=(
        NativeStep('a1',1,100,200,0,a1,readiness_condition(first.png,a1),0),
        NativeStep('a2',2,100,200,0,a2,readiness_condition(ready.png,a2),0)))
    monkeypatch.setattr('aiqa.worker.android_replay.resolve_claim_native_source',lambda *a,**kw:source)
    handler,_=_replay(tmp_path);ticks=[0.0];sent=[]
    def send(argv,timeout):
        sent.append(ticks[0]);return subprocess.CompletedProcess(argv,0,b'',b'')
    handler.driver._runner=send;handler.context.approved_plan='click(25, 50)\nclick(75, 150)'
    handler.context.before=handler.context.after=None;handler.context.readiness_enabled=True
    handler.context.readiness_clock=lambda:ticks[0]
    handler.context.readiness_pause=lambda n:ticks.__setitem__(0,ticks[0]+n)
    handler.context.live_capture=lambda:first if not sent else loading if len(sent)==1 and ticks[0]<2 else ready
    result=handler.handle(_claim())
    assert result.outcome=='completed' and result.actions==len(sent)==2
    assert sent[1]>=2, 'the second target is absent before t=2; a quiet loading page must not permit the tap'


def test_cancel_after_native_ack_preserves_input_count_without_resending(tmp_path,monkeypatch):
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch)
    send=handler.driver._runner
    def cancel_after_input(argv,timeout):
        result=send(argv,timeout);handler.context.cancelled=True;return result
    handler.driver._runner=cancel_after_input
    result=handler.handle(job)
    assert len(calls)==result.actions==1
    assert result.outcome=='cancelled' and not result.ambiguous_dispatch
    assert not result.evidence_complete and handler.stopped_reason=='cancelled'
    assert handler.journal.states(handler._current_action_id,job['attempt_id'])[-1]=='acknowledged'


def test_lost_evidence_ack_retries_only_the_same_packet_not_the_tap(tmp_path,monkeypatch):
    from uuid import uuid4
    from aiqa.worker.step_evidence import StepEvidenceCommitter
    from aiqa.worker.http_client import WorkerHttpError,RetryClass
    handler,calls,reads,clock,job=loading_handler(tmp_path,monkeypatch)
    class DropReplies:
        def __init__(self):self.payloads=[];self.receipt=None
        def commit_evidence(self,**body):
            self.payloads.append(body)
            if self.receipt is None:
                self.receipt={'attempt_id':job['attempt_id'],'late':False,'contiguous_seq':2,
                    'prefix_hash':'sha256:'+'a'*64,'artifact_ids':[str(uuid4()) for _ in body['artifacts']]}
            if len(self.payloads)<=2:raise WorkerHttpError('lost response',retry_class=RetryClass.timeout)
            return self.receipt
    client=DropReplies();handler.context.step_evidence_commit=StepEvidenceCommitter(client,job)
    result=handler.handle(job)
    assert result.outcome=='error' and len(calls)==result.actions==1
    assert result.evidence_recovery is not None
    captures=len(reads);ack=result.evidence_recovery()
    assert ack['contiguous_seq']==2 and len(calls)==1 and len(reads)==captures
    assert len(client.payloads)==3 and all(p==client.payloads[0] for p in client.payloads)


def test_managed_replay_evaluates_source_check_even_at_last_native_budget(model_job,tmp_path):
    job,pin=pin_with_checks(model_job['job'])
    handler,calls=_replay(tmp_path)
    handler.context.require_case_context=True
    handler._case_context=replace(pin,steps=())
    handler._check_binding_pin=WorkerCheckBindingPin('m','h',(),(('final-required','com.example.app:id/result'),))
    handler._native_source=SimpleNamespace(steps=(SimpleNamespace(action_id='source'),))
    # Checking a completed action is read-only; native input budget is already exhausted.
    handler.dispatch_count=handler.context.max_actions=1
    handler.context.hierarchy_observer=lambda **kw:SimpleNamespace(snapshot=AndroidHierarchy(0,(
        AndroidHierarchyTarget('com.example.app:id/result','available','Done'),)),captured_at=_observation().captured_at)
    result=handler._verify_and_heal(_observation(),action_index=1,total_actions=1)
    assert result.success and result.check_results[0].status=='satisfied'
    assert calls==[]


def test_managed_source_check_mismatch_is_failed_without_healing(model_job,tmp_path):
    _,pin=pin_with_checks(model_job['job'])
    handler,calls=_replay(tmp_path);handler.context.require_case_context=True
    handler._case_context=replace(pin,steps=())
    handler._check_binding_pin=WorkerCheckBindingPin('m','h',(),(('final-required','com.example.app:id/result'),))
    handler._native_source=SimpleNamespace(steps=(SimpleNamespace(action_id='source'),))
    handler.context.hierarchy_observer=lambda **kw:SimpleNamespace(snapshot=AndroidHierarchy(0,(
        AndroidHierarchyTarget('com.example.app:id/result','available','Wrong'),)),captured_at=_observation().captured_at)
    result=handler._verify_and_heal(_observation(),action_index=1,total_actions=1)
    assert not result.success and result.check_results[0].status=='violated'
    assert handler.healer_calls==0 and calls==[]


def test_screen_sentence_uses_visual_verification_without_a_resource(model_job,tmp_path):
    job,pin=pin_with_checks(model_job['job'],method='ai_visual')
    handler,calls=_replay(tmp_path);handler.context.require_case_context=True
    handler._case_context=replace(pin,steps=())
    handler._check_binding_pin=None
    handler._native_source=SimpleNamespace(steps=(SimpleNamespace(action_id='source'),))
    seen=[]
    class Client:
        def evaluate_replay_check(self,*,payload,idempotency_key):
            seen.append(payload['check_id'])
            return {'provider_dispatched':True,'replayed':False,'result':{'status':'satisfied','reason':'screen_match','observed_at':payload['captured_at']}}
    observation=_observation()
    handler.context.verification_client=Client()
    handler._current_after_artifact='after-1'
    handler._current_action_id='source'
    handler._active_claim=job
    from aiqa.contracts.jobs import ControlDecision
    handler.context.remote_checkpoint=lambda phase:ControlDecision(True,phase)
    result=handler._verify_and_heal(observation,action_index=1,total_actions=1)
    row=result.check_results[0]
    assert seen==['final-required'] and row.status=='satisfied' and row.method=='ai_visual'
    assert row.reason=='screen_match' and handler.verifier_calls==1
    assert handler.authoring_calls_seen==handler.healer_calls==0 and calls==[]


@pytest.mark.parametrize('scenario, reason', [
    ('moved', 'loading_timeout'), ('rotated', 'geometry_changed'),
    ('lost_ack', 'ambiguous_dispatch'),
])
def test_native_replay_input_boundary(tmp_path, monkeypatch, scenario, reason):
    import base64
    import subprocess
    from test_rx_34 import _geometry

    handler, calls, _, _, job = loading_handler(tmp_path, monkeypatch, never=scenario == 'moved')
    if scenario == 'rotated':
        handler.context.live_capture = lambda: _observation(geometry=_geometry(rotation=90))
    if scenario == 'lost_ack':
        def lose_ack(argv, timeout):
            calls.append(argv)
            raise subprocess.TimeoutExpired(argv, timeout)
        handler.driver._runner = lose_ack
    result = handler.handle(job)
    assert result.outcome == 'error' and handler.stopped_reason == reason
    assert result.ambiguous_dispatch == (scenario == 'lost_ack')
    assert len(calls) == int(scenario == 'lost_ack')
    assert handler.authoring_calls_seen == handler.healer_calls == handler.verifier_calls == 0
    assert [row['role'] for row in result.evidence_artifacts] == ['before', 'log']
    assert reason.encode() in base64.b64decode(result.evidence_artifacts[-1]['body_b64'])
    if scenario == 'lost_ack':
        assert handler.handle(job).ambiguous_dispatch and len(calls) == 1


@pytest.mark.parametrize('limit,worker,lease,expected', [(1, 5, 60, 1), (4, 1, 60, 1), (5, 5, 11, 1)])
def test_replay_deadline_is_shared_across_lookup_and_ack(tmp_path, limit, worker, lease, expected):
    from test_android_bound_dispatch import bound_job
    from test_recorded_target_binding import event_for, screen
    event = dict(event_for(screen()), wait_limit_seconds=limit, post_wait_seconds=3)
    handler, calls, job, clock = bound_job(tmp_path, event=event)
    handler.context.lease_remaining_seconds = lease
    handler.context.readiness_timeout = worker
    # Include the shorter worker/lease cap in the same step deadline.
    result = handler.handle(job)
    assert result.outcome == 'error' and handler.stopped_reason == 'loading_timeout'
    assert len(calls) == result.actions == 1 and not result.ambiguous_dispatch
    assert clock[0] == expected
    assert handler.journal.states('r1', job['attempt_id'])[-1] == 'acknowledged'
    assert result.evidence_artifacts and not result.evidence_complete


@pytest.mark.parametrize('mode', ['different_product', 'duplicate'])
def test_identical_button_is_not_proof_of_the_same_product(tmp_path, mode):
    from test_android_bound_dispatch import bound_job
    from test_recorded_target_binding import screen
    live = screen(product='item Blue') if mode == 'different_product' else screen(duplicate=True)
    handler, calls, job, _ = bound_job(tmp_path, live=live)
    result = handler.handle(job)
    assert handler.stopped_reason in ('target_context_changed', 'target_ambiguous')
    assert result.evidence_artifacts[0]['role'] == 'before'
    assert handler.authoring_calls_seen == handler.verifier_calls == handler.healer_calls == 0
    assert calls == []
