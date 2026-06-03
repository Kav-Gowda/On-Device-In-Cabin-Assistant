"""
Vehicle tool layer.

These are the functions the assistant exposes to the LLM as callable "tools".
Each returns a small, structured dict that is cheap to serialize into the
model context. Keeping the surface small and well-described matters a lot for
small models: fewer, clearer tools call far more reliably than one giant
"get everything" function.

`TOOL_SCHEMAS` is the JSON-schema description passed to Ollama's /api/chat
`tools` parameter. `dispatch()` maps a tool name + args to the implementation.
"""
from __future__ import annotations

from typing import Any

from .signal_store import SignalStore

# Human-friendly labels for warning telltales.
WARNING_LABELS = {
    "CheckEngine": "Check engine (MIL)",
    "OilPressureLow": "Low oil pressure",
    "BatteryChargeWarn": "Battery / charging system",
    "ABSFault": "ABS fault",
    "TirePressureLow": "Low tire pressure (TPMS)",
    "BrakeFault": "Brake system fault",
    "AirbagFault": "Airbag / SRS fault",
    "CoolantTempHigh": "Coolant temperature high",
}

DOOR_LABELS = {
    "DoorFrontLeft": "front-left door",
    "DoorFrontRight": "front-right door",
    "DoorRearLeft": "rear-left door",
    "DoorRearRight": "rear-right door",
    "TrunkOpen": "trunk",
}


class VehicleTools:
    """Bind tool implementations to a live SignalStore."""

    def __init__(self, store: SignalStore):
        self.store = store

    # -- individual tools -------------------------------------------------
    def get_driving_status(self) -> dict[str, Any]:
        """Speed, engine RPM, gear, throttle and engine load."""
        g = self.store.get_value
        return {
            "speed_kmh": _num(g("VehicleSpeed")),
            "engine_rpm": _num(g("EngineRPM")),
            "gear": _str(g("GearPosition")),
            "throttle_pct": _num(g("ThrottlePosition")),
            "engine_load_pct": _num(g("EngineLoad")),
            "handbrake_engaged": _bool(g("HandbrakeEngaged")),
        }

    def get_fuel_status(self) -> dict[str, Any]:
        """Fuel level, estimated range, and consumption."""
        g = self.store.get_value
        return {
            "fuel_level_pct": _num(g("FuelLevel")),
            "estimated_range_km": _num(g("FuelRangeKm")),
            "instant_consumption_l_per_100km": _num(g("InstantConsumption")),
            "average_consumption_l_per_100km": _num(g("AvgConsumption")),
        }

    def get_active_warnings(self) -> dict[str, Any]:
        """List of currently active warning/telltale lamps."""
        active = []
        for sig, label in WARNING_LABELS.items():
            if _bool(self.store.get_value(sig)):
                active.append({"code": sig, "description": label})
        coolant = _num(self.store.get_value("CoolantTemp"))
        return {"active_count": len(active), "warnings": active,
                "coolant_temp_c": coolant}

    def get_climate_status(self) -> dict[str, Any]:
        """Cabin temperature, set temperature, fan and AC state."""
        g = self.store.get_value
        return {
            "cabin_temp_c": _num(g("CabinTemp")),
            "set_temp_c": _num(g("SetTempDriver")),
            "fan_speed": _num(g("FanSpeed")),
            "ac_on": _bool(g("AcEnabled")),
            "recirculation_on": _bool(g("RecirculationEnabled")),
        }

    def get_doors_and_safety(self) -> dict[str, Any]:
        """Door/trunk open state, seatbelts and lighting."""
        g = self.store.get_value
        open_items = [label for sig, label in DOOR_LABELS.items()
                      if _bool(g(sig))]
        return {
            "open_doors": open_items,
            "all_closed": len(open_items) == 0,
            "driver_seatbelt_fastened": _bool(g("DriverSeatbelt")),
            "passenger_seatbelt_fastened": _bool(g("PassengerSeatbelt")),
            "headlights": _str(g("Headlights")),
        }

    def get_battery_status(self) -> dict[str, Any]:
        """12V system voltage and high-voltage battery state of charge."""
        g = self.store.get_value
        return {
            "battery_voltage_v": _num(g("BatteryVoltage")),
            "hv_state_of_charge_pct": _num(g("HvBatterySoC")),
            "battery_temp_c": _num(g("BatteryTemp")),
        }

    # -- dispatch ---------------------------------------------------------
    def dispatch(self, name: str, arguments: dict | None = None) -> dict[str, Any]:
        fn = getattr(self, name, None)
        if fn is None or name not in TOOL_NAMES:
            return {"error": f"unknown tool '{name}'"}
        try:
            return fn()
        except Exception as exc:  # never let a tool crash the chat loop
            return {"error": f"tool '{name}' failed: {exc}"}


# --- helpers to coerce cantools values into JSON-friendly scalars --------
def _num(v):
    if v is None:
        return None
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _bool(v):
    return None if v is None else bool(int(v))


def _str(v):
    return None if v is None else str(v)


# --- tool schema passed to the model ------------------------------------
def _tool(name: str, description: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    }


TOOL_SCHEMAS = [
    _tool("get_driving_status",
          "Current speed (km/h), engine RPM, gear, throttle and handbrake."),
    _tool("get_fuel_status",
          "Fuel level percent, estimated remaining range in km, and fuel consumption."),
    _tool("get_active_warnings",
          "Which dashboard warning lights / telltales are currently on, and coolant temperature."),
    _tool("get_climate_status",
          "Cabin temperature, set temperature, fan speed, and AC / recirculation state."),
    _tool("get_doors_and_safety",
          "Whether any doors or the trunk are open, seatbelt status, and headlight state."),
    _tool("get_battery_status",
          "12V battery voltage and high-voltage battery state of charge."),
]

TOOL_NAMES = {t["function"]["name"] for t in TOOL_SCHEMAS}
