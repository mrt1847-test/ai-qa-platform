"""Exercise the worker's real capture path with local model and ADB boundaries."""
from io import BytesIO
from pathlib import Path
import subprocess

from PIL import Image
import pytest

from test_android_hierarchy_reader import Boundary, SUFFIX
from test_ma04_engine_authority import choose, platform, start, ux_app, worker
from test_ma05_failure_evidence import facts, read_log
from aiqa.environments.android_app_launch import AndroidAppLauncher, AppLaunchReceipt
from aiqa.environments.android_hierarchy_reader import AndroidHierarchyReadError
from aiqa.worker.android_jobs import _live_android_capture_pair, build_operational_android_recording_handler
from aiqa.worker.runtime import WorkerRuntime, WorkerRuntimeConfig


PACKAGE = "com.example.saved"
TREE = (b'<hierarchy rotation="0"><node package="com.example.saved" '
        b'resource-id="com.example.saved:id/search" class="android.widget.Button" '
        b'text="PRIVATE_TREE_LABEL" enabled="true" clickable="true" '
        b'bounds="[2,4][22,44]"/></hierarchy>' + SUFFIX)


class RecordingDevice(Boundary):
    animate = False

    def __call__(self, argv, **kwargs):
        if self.animate and tuple(argv[3:]) == ("exec-out", "screencap", "-p"):
            image = BytesIO()
            color = "white" if self.calls.count(tuple(argv[3:])) % 2 else "black"
            Image.new("RGB", (24, 48), color).save(image, format="PNG")
            self.pixels = image.getvalue()
        return super().__call__(argv, **kwargs)


@pytest.fixture
def device(monkeypatch):
    adb = RecordingDevice()
    adb.focus = PACKAGE
    adb.xml = TREE
    monkeypatch.setattr("aiqa.environments.android_observation._run_bounded", adb)

    def launch(self, package, *, before_native_send):
        before_native_send()
        return AppLaunchReceipt(package, package + "/.Main")

    monkeypatch.setattr(AndroidAppLauncher, "launch", launch)
    return adb


@pytest.fixture
def root(tmp_path_factory):
    # Keep the child process working directory below the Windows path limit.
    return tmp_path_factory.mktemp("rec")


def record(platform, root):
    pc = worker(platform, serial="emulator-5580")
    choose(platform, pc)
    handler = build_operational_android_recording_handler(
        adb_path=Path("C:/sdk/adb.exe"), serial=pc.serial, expected_avd="AIQA_API36",
        runtime_root=root, client=pc.client,
    )
    sent = []

    def send(argv, timeout):
        sent.append(tuple(argv[4:]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    handler.driver._runner = send
    assert start(platform).status_code == 201
    runtime = WorkerRuntime(pc.client, WorkerRuntimeConfig(pc.boot, frozenset({"recording"})),
                            handler, inventory_provider=lambda: pc.payload)
    report = runtime.run_once()
    assert report.finished, report
    assert handler.session_result is not None, handler.stopped_reason
    return handler.session_result, sent


def test_same_pixels_but_different_button_blocks_the_original_tap(platform, device, root):
    def switch_target():
        device.xml = TREE.replace(b":id/search", b":id/buy")

    device.after_dump = switch_target
    result, sent = record(platform, root)
    assert sent == [] and result.native_actions == 0
    assert result.reason == "screen_drift"
    assert not result.ambiguous_dispatch and not result.review_pending
    assert result.action_mapping == "{}" and result.model_requests == 1
    action, objects, events = facts(platform)
    assert action[1:] == ("lookup_failed", 1) and events == 0
    log = read_log(platform, objects)
    assert log["state"] == "not_sent" and log["native_calls"] == 0
    assert "PRIVATE_TREE_LABEL" not in str(log)


def test_animation_on_same_button_keeps_original_point_and_xml_local(platform, device, root):
    device.animate = True
    result, sent = record(platform, root)
    assert result.review_pending and result.evidence_complete
    assert sent == [("input", "tap", "12", "24")]
    assert result.model_requests == 2
    import sqlite3
    from test_ma05_recording_review_ui import page
    with sqlite3.connect(platform['database']) as db:
        frames = db.execute("""SELECT action_id,owner_id,role,content_hash FROM artifact_objects
            WHERE action_id LIKE 'ma-%' AND media_type='image/png' ORDER BY rowid""").fetchall()
    assert [row[2] for row in frames] == ['before','before']
    proof = read_log(platform, facts(platform)[1])
    assert proof['schema'] == 'mobile-agent-step-v2' and proof['after_image_hash'] == frames[1][3]
    html, timeline = page(platform, frames[0][1], frames[0][0])
    assert 'data-ready="true"' in html
    # Only the app preparation has an independent after frame. Taps reuse the next before frame.
    assert html.count('data-role="after"') == html.count('앱 준비 후 화면</strong>') == 1
    assert 'alt="탭 직전"' in html and 'data-marks=' in html
    assert any(item['after']=='not_required' for item in timeline['actions'])
    assert 'alt="녹화 종료 판단 화면"' in html
    assert timeline['actions'][-1]['label'] == '녹화 종료 판단'
    _check_recording_reference(platform, frames)
    assert "PRIVATE_TREE_LABEL" not in str(read_log(platform, facts(platform)[1]))
    assert all(b"PRIVATE_TREE_LABEL" not in req.content for req in platform["model_sent"])
    for path in root.rglob("*"):
        if path.is_file():
            assert b"PRIVATE_TREE_LABEL" not in path.read_bytes(), path


def _check_recording_reference(platform, frames):
    import asyncio
    import sqlite3
    import httpx
    from ux_support import session

    project, recording = platform['project'], frames[-1][1]
    with sqlite3.connect(platform['database']) as db:
        case, image = db.execute("""SELECT r.case_id, a.artifact_id FROM recordings r
            JOIN artifact_objects a ON a.owner_id=r.recording_id AND a.project_id=r.project_id
            WHERE r.recording_id=? AND a.role='before' AND a.action_id=?""",
            (recording, frames[-1][0])).fetchone()

    async def panel():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=platform['app']),base_url='http://127.0.0.1') as client:
            headers = await session(client, project)
            result = await client.get(f'/ui/projects/{project}/cases/{case}/recordings',
                                      params={'panel':'steps','recording':recording},headers=headers)
            assert result.status_code == 200
            return result.text

    body = asyncio.run(panel())
    final = body.split('data-final-expectation', 1)[1]
    assert 'Done' in final and f'data-artifact="{image}"' in final
    assert '개별 어설션의 판정 기록은 없습니다' in final and 'data-state="satisfied"' not in body
    assert body.count('data-step-action=') == 1 and body.count('<img ') == 2
    # Losing the exact observation must not promote the last tap's screenshot.
    with sqlite3.connect(platform['database']) as db:
        db.execute("UPDATE artifact_objects SET custody='expired' WHERE artifact_id=?", (image,))
    unavailable = asyncio.run(panel()).split('data-final-expectation', 1)[1]
    assert '확인할 수 없습니다' in unavailable and '<img ' not in unavailable


@pytest.mark.parametrize("invalid", ["foreign_app", "broken_xml"])
def test_untrusted_capture_stops_before_model_or_tap(platform, device, root, invalid):
    if invalid == "foreign_app":
        device.focus = "com.other.app"
    else:
        device.xml = b"<hierarchy>" + SUFFIX
    result, sent = record(platform, root)
    assert sent == [] and result.model_requests == 0
    assert not result.review_pending and not result.ambiguous_dispatch


def test_transient_read_retries_only_the_observation_and_keeps_pixel_fallback(platform, device, root):
    device.xml = b"ERROR: could not get idle state.\n"

    def recover():
        device.xml = b'<hierarchy rotation="0"/>' + SUFFIX

    device.after_dump = recover
    result, sent = record(platform, root)
    assert result.review_pending and sent == [("input", "tap", "12", "24")]
    assert result.model_requests == 2
    assert device.calls.count(("exec-out", "uiautomator", "dump", "/proc/self/fd/1")) >= 3


def test_no_resource_id_still_blocks_changed_pixels(platform, device, root):
    device.xml = TREE.replace(b"com.example.saved:id/search", b"")
    device.animate = True
    result, sent = record(platform, root)
    assert result.reason == "screen_drift" and sent == []
    assert result.model_requests == 1 and not result.ambiguous_dispatch


@pytest.mark.parametrize("stop", ["cancel", "deadline"])
def test_recording_checks_authority_before_retrying_a_read(device, stop):
    capture, _ = _live_android_capture_pair(
        adb_path=Path("C:/sdk/adb.exe"), serial="emulator-5580", expected_avd="AIQA_API36"
    )
    dump = ("exec-out", "uiautomator", "dump", "/proc/self/fd/1")
    device.xml = b"ERROR: could not get idle state.\n"
    read = capture.for_recording(
        package=PACKAGE,
        allowed=lambda: stop != "cancel" or dump not in device.calls,
        remaining=lambda: 0 if stop == "deadline" and dump in device.calls else 5,
    )
    with pytest.raises(AndroidHierarchyReadError, match="observation_not_allowed"):
        read()
    assert device.calls.count(dump) == 1
    assert ("exec-out", "screencap", "-p") not in device.calls
