"""Charger telemetry read from the local OCPP proxy over plain HTTP.

The proxy sits next to the charge point on the LAN and serves the last
``StatusNotification`` and ``MeterValues`` values as JSON. Reading that URL on
the GX device keeps the charger visible when the internet or Home Assistant is
down. The bridge only reads numbers: it owns no command path and never writes
back.

One worker thread polls one URL in order; there is no queue to grow when the
proxy is slow. A stalled request is retried once right away, so a single
dropped LAN connection does not blank the charger for a whole interval. A
failed poll is logged once per state change and never propagates into the
GLib main loop.
"""

import json
import logging
import threading
import time
from urllib.request import urlopen

logger = logging.getLogger(__name__)


class OcppSnapshotClient:
    """Poll one URL and keep the last good snapshot until it expires."""

    def __init__(
        self,
        url,
        ttl=15.0,
        interval=5.0,
        timeout=8.0,
        retry_delay=1.0,
        fetch=None,
        clock=time.monotonic,
    ) -> None:
        self.url = url
        self.ttl = float(ttl)
        self.interval = float(interval)
        self.timeout = float(timeout)
        self.retry_delay = float(retry_delay)
        self._fetch = fetch or self._http_fetch
        self._clock = clock
        self._data = None
        self._acquired = None
        self._failing = False
        self._stopping = threading.Event()
        self._thread = None

    def _http_fetch(self):
        # LAN-only read of the operator's own proxy; no credentials in the URL.
        with urlopen(self.url, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def _attempt(self):
        """Return (payload, problem text); exactly one of them is None."""
        try:
            payload = self._fetch()
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-except
            return None, f"unavailable: {exc!r}"
        if not isinstance(payload, dict):
            return None, "ignored: not a JSON object"
        return payload, None

    def poll(self) -> bool:
        """Fetch once, with one immediate retry. Never raise."""
        problem = "unavailable: no attempt made"
        for attempt in (1, 2):
            if attempt == 2 and self._stopping.wait(self.retry_delay):
                return False
            payload, problem = self._attempt()
            if payload is None:
                continue
            self._data = payload
            self._acquired = self._clock()
            if self._failing:
                logger.info("OCPP snapshot recovered")
            self._failing = False
            return True
        if not self._failing:
            # One warning per outage, not one per poll.
            logger.warning("OCPP snapshot %s", problem)
        self._failing = True
        return False

    def snapshot(self):
        """Return the last good payload while it is fresh, else None."""
        if self._data is None or self._acquired is None:
            return None
        age = self._clock() - self._acquired
        if age < 0 or age > self.ttl:
            return None
        return dict(self._data)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="ocpp-snapshot", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stopping.is_set():
            self.poll()
            self._stopping.wait(self.interval)

    def close(self, timeout=5.0) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout)
