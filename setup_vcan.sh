#!/usr/bin/env bash
# Set up a virtual SocketCAN interface (vcan0) on Linux.
# This is OPTIONAL — the project runs fully on the cross-platform python-can
# "virtual" bus with no setup. Use this only if you want a real kernel CAN
# interface you can inspect with candump/cansend (package: can-utils).
#
#   sudo ./setup_vcan.sh
#   CAN_INTERFACE=socketcan CAN_CHANNEL=vcan0 python scripts/run_assistant.py
#
set -euo pipefail

if [[ "$(uname)" != "Linux" ]]; then
  echo "SocketCAN is Linux-only. On macOS/Windows just use the default virtual bus."
  exit 1
fi

echo "Loading vcan kernel module..."
sudo modprobe vcan

if ip link show vcan0 &>/dev/null; then
  echo "vcan0 already exists."
else
  echo "Creating vcan0..."
  sudo ip link add dev vcan0 type vcan
fi

sudo ip link set up vcan0
echo "vcan0 is up. Inspect traffic with:  candump vcan0"
