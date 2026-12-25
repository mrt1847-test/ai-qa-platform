"""Short-lived target lookup for a single sealed input. No model or device writes."""
from dataclasses import replace

from aiqa.environments.android_hierarchy_reader import AndroidHierarchyReader, AndroidHierarchyReadError
from aiqa.replay.readiness import ReadinessTimeout, wait_for_bound_tap
from aiqa.replay.targets import TargetMismatch, resolve_bound_tap


class LayoutShift(TargetMismatch):
    """The exact approved element moved after lookup but is still uniquely identified."""
    def __init__(self, action):
        super().__init__('target_changed_before_dispatch')
        self.action = action


class BoundTap:
    def __init__(self, step, package, capture, checkpoint, timeout, clock, pause):
        self.step, self.package = step, package
        self.capture, self.checkpoint = capture, checkpoint
        self.clock, self.pause = clock, pause
        self.deadline = clock() + timeout
        self.last = self.action = None

    def remaining(self):
        remaining = self.deadline - self.clock()
        if remaining <= 0:
            raise ReadinessTimeout(self.last)
        return remaining

    def _capture(self):
        self.checkpoint()
        remaining = self.remaining()
        try:
            if hasattr(self.capture, 'observer'):
                reader = AndroidHierarchyReader(self.capture.observer, package=self.package,
                    checkpoint=self.checkpoint, command_timeout=min(15, remaining), total_timeout=remaining)
                frame, foreground = reader.capture_once()
                if foreground != self.package:
                    raise TargetMismatch('target_app_changed')
            else:
                frame = self.capture()
        except AndroidHierarchyReadError as exc:
            self.checkpoint()
            if str(exc) == 'foreground_outside_target':
                raise TargetMismatch('target_app_changed') from exc
            if exc.transient:
                return None
            raise TargetMismatch('target_observation_failed') from exc
        self.last = replace(frame, dom='', stdout='', messages=(), reasoning='')
        self.checkpoint()
        self.remaining()
        return frame

    def find(self):
        if self.package != self.step.target_binding['package'] or self.capture is None:
            raise TargetMismatch('target_app_changed')
        _, self.action = wait_for_bound_tap(self._capture, self.step, self.package, self.checkpoint,
                                            timeout=self.remaining(), clock=self.clock, pause=self.pause)
        return self.last

    def confirm(self):
        frame = self._capture()
        current = None if frame is None else resolve_bound_tap(self.step, frame, self.package)
        if current is not None and current != self.action and self.step.target_binding['mode'] == 'element':
            raise LayoutShift(current)
        if current is None or current != self.action:
            raise TargetMismatch('target_changed_before_dispatch')
        self.remaining()


def guard_fixed_action(step, frame, live, package, checkpoint, timeout):
    """Check the foreground and approved crop without granting any relocation."""
    from aiqa.replay.android_binding import screen_state
    from aiqa.replay.readiness import target_patch_matches
    if hasattr(live, 'observer') and package:
        reader = AndroidHierarchyReader(live.observer, package=package, checkpoint=checkpoint,
                                        command_timeout=min(15, timeout), total_timeout=timeout)
        frame, foreground = reader.capture_once()
        if foreground != package:
            raise TargetMismatch('target_app_changed')
    if not frame.dom.lstrip().startswith('<'):
        if package and hasattr(live, 'observer'):
            raise TargetMismatch('target_observation_failed')
        return frame
    if not package:
        return frame
    try:
        state = screen_state(frame, package)
        if state != 'ready':
            raise TargetMismatch('loading_timeout' if state == 'loading' else state)
        if step.readiness and not target_patch_matches(frame, step.readiness):
            raise TargetMismatch('fixed_target_changed')
    except TargetMismatch as exc:
        exc.last_observation = replace(frame, dom='', stdout='', messages=(), reasoning='')
        raise
    return replace(frame, dom='', stdout='', messages=(), reasoning='')
