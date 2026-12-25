"""Opt-in reset of an operator-owned disposable emulator between dataset rows."""
from __future__ import annotations

from contextlib import contextmanager
import re
import subprocess
import time


class RowResetFailed(RuntimeError):
    """The emulator must not be released as clean."""


class AvdRowSessions:
    def __init__(self, adb, serial, avd, baseline, *, run=subprocess.run):
        if (not re.fullmatch(r'emulator-[0-9]{4,5}', serial)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', avd or '')
                or baseline != 'aiqa_rows_' + avd):
            raise ValueError('A dedicated emulator and matching row baseline are required')
        self.command = [str(adb), '-s', serial]
        self.avd = avd
        self.baseline = baseline
        self.run = run
        self.blocked = False

    def _read(self, *args, timeout=12):
        reply = self.run(self.command + list(args), capture_output=True, timeout=timeout, check=False)
        lines = [line.strip() for line in reply.stdout.decode().splitlines() if line.strip()]
        if reply.returncode or not lines or (args[0] == 'emu' and lines.pop() != 'OK'):
            raise RowResetFailed()
        return lines

    def _restore(self, fence):
        try:
            if self._read('emu', 'avd', 'name') != [self.avd]:
                raise RowResetFailed()
            fence()
            self._read('emu', 'avd', 'snapshot', 'load', self.baseline)
            # The emulator console can acknowledge a load before adbd reconnects.
            # Retry only a read, never the restore or a native command.
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                try:
                    if self._read('shell', 'getprop', 'sys.boot_completed', timeout=2) == ['1']:
                        break
                except (RowResetFailed, subprocess.TimeoutExpired):
                    pass
                time.sleep(.25)
            else:
                raise RowResetFailed()
            if (self._read('emu', 'avd', 'name') != [self.avd]
                    or self._read('emu', 'avd', 'snapshot', 'get') != [self.baseline]):
                raise RowResetFailed()
        except Exception:
            self.blocked = True
            raise RowResetFailed() from None

    @contextmanager
    def __call__(self, attempt, *, fence):
        if self.blocked:
            raise RowResetFailed()
        self._restore(fence)
        try:
            yield True
        finally:
            self._restore(fence)
