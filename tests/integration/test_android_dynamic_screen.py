from dataclasses import replace
from types import SimpleNamespace

import pytest

from aiqa.replay.android_plan import TypedAndroidAction
from aiqa.replay.android_native_trace import NativeStep
from aiqa.replay.readiness import readiness_condition
from test_recorded_target_binding import screen, PACKAGE
from test_android_bound_dispatch import bound_job
from test_rx_34 import _replay, _claim, _observation


def overlay(name, package=PACKAGE):
    return f'<node package="{package}" resource-id="{package}:id/{name}" bounds="[0,0][100,200]"/>'


@pytest.mark.parametrize('name,package,reason', [
    ('event_popup', PACKAGE, 'unexpected_popup'),
    ('update_prompt', PACKAGE, 'unexpected_popup'),
    ('permission_allow', 'com.android.permissioncontroller', 'system_confirmation'),
    ('skeleton', PACKAGE, 'loading_timeout'),
])
def test_overlay_stops_before_input_and_preserves_last_png(tmp_path, name, package, reason):
    handler, calls, job, _ = bound_job(tmp_path, live=screen(overlay=overlay(name, package)))
    result = handler.handle(job)
    assert handler.stopped_reason == reason and calls == []
    assert result.evidence_artifacts[0]['role'] == 'before'
    assert not result.evidence_complete


def test_list_move_after_placeholder_ignores_unrelated_advertising(tmp_path):
    handler, calls, job, clock = bound_job(tmp_path)
    def capture():
        if clock[0] < .5:
            return screen(overlay=overlay('skeleton'))
        return screen(x=45, overlay=overlay('ad_'+str(int(clock[0]*100))))
    handler.context.live_capture = capture
    result = handler.handle(job)
    assert result.outcome == 'completed' and len(calls) == 1 and clock[0] >= .75
    assert calls[0][-2:] == ('60', '50')


def test_extra_scroll_stops_on_first_unchanged_viewport(tmp_path, monkeypatch):
    handler, calls = _replay(tmp_path)
    action = TypedAndroidAction('swipe', x=50, y=155, x2=50, y2=55)
    frame = _observation()
    step = NativeStep('id', 1, 100, 200, 0, action, readiness_condition(frame.png, action), scroll=True)
    source = SimpleNamespace(steps=(step, replace(step, line=2, action_id='id2')))
    monkeypatch.setattr('aiqa.worker.android_replay.resolve_claim_native_source', lambda *a, **kw:source)
    handler.context.approved_plan = 'swipe(50,155,50,55,300)\nswipe(50,155,50,55,300)'
    handler.context.step_observations = ((frame,frame), (frame,frame))
    result = handler.handle(_claim())
    assert handler.stopped_reason == 'scroll_no_progress'
    assert result.actions == len(calls) == 1 and calls[0][-5:] == ('50','155','50','55','300')
    assert [r['role'] for r in result.evidence_artifacts] == ['before','after','log']
