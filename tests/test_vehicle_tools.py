import can

from src.signal_store import SignalStore
from src.vehicle_tools import VehicleTools, TOOL_SCHEMAS, TOOL_NAMES
from conftest import make_frame


def _frame(db, name, signals):
    return make_frame(db, name, signals)


def _tools_with(db, frames):
    store = SignalStore(db)
    for name, sig in frames:
        store.ingest(_frame(db, name, sig))
    return VehicleTools(store)


def test_driving_status(db):
    tools = _tools_with(db, [("PowertrainData", {
        "EngineRPM": 2500, "VehicleSpeed": 88, "ThrottlePosition": 40,
        "CoolantTemp": 90, "EngineLoad": 55, "GearPosition": "D"})])
    out = tools.get_driving_status()
    assert out["speed_kmh"] == 88
    assert out["engine_rpm"] == 2500
    assert out["gear"] == "D"


def test_active_warnings_filters_only_active(db):
    tools = _tools_with(db, [("WarningLights", {
        "CheckEngine": 1, "TirePressureLow": 1, "ABSFault": 0})])
    out = tools.get_active_warnings()
    codes = {w["code"] for w in out["warnings"]}
    assert out["active_count"] == 2
    assert codes == {"CheckEngine", "TirePressureLow"}
    assert "ABSFault" not in codes


def test_doors_all_closed(db):
    tools = _tools_with(db, [("BodyData", {
        "DriverSeatbelt": 1, "PassengerSeatbelt": 1, "Headlights": "LowBeam"})])
    out = tools.get_doors_and_safety()
    assert out["all_closed"] is True
    assert out["open_doors"] == []
    assert out["driver_seatbelt_fastened"] is True
    assert out["headlights"] == "LowBeam"


def test_doors_open_detected(db):
    tools = _tools_with(db, [("BodyData", {"DoorFrontLeft": 1, "TrunkOpen": 1})])
    out = tools.get_doors_and_safety()
    assert out["all_closed"] is False
    assert "front-left door" in out["open_doors"]
    assert "trunk" in out["open_doors"]


def test_dispatch_known_and_unknown(db):
    tools = _tools_with(db, [("FuelData", {
        "FuelLevel": 40, "FuelRangeKm": 250,
        "InstantConsumption": 6, "AvgConsumption": 7})])
    ok = tools.dispatch("get_fuel_status", {})
    assert ok["fuel_level_pct"] == 40
    bad = tools.dispatch("nonexistent_tool", {})
    assert "error" in bad


def test_schema_matches_methods(db):
    tools = VehicleTools(SignalStore(db))
    for name in TOOL_NAMES:
        assert callable(getattr(tools, name)), f"missing impl for {name}"
    # schema is well-formed for Ollama
    for t in TOOL_SCHEMAS:
        assert t["type"] == "function"
        assert "name" in t["function"] and "description" in t["function"]


def test_missing_data_returns_none(db):
    tools = VehicleTools(SignalStore(db))  # empty store
    out = tools.get_driving_status()
    assert out["speed_kmh"] is None
