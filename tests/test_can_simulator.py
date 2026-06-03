import time

from src.can_simulator import CanSimulator, make_bus
from src.signal_store import SignalStore


def test_simulator_emits_all_messages(db):
    bus = make_bus()
    store = SignalStore(db)
    store.listen(bus)
    sim = CanSimulator(bus, db, scenario="drive")
    sim.start()
    try:
        assert store.wait_until_populated(min_signals=30, timeout=5)
        snap = store.snapshot()
        # signals from every message group should be present
        for sig in ["VehicleSpeed", "FuelLevel", "DriverSeatbelt",
                    "CheckEngine", "CabinTemp", "BatteryVoltage"]:
            assert sig in snap, f"{sig} missing from snapshot"
    finally:
        sim.stop(); store.stop(); bus.shutdown()


def test_fault_scenario_sets_warnings(db):
    bus = make_bus()
    store = SignalStore(db)
    store.listen(bus)
    sim = CanSimulator(bus, db, scenario="fault")
    sim.start()
    try:
        store.wait_until_populated(min_signals=30, timeout=5)
        time.sleep(0.5)
        assert int(store.get_value("CheckEngine")) == 1
        assert int(store.get_value("TirePressureLow")) == 1
    finally:
        sim.stop(); store.stop(); bus.shutdown()


def test_drive_scenario_speed_changes(db):
    bus = make_bus()
    store = SignalStore(db)
    store.listen(bus)
    sim = CanSimulator(bus, db, scenario="drive")
    sim.start()
    try:
        store.wait_until_populated(min_signals=15, timeout=5)
        time.sleep(0.5)
        first = store.get_value("VehicleSpeed")
        time.sleep(1.5)
        second = store.get_value("VehicleSpeed")
        # speed should evolve (not be frozen)
        assert first != second
    finally:
        sim.stop(); store.stop(); bus.shutdown()
