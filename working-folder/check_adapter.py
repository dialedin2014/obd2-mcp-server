"""
Talk to the OBD adapter directly with python-obd, without MCP in the way.

Run this before wiring the adapter into Claude: if this script can't read the
truck, the MCP server can't either.

Usage (from the repo root):
    .venv\\Scripts\\python.exe working-folder\\check_adapter.py --list-ports
    .venv\\Scripts\\python.exe working-folder\\check_adapter.py --port COM5
    .venv\\Scripts\\python.exe working-folder\\check_adapter.py --port COM5 --slow --debug

Read-only: it never clears codes.
"""

from __future__ import annotations

import argparse
import logging
import sys

import obd
from serial.tools import list_ports

SAMPLE_PIDS = [
    "RPM", "SPEED", "COOLANT_TEMP", "ENGINE_LOAD", "INTAKE_TEMP",
    "THROTTLE_POS", "SHORT_FUEL_TRIM_1", "LONG_FUEL_TRIM_1",
    "SHORT_FUEL_TRIM_2", "LONG_FUEL_TRIM_2", "TIMING_ADVANCE",
    "CONTROL_MODULE_VOLTAGE",
]


def show_ports() -> None:
    ports = list(list_ports.comports())
    if not ports:
        print("No serial/COM ports found. Is the OBDLink MX+ paired?")
        return
    print("Serial ports:")
    for p in ports:
        print(f"  {p.device:8} {p.description}  [{p.hwid}]")
    print("\nFor a Bluetooth adapter, use the *outgoing* port. In Windows:")
    print("  Settings > Bluetooth & devices > Devices > More Bluetooth settings > COM Ports")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="COM port, e.g. COM5")
    ap.add_argument("--list-ports", action="store_true", help="List COM ports and exit")
    ap.add_argument("--slow", action="store_true",
                    help="Turn off python-obd 'fast' mode (try this if J1850 queries come back empty)")
    ap.add_argument("--debug", action="store_true", help="Show python-obd's raw adapter traffic")
    args = ap.parse_args()

    if args.list_ports or not args.port:
        show_ports()
        return 0

    if args.debug:
        obd.logger.setLevel(logging.DEBUG)
        logging.basicConfig(level=logging.DEBUG)

    print(f"Connecting to {args.port} (fast={not args.slow}) ... ignition must be ON")
    conn = obd.OBD(portstr=args.port, fast=not args.slow, timeout=1.0)
    print(f"Status:   {conn.status()}")
    if not conn.is_connected():
        print("\nNot connected to the vehicle. Check: ignition ON, adapter LEDs lit,")
        print("correct (outgoing) COM port, nothing else (OBDLink app) holding the port.")
        return 1

    print(f"Protocol: {conn.protocol_name()} (id {conn.protocol_id()})")
    print(f"Supported commands: {len(conn.supported_commands)}")

    print("\n-- Stored DTCs (mode 03) --")
    r = conn.query(obd.commands.GET_DTC)
    if r.is_null():
        print("  (no response)")
    elif not r.value:
        print("  none")
    else:
        for code, desc in r.value:
            print(f"  {code}  {desc}")

    if obd.commands.has_name("GET_CURRENT_DTC"):
        print("\n-- Pending DTCs (mode 07) --")
        r = conn.query(obd.commands.GET_CURRENT_DTC)
        print("  (no response)" if r.is_null() else ("  none" if not r.value else
              "\n".join(f"  {c}  {d}" for c, d in r.value)))

    print("\n-- Live data --")
    for name in SAMPLE_PIDS:
        cmd = obd.commands[name]
        if not conn.supports(cmd):
            print(f"  {name:24} not supported")
            continue
        r = conn.query(cmd)
        print(f"  {name:24} {'(no response)' if r.is_null() else r.value}")

    print("\n-- VIN (mode 09; often unsupported on 2004-era trucks) --")
    r = conn.query(obd.commands.VIN, force=True)
    print(f"  {'(no response)' if r.is_null() else r.value}")

    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
