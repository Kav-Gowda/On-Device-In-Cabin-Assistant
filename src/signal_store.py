"""
Signal store.

Listens on the CAN bus, decodes every frame against the DBC, and keeps the
latest value of each signal together with the time it was received. This is
the only component that turns raw CAN traffic into named, scaled signals, and
it is what the tool layer queries. Decoding lazily on receipt mirrors how a
real gateway/telematics unit maintains a "signal cache".
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import can
import cantools

from . import config


@dataclass
class SignalValue:
    value: object        # float, int, or NamedSignalValue (enum) from cantools
    timestamp: float     # time.monotonic() when received
    unit: str


class SignalStore:
    """Thread-safe cache of the most recent decoded value for every signal."""

    def __init__(self, db: cantools.database.Database):
        self.db = db
        self._lock = threading.Lock()
        self._values: dict[str, SignalValue] = {}
        self._units = {
            s.name: (s.unit or "")
            for m in db.messages for s in m.signals
        }
        self._listener: threading.Thread | None = None
        self._stop = threading.Event()
        self.frames_decoded = 0

    # -- ingestion --------------------------------------------------------
    def listen(self, bus: can.BusABC) -> None:
        """Start a background thread consuming frames from `bus`."""
        self._stop.clear()
        self._listener = threading.Thread(
            target=self._loop, args=(bus,), daemon=True, name="SignalStore")
        self._listener.start()

    def stop(self) -> None:
        self._stop.set()
        if self._listener:
            self._listener.join(timeout=2.0)

    def _loop(self, bus: can.BusABC) -> None:
        while not self._stop.is_set():
            msg = bus.recv(timeout=0.2)
            if msg is not None:
                self.ingest(msg)

    def ingest(self, msg: can.Message) -> None:
        """Decode a single CAN frame and update the cache. Public for tests."""
        try:
            decoded = self.db.decode_message(msg.arbitration_id, msg.data)
        except (KeyError, ValueError, cantools.database.errors.DecodeError):
            return  # unknown id or undecodable payload — ignore, like a real ECU
        now = time.monotonic()
        with self._lock:
            for name, value in decoded.items():
                self._values[name] = SignalValue(value, now, self._units.get(name, ""))
            self.frames_decoded += 1

    # -- queries ----------------------------------------------------------
    def get(self, name: str) -> SignalValue | None:
        with self._lock:
            sv = self._values.get(name)
        if sv is None:
            return None
        if time.monotonic() - sv.timestamp > config.SIGNAL_STALE_AFTER_S:
            return None  # stale: treat as no data
        return sv

    def get_value(self, name: str, default=None):
        sv = self.get(name)
        return default if sv is None else sv.value

    def snapshot(self) -> dict[str, object]:
        """Return all currently-fresh signal values as a plain dict."""
        now = time.monotonic()
        with self._lock:
            return {
                name: sv.value for name, sv in self._values.items()
                if now - sv.timestamp <= config.SIGNAL_STALE_AFTER_S
            }

    def wait_until_populated(self, min_signals: int = 10, timeout: float = 5.0) -> bool:
        """Block until at least `min_signals` signals have been seen."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if len(self._values) >= min_signals:
                    return True
            time.sleep(0.05)
        return False
