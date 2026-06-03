"""
Vehicle CAN simulator.

Generates realistic, time-varying signals from a small driving model and
publishes them as *encoded* CAN frames onto a python-can bus, using the DBC
to encode. This mimics how real ECUs broadcast periodic frames; downstream
code only ever sees raw CAN frames, exactly as it would on a real vehicle.

The simulator is deliberately simple physics-lite: it is meant to produce
plausible, correlated values (RPM tracks speed and gear, coolant warms up,
fuel slowly drains) rather than to be an accurate vehicle dynamics model.
"""
from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass, field

import can
import cantools

from . import config


@dataclass
class VehicleState:
    """Ground-truth physical state the simulator evolves over time."""
    speed_kmh: float = 0.0
    rpm: float = 800.0           # idle
    gear: str = "P"
    throttle_pct: float = 0.0
    coolant_c: float = 20.0      # cold start
    engine_load_pct: float = 5.0
    fuel_pct: float = 72.0
    fuel_range_km: float = 540.0
    instant_l100: float = 0.0
    avg_l100: float = 6.8
    cabin_c: float = 19.0
    set_temp_c: float = 21.0
    fan_speed: int = 2
    ac_on: bool = True
    recirc: bool = False
    batt_voltage: float = 12.6
    hv_soc_pct: float = 64.0
    batt_temp_c: float = 22.0
    # bodywork / discrete
    doors: dict = field(default_factory=lambda: {
        "DoorFrontLeft": 0, "DoorFrontRight": 0,
        "DoorRearLeft": 0, "DoorRearRight": 0, "TrunkOpen": 0})
    driver_belt: int = 1
    passenger_belt: int = 0
    handbrake: int = 1
    headlights: str = "Off"
    turn_left: int = 0
    turn_right: int = 0
    # telltales
    warnings: dict = field(default_factory=lambda: {
        "CheckEngine": 0, "OilPressureLow": 0, "BatteryChargeWarn": 0,
        "ABSFault": 0, "TirePressureLow": 0, "BrakeFault": 0,
        "AirbagFault": 0, "CoolantTempHigh": 0})


# Periodic cycle times (seconds) per message, matching the DBC comments.
CYCLE_TIMES = {
    "PowertrainData": 0.05,
    "FuelData": 1.0,
    "BodyData": 0.1,
    "WarningLights": 0.2,
    "ClimateData": 0.5,
    "BatteryData": 1.0,
}


class CanSimulator:
    """Runs a background thread that evolves state and broadcasts CAN frames."""

    def __init__(self, bus: can.BusABC, db: cantools.database.Database,
                 scenario: str = "drive", seed: int | None = 42):
        self.bus = bus
        self.db = db
        self.scenario = scenario
        self.state = VehicleState()
        self._rng = random.Random(seed)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sent: dict[str, float] = {}
        self._t0 = time.monotonic()
        self._apply_scenario(scenario)

    # -- scenario presets -------------------------------------------------
    def _apply_scenario(self, scenario: str) -> None:
        s = self.state
        if scenario == "parked":
            s.gear, s.handbrake = "P", 1
        elif scenario == "fault":
            # A vehicle showing a couple of active telltales for demos.
            s.warnings["CheckEngine"] = 1
            s.warnings["TirePressureLow"] = 1
            s.coolant_c = 30.0
        elif scenario == "lowfuel":
            s.fuel_pct = 6.0
            s.fuel_range_km = 42.0
            s.warnings = s.warnings  # keep
        # "drive" is the default evolving scenario.

    # -- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="CanSimulator")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    # -- main loop --------------------------------------------------------
    def _run(self) -> None:
        tick = 0.02  # 50 Hz scheduler
        while not self._stop.is_set():
            now = time.monotonic()
            self._evolve(tick)
            for name, period in CYCLE_TIMES.items():
                if now - self._last_sent.get(name, 0.0) >= period:
                    self._send(name)
                    self._last_sent[name] = now
            time.sleep(tick)

    # -- physics-lite evolution ------------------------------------------
    def _evolve(self, dt: float) -> None:
        s = self.state
        if self.scenario == "drive":
            t = time.monotonic() - self._t0
            # Smooth target speed: a gentle urban/highway drive cycle.
            target = 50 + 45 * math.sin(t / 25.0) + 10 * math.sin(t / 7.0)
            target = max(0.0, target)
            s.speed_kmh += (target - s.speed_kmh) * min(1.0, dt * 0.8)
            s.throttle_pct = max(0.0, min(100.0, (target - s.speed_kmh) * 5 + 8))
            s.handbrake = 1 if s.speed_kmh < 1 else 0
            s.gear = self._gear_for_speed(s.speed_kmh)
            s.headlights = "LowBeam" if (int(t) // 30) % 2 else "Off"
            s.turn_left = 1 if 12 <= (t % 30) < 14 else 0
        # RPM follows speed + gear ratio, with idle floor.
        ratio = {"P": 0, "R": 60, "N": 0, "D": 0,
                 "Gear1": 95, "Gear2": 62, "Gear3": 45,
                 "Gear4": 35, "Gear5": 28, "Gear6": 23}.get(s.gear, 40)
        s.rpm = 800 + s.speed_kmh * ratio if s.speed_kmh > 1 else 800 + s.throttle_pct * 15
        s.rpm = min(s.rpm, 6500)
        s.engine_load_pct = min(100.0, 5 + s.throttle_pct * 0.85)
        # Coolant warms toward ~92C.
        s.coolant_c += (92.0 - s.coolant_c) * min(1.0, dt * 0.02)
        if s.coolant_c > 119:
            s.warnings["CoolantTempHigh"] = 1
        # Fuel burn proportional to load/speed.
        burn = (s.engine_load_pct / 100.0) * 0.0009 + 0.00002
        s.fuel_pct = max(0.0, s.fuel_pct - burn)
        s.instant_l100 = min(25.5, (s.engine_load_pct / 100.0) * 18 + 0.4)
        s.fuel_range_km = max(0.0, s.fuel_pct / 100.0 * 750)
        if s.fuel_pct < 8:
            pass  # low-fuel telltale would live on its own signal in a real car
        # Cabin temp drifts toward set point when AC on.
        if s.ac_on:
            s.cabin_c += (s.set_temp_c - s.cabin_c) * min(1.0, dt * 0.03)
        s.batt_voltage = 14.1 if s.rpm > 900 else 12.5
        s.hv_soc_pct = max(0.0, min(100.0, s.hv_soc_pct - burn * 2))

    @staticmethod
    def _gear_for_speed(kmh: float) -> str:
        if kmh < 1:
            return "P"
        for thr, g in [(15, "Gear1"), (30, "Gear2"), (50, "Gear3"),
                       (75, "Gear4"), (100, "Gear5")]:
            if kmh < thr:
                return g
        return "Gear6"

    # -- encode & transmit ------------------------------------------------
    def _send(self, msg_name: str) -> None:
        s = self.state
        payloads = {
            "PowertrainData": {
                "EngineRPM": round(s.rpm, 2), "VehicleSpeed": round(s.speed_kmh, 2),
                "ThrottlePosition": round(s.throttle_pct, 1),
                "CoolantTemp": int(round(s.coolant_c)),
                "EngineLoad": round(s.engine_load_pct, 1), "GearPosition": s.gear},
            "FuelData": {
                "FuelLevel": round(s.fuel_pct, 1),
                "FuelRangeKm": int(s.fuel_range_km),
                "InstantConsumption": round(s.instant_l100, 1),
                "AvgConsumption": round(s.avg_l100, 1)},
            "BodyData": {
                **s.doors, "DriverSeatbelt": s.driver_belt,
                "PassengerSeatbelt": s.passenger_belt,
                "HandbrakeEngaged": s.handbrake, "Headlights": s.headlights,
                "TurnSignalLeft": s.turn_left, "TurnSignalRight": s.turn_right},
            "WarningLights": dict(s.warnings),
            "ClimateData": {
                "CabinTemp": round(s.cabin_c * 2) / 2,
                "SetTempDriver": round(s.set_temp_c * 2) / 2,
                "FanSpeed": s.fan_speed, "AcEnabled": int(s.ac_on),
                "RecirculationEnabled": int(s.recirc)},
            "BatteryData": {
                "BatteryVoltage": round(s.batt_voltage, 2),
                "HvBatterySoC": round(s.hv_soc_pct, 1),
                "BatteryTemp": int(round(s.batt_temp_c))},
        }[msg_name]

        message = self.db.get_message_by_name(msg_name)
        data = message.encode(payloads, strict=False)
        frame = can.Message(arbitration_id=message.frame_id,
                            data=data, is_extended_id=False)
        try:
            self.bus.send(frame, timeout=0.1)
        except can.CanError:
            pass  # bus closing during shutdown


def make_bus() -> can.BusABC:
    """Create the configured CAN bus (virtual by default, socketcan optional)."""
    if config.CAN_INTERFACE == "virtual":
        return can.Bus(interface="virtual", channel=config.CAN_CHANNEL,
                       receive_own_messages=True)
    return can.Bus(interface=config.CAN_INTERFACE, channel=config.CAN_CHANNEL)
