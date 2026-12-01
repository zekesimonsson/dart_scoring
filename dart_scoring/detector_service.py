"""
The dart detection as seen from the scoreboard: the systemd user service
`dart-detect` (systemd/dart-detect.service), so the page can show whether it
runs and restart it (e.g. after the Pi booted with darts in the board).
"""

import logging
import subprocess
import threading
import time

SERVICE = "dart-detect"
STATUS_SECONDS = 2  # how long a looked-up status is reused (the page polls every second)

log = logging.getLogger(__name__)


class DetectorService:
    """Status and restart of the detection service through `systemctl --user`."""

    def __init__(self, service: str = SERVICE):
        self.service = service
        self._lock = threading.Lock()
        self._status = ("unknown", 0.0)

    def _systemctl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["systemctl", "--user", *args, self.service],
                              capture_output=True, text=True, timeout=15, check=False)

    def status(self) -> str:
        """systemd's state: active, activating, inactive, failed, ... or unknown."""
        with self._lock:
            status, when = self._status
            if time.monotonic() - when < STATUS_SECONDS:
                return status
            try:
                status = self._systemctl("is-active").stdout.strip() or "unknown"
            except (OSError, subprocess.SubprocessError):
                status = "unknown"
            self._status = (status, time.monotonic())
            return status

    def restart(self) -> None:
        """(Re)start the detection; it takes the empty board as it starts."""
        log.info("Startar om pilavkänningen")
        result = self._systemctl("restart")
        with self._lock:
            self._status = ("unknown", 0.0)
        if result.returncode != 0:
            raise ValueError(f"Kunde inte starta pilavkänningen: {result.stderr.strip()}")
