import json
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest

from aiqa.replay.android_native_trace import (compile_native_source, native_source_document,
                                              parse_native_trace, physical_plan)
from test_recorded_target_binding import encode, event_for, screen
from test_rx_34 import _claim, _replay


def bound_job(tmp_path, *, original=None, live=None, event=None):
    mapping = encode(event or event_for(original or screen()))
    source = SimpleNamespace(manifest_id=uuid4(), body_hash='pinned', action_mapping=mapping,
                             source_artifact_hashes=json.dumps([sha256(mapping.encode()).hexdigest()]))
    digest = compile_native_source(source).body_hash
    job = _claim(digest=digest)
    package = str(uuid4())
    job['snapshot'].update(replay_package_id=package, replay_package_hash=digest,
        approved_plan=physical_plan(parse_native_trace(mapping)),
        native_source=native_source_document(job['project_id'], package, digest, source))
    handler, calls = _replay(tmp_path, digest=digest)
    clock = [0.]
    handler.context.before = handler.context.after = None
    handler.context.live_capture = lambda: live or screen()
    handler.context.readiness_enabled = True
    handler.context.readiness_timeout = 2
    handler.context.readiness_clock = lambda: clock[0]
    handler.context.readiness_pause = lambda n: clock.__setitem__(0, clock[0]+n)
    return handler, calls, job, clock


def test_unique_target_may_move_only_after_approval(tmp_path):
    handler, calls, job, _ = bound_job(tmp_path, live=screen(x=50))
    result = handler.handle(job)
    assert result.outcome == 'completed', handler.stopped_reason
    assert result.actions == len(calls) == 1 and calls[0][-2:] == ('65','50')
    states = handler.journal.states('r1', job['attempt_id'])
    assert states.count('acknowledged') == 1 and states[-1] == 'observed'
    assert handler.package_digest_after == job['snapshot']['replay_package_hash']
    assert handler.authoring_calls_seen == handler.healer_calls == handler.verifier_calls == 0


@pytest.mark.parametrize('original,live,reason', [
    ({}, {'product':'item Blue'}, 'target_context_changed'),
    ({}, {'duplicate':True}, 'target_ambiguous'),
    ({}, {'app':'com.other.app'}, 'target_app_changed'),
    ({'name':'save'}, {'name':'save','x':50}, 'fixed_target_changed'),
    ({}, {'flags':'visible-to-user="false"'}, 'target_unavailable'),
])
def test_identical_pixels_cannot_override_identity(tmp_path, original, live, reason):
    handler, calls, job, _ = bound_job(tmp_path, original=screen(**original), live=screen(**live))
    result = handler.handle(job)
    assert result.outcome == 'error' and result.actions == 0 and calls == []
    assert handler.stopped_reason == reason
    assert [r['role'] for r in result.evidence_artifacts] == ['before','log']
    assert handler.authoring_calls_seen == handler.healer_calls == handler.verifier_calls == 0


@pytest.mark.parametrize('cancel', [True, False])
def test_last_fence_never_reuses_a_stale_match(tmp_path, cancel):
    handler, calls, job, _ = bound_job(tmp_path)
    reads = []
    def capture():
        reads.append(1)
        if len(reads) == 3:
            handler.context.cancelled = cancel
            return screen(x=45)
        return screen()
    handler.context.live_capture = capture
    result = handler.handle(job)
    assert not calls and not result.ambiguous_dispatch
    assert handler.stopped_reason == ('cancelled' if cancel else 'target_changed_before_dispatch')


def test_tampered_binding_never_reaches_the_driver(tmp_path):
    handler, calls, job, _ = bound_job(tmp_path)
    job['snapshot']['native_source']['mapping'] = encode(event_for(screen(product='other')))
    assert handler.handle(job).outcome == 'error'
    assert handler.stopped_reason == 'native_source_invalid' and not calls
