#!/usr/bin/env python3
"""Run only the CAN simulator and print decoded traffic.

Useful for (a) seeing the bus activity without the LLM, and (b) streaming
frames onto a real Linux SocketCAN `vcan0` interface so a separate process
(or `candump vcan0`) can observe them:

    # terminal 1 (Linux, after running setup_vcan.sh):
    CAN_INTERFACE=socketcan CAN_CHANNEL=vcan0 python scripts/run_simulator.py
    # terminal 2:
    candump vcan0
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import cantools  # noqa: E402

from src import config  # noqa: E402
from src.can_simulator import CanSimulator, make_bus  # noqa: E402
from src.signal_store import SignalStore  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Run the CAN simulator")
    p.add_argument("--scenario", default="drive",
                   choices=["drive", "parked", "fault", "lowfuel"])
    p.add_argument("--seconds", type=float, default=0,
                   help="Run for N seconds then stop (0 = until Ctrl-C)")
    args = p.parse_args()

    db = cantools.database.load_file(config.DBC_PATH)
    bus = make_bus()
    store = SignalStore(db)
    store.listen(bus)
    sim = CanSimulator(bus, db, scenario=args.scenario)
    sim.start()
    print(f"Simulator running ({config.CAN_INTERFACE}:{config.CAN_CHANNEL}, "
          f"scenario={args.scenario}). Ctrl-C to stop.\n")

    t0 = time.monotonic()
    try:
        while True:
            time.sleep(1.0)
            s = sim.state
            print(f"t={time.monotonic()-t0:6.1f}s  "
                  f"speed={s.speed_kmh:6.1f} km/h  rpm={s.rpm:6.0f}  "
                  f"gear={s.gear:5s}  coolant={s.coolant_c:4.0f}C  "
                  f"fuel={s.fuel_pct:4.1f}%  frames_decoded={store.frames_decoded}")
            if args.seconds and (time.monotonic() - t0) >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        sim.stop(); store.stop(); bus.shutdown()
        print("\nStopped.")


if __name__ == "__main__":
    main()
