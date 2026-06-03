import time

import can

from src.signal_store import SignalStore
from src import config
from conftest import make_frame


def _frame(db, name, signals):
    return make_frame(db, name, signals)


def test_ingest_and_decode(db):
    store = SignalStore(db)
    store.ingest(_frame(db, "PowertrainData", {
        "EngineRPM": 3000, "VehicleSpeed": 100, "ThrottlePosition": 50,
        "CoolantTemp": 88, "EngineLoad": 60, "GearPosition": "D"}))
    assert store.get_value("VehicleSpeed") == 100
    assert store.get_value("EngineRPM") == 3000
    assert str(store.get_value("GearPosition")) == "D"
    assert store.frames_decoded == 1


def test_units_attached(db):
    store = SignalStore(db)
    store.ingest(_frame(db, "PowertrainData", {
        "EngineRPM": 1000, "VehicleSpeed": 0, "ThrottlePosition": 0,
        "CoolantTemp": 20, "EngineLoad": 0, "GearPosition": "P"}))
    assert store.get("VehicleSpeed").unit == "km/h"
    assert store.get("EngineRPM").unit == "rpm"


def test_unknown_frame_ignored(db):
    store = SignalStore(db)
    store.ingest(can.Message(arbitration_id=0x7FF, data=b"\x00" * 8))
    assert store.frames_decoded == 0
    assert store.snapshot() == {}


def test_staleness(db, monkeypatch):
    store = SignalStore(db)
    store.ingest(_frame(db, "FuelData", {
        "FuelLevel": 50, "FuelRangeKm": 300,
        "InstantConsumption": 6, "AvgConsumption": 7}))
    assert store.get_value("FuelLevel") == 50
    # Force the value to look old.
    monkeypatch.setattr(config, "SIGNAL_STALE_AFTER_S", -1)
    assert store.get("FuelLevel") is None
    assert store.get_value("FuelLevel", default="n/a") == "n/a"


def test_snapshot_contains_multiple_messages(db):
    store = SignalStore(db)
    store.ingest(_frame(db, "PowertrainData", {
        "EngineRPM": 2000, "VehicleSpeed": 60, "ThrottlePosition": 30,
        "CoolantTemp": 90, "EngineLoad": 40, "GearPosition": "D"}))
    store.ingest(_frame(db, "WarningLights", {"CheckEngine": 1}))
    snap = store.snapshot()
    assert "VehicleSpeed" in snap and "CheckEngine" in snap
    assert int(snap["CheckEngine"]) == 1
