"""
Generate the demo CAN database (config/vehicle.dbc) programmatically.

Hand-writing DBC headers is error-prone (the NS_ section grammar is strict),
so we build the database with cantools' object model and serialize it. This
guarantees the resulting file round-trips cleanly through any DBC parser.

Run once to (re)create the DBC:
    python scripts/generate_dbc.py
"""
from __future__ import annotations

import os
from collections import OrderedDict

from cantools.database.can import Database, Message, Signal, Node
from cantools.database.conversion import BaseConversion


def sig(name, start, length, *, scale=1, offset=0, signed=False,
        unit="", minimum=None, maximum=None, choices=None, comment=None):
    conv = BaseConversion.factory(
        scale=scale,
        offset=offset,
        choices=OrderedDict(choices) if choices else None,
    )
    return Signal(
        name=name, start=start, length=length,
        byte_order="little_endian", is_signed=signed,
        conversion=conv, minimum=minimum, maximum=maximum,
        unit=unit, comment=comment, receivers=["IPC"],
    )


def build() -> Database:
    powertrain = Message(
        frame_id=0x100, name="PowertrainData", length=8, senders=["PCM"],
        cycle_time=50, comment="Primary powertrain status frame, 50ms cycle",
        signals=[
            sig("EngineRPM", 0, 16, scale=0.25, unit="rpm", minimum=0, maximum=16383.75),
            sig("VehicleSpeed", 16, 16, scale=0.01, unit="km/h", minimum=0, maximum=655.35),
            sig("ThrottlePosition", 32, 8, scale=0.4, unit="%", minimum=0, maximum=100),
            sig("CoolantTemp", 40, 8, scale=1, offset=-40, unit="degC", minimum=-40, maximum=215),
            sig("EngineLoad", 48, 8, scale=0.4, unit="%", minimum=0, maximum=100),
            sig("GearPosition", 56, 4, unit="", minimum=0, maximum=15, choices={
                0: "P", 1: "R", 2: "N", 3: "D", 4: "Gear1", 5: "Gear2",
                6: "Gear3", 7: "Gear4", 8: "Gear5", 9: "Gear6"}),
        ],
    )

    fuel = Message(
        frame_id=0x200, name="FuelData", length=8, senders=["PCM"],
        cycle_time=1000, comment="Fuel and consumption data, 1000ms cycle",
        signals=[
            sig("FuelLevel", 0, 8, scale=0.4, unit="%", minimum=0, maximum=100),
            sig("FuelRangeKm", 8, 16, unit="km", minimum=0, maximum=65535),
            sig("InstantConsumption", 24, 8, scale=0.1, unit="L/100km", minimum=0, maximum=25.5),
            sig("AvgConsumption", 32, 8, scale=0.1, unit="L/100km", minimum=0, maximum=25.5),
        ],
    )

    body = Message(
        frame_id=0x300, name="BodyData", length=8, senders=["BCM"],
        cycle_time=100, comment="Doors, belts, lights, 100ms cycle",
        signals=[
            sig("DoorFrontLeft", 0, 1), sig("DoorFrontRight", 1, 1),
            sig("DoorRearLeft", 2, 1), sig("DoorRearRight", 3, 1),
            sig("TrunkOpen", 4, 1), sig("DriverSeatbelt", 5, 1),
            sig("PassengerSeatbelt", 6, 1), sig("HandbrakeEngaged", 7, 1),
            sig("Headlights", 8, 2, choices={
                0: "Off", 1: "Parking", 2: "LowBeam", 3: "HighBeam"}),
            sig("TurnSignalLeft", 10, 1), sig("TurnSignalRight", 11, 1),
        ],
    )

    warnings = Message(
        frame_id=0x400, name="WarningLights", length=8, senders=["PCM"],
        cycle_time=200, comment="Telltale / warning lamp bitfield, 200ms cycle",
        signals=[
            sig("CheckEngine", 0, 1), sig("OilPressureLow", 1, 1),
            sig("BatteryChargeWarn", 2, 1), sig("ABSFault", 3, 1),
            sig("TirePressureLow", 4, 1), sig("BrakeFault", 5, 1),
            sig("AirbagFault", 6, 1), sig("CoolantTempHigh", 7, 1),
        ],
    )

    climate = Message(
        frame_id=0x500, name="ClimateData", length=8, senders=["BCM"],
        cycle_time=500, comment="HVAC / climate control state, 500ms cycle",
        signals=[
            sig("CabinTemp", 0, 8, scale=0.5, offset=-40, unit="degC", minimum=-40, maximum=87.5),
            sig("SetTempDriver", 8, 8, scale=0.5, unit="degC", minimum=0, maximum=40),
            sig("FanSpeed", 16, 4, minimum=0, maximum=7),
            sig("AcEnabled", 20, 1), sig("RecirculationEnabled", 21, 1),
        ],
    )

    battery = Message(
        frame_id=0x600, name="BatteryData", length=8, senders=["PCM"],
        cycle_time=1000, comment="12V and HV battery data, 1000ms cycle",
        signals=[
            sig("BatteryVoltage", 0, 16, scale=0.01, unit="V", minimum=0, maximum=655.35),
            sig("HvBatterySoC", 16, 8, scale=0.4, unit="%", minimum=0, maximum=100),
            sig("BatteryTemp", 24, 8, scale=1, offset=-40, unit="degC", minimum=-40, maximum=215),
        ],
    )

    nodes = [Node("PCM"), Node("BCM"), Node("IPC"), Node("TCU")]
    return Database(
        messages=[powertrain, fuel, body, warnings, climate, battery],
        nodes=nodes,
        version="in-cabin-assistant demo bus v1.0",
    )


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "..", "config", "vehicle.dbc")
    out = os.path.abspath(out)
    db = build()
    with open(out, "w", newline="") as f:
        f.write(db.as_dbc_string())
    print(f"Wrote {out} with {len(db.messages)} messages.")


if __name__ == "__main__":
    main()
