"""
Wrapper around python-obd that manages the ELM327 connection
and provides a clean async-friendly interface for the MCP tools.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class VehicleNoResponse(RuntimeError):
    """The adapter is connected but the vehicle didn't answer a request.

    Raised instead of returning an empty result so callers can't mistake
    "no reply" (key off, ECU rebooting after a stall) for "no codes".
    """


# ---------------------------------------------------------------------------
# Response decoding helpers
# ---------------------------------------------------------------------------

def decode_vin(messages: list[Any]) -> str:
    """Decode a mode 09 PID 02 (VIN) response from its raw message bytes.

    python-obd's built-in decoder assumes the CAN layout (one count byte before
    the 17 characters). Legacy protocols such as J1850 VPW pad with three zero
    bytes instead, and the decoder drops the first VIN character. Taking the
    last 17 alphanumeric bytes after the mode/PID header works for both.
    """
    for msg in messages:
        payload = bytes(msg.data)[2:]  # strip 0x49 0x02
        chars = "".join(chr(b) for b in payload if chr(b).isascii() and chr(b).isalnum())
        if chars:
            return chars[-17:]
    return ""


def status_to_dict(status: Any) -> dict[str, Any]:
    """Flatten a python-obd Status (PID 01 01) into plain JSON-friendly data."""
    monitors = {
        name: "complete" if test.complete else "incomplete"
        for name, test in vars(status).items()
        if hasattr(test, "available") and getattr(test, "available", False)
    }
    return {
        "check_engine_light": bool(status.MIL),
        "dtc_count": int(status.DTC_count),
        "ignition_type": status.ignition_type,
        "readiness_monitors": monitors,
    }


def to_jsonable(value: Any) -> Any:
    """Convert python-obd response values into JSON-serialisable data."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("ascii", errors="replace")
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if hasattr(value, "MIL") and hasattr(value, "DTC_count"):
        return status_to_dict(value)
    return str(value)


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class DTC:
    """A single Diagnostic Trouble Code."""
    code: str
    description: str
    status: str = "stored"  # stored | pending | permanent


@dataclass
class SensorReading:
    """A single live-data reading."""
    pid: str
    name: str
    value: Any
    unit: str


@dataclass
class FreezeFrame:
    """Snapshot of sensor data captured when a DTC was set."""
    dtc_code: str
    readings: list[SensorReading] = field(default_factory=list)


@dataclass
class VehicleInfo:
    """Basic vehicle identification."""
    vin: str = ""
    calibration_ids: list[str] = field(default_factory=list)
    ecu_name: str = ""
    obd_standard: str = ""


@dataclass
class Module:
    """An ECU / control module on the vehicle bus."""
    address: str
    name: str
    protocol: str = ""


# ---------------------------------------------------------------------------
# Connection protocol (interface)
# ---------------------------------------------------------------------------

class OBDConnectionProtocol(Protocol):
    """Interface that both real and mock connections implement."""

    def is_connected(self) -> bool: ...
    def get_dtcs(self, module: str | None = None) -> list[DTC]: ...
    def clear_dtcs(self, module: str | None = None) -> bool: ...
    def get_live_data(self, pids: list[str] | None = None) -> list[SensorReading]: ...
    def get_vehicle_info(self) -> VehicleInfo: ...
    def list_modules(self) -> list[Module]: ...
    def get_freeze_frame(self, dtc_code: str) -> FreezeFrame | None: ...
    def close(self) -> None: ...


# ---------------------------------------------------------------------------
# Real OBD connection (python-obd)
# ---------------------------------------------------------------------------

class RealOBDConnection:
    """Connects to a real ELM327-compatible adapter via python-obd."""

    # Bluetooth adapters (like vLinker FD) typically use lower baud rates.
    # USB adapters use 115200 or 500000. We try common rates in order.
    BAUD_RATES = [500000, 115200, 38400, 9600]

    def __init__(self, port: str | None = None, baudrate: int | None = None, fast: bool = True):
        try:
            import obd as obd_lib
        except ImportError:
            raise ImportError(
                "python-obd is required for real OBD connections. "
                "Install it with: pip install obd"
            )
        self._obd = obd_lib
        self._conn = None

        if baudrate:
            # Explicit baud rate — try just that one
            logger.info("Connecting to OBD adapter (port=%s, baudrate=%d) ...", port, baudrate)
            self._conn = obd_lib.OBD(portstr=port, baudrate=baudrate, fast=fast)
        else:
            # Auto-detect: try common baud rates
            for rate in self.BAUD_RATES:
                logger.info("Trying baud rate %d on %s ...", rate, port or "auto")
                try:
                    self._conn = obd_lib.OBD(portstr=port, baudrate=rate, fast=fast)
                    if self._conn.is_connected():
                        break
                    self._conn.close()
                    self._conn = None
                except Exception as e:
                    logger.debug("Baud rate %d failed: %s", rate, e)
                    self._conn = None

            if self._conn is None:
                # Last resort — let python-obd fully auto-detect
                logger.info("Auto-detecting adapter (no baud rate constraint) ...")
                self._conn = obd_lib.OBD(portstr=port, fast=fast)

        if self._conn.is_connected():
            logger.info("Connected: %s (protocol: %s)", self._conn.port_name(), self._conn.protocol_name())
        else:
            logger.warning("OBD adapter not found — running in disconnected state. "
                           "Check: is ignition ON? Is the adapter paired and the port correct?")

    def is_connected(self) -> bool:
        return self._conn.is_connected()

    def get_dtcs(self, module: str | None = None) -> list[DTC]:
        cmd = self._obd.commands.GET_DTC
        response = self._conn.query(cmd)
        if response.is_null():
            # A vehicle with no codes still replies (an empty list); a null
            # response means it didn't answer at all.
            raise VehicleNoResponse(
                "The vehicle did not respond to the trouble-code request. This does NOT "
                "mean there are no codes. Check that the ignition is ON and retry."
            )
        dtcs: list[DTC] = []
        for code, desc in response.value:
            dtcs.append(DTC(code=code, description=desc or "Unknown"))
        return dtcs

    def clear_dtcs(self, module: str | None = None) -> bool:
        cmd = self._obd.commands.CLEAR_DTC
        response = self._conn.query(cmd)
        return not response.is_null()

    def _read(self, cmd: Any) -> SensorReading | None:
        response = self._conn.query(cmd)
        if response.is_null():
            return None
        val = response.value
        if hasattr(val, "magnitude") and hasattr(val, "units"):
            return SensorReading(pid=cmd.name, name=cmd.desc,
                                 value=val.magnitude, unit=str(val.units))
        return SensorReading(pid=cmd.name, name=cmd.desc, value=to_jsonable(val), unit="")

    def get_live_data(self, pids: list[str] | None = None) -> list[SensorReading]:
        readings: list[SensorReading] = []
        if pids:
            for pid_name in pids:
                if hasattr(self._obd.commands, pid_name.upper()):
                    reading = self._read(getattr(self._obd.commands, pid_name.upper()))
                    if reading:
                        readings.append(reading)
        else:
            # Every supported mode 01 PID, minus the "supported PIDs" bitmaps
            for cmd in self._obd.commands[1]:
                if cmd and not cmd.name.startswith("PIDS_") and self._conn.supports(cmd):
                    reading = self._read(cmd)
                    if reading:
                        readings.append(reading)
        return readings

    def get_vehicle_info(self) -> VehicleInfo:
        info = VehicleInfo()
        # VIN — force the query: older vehicles answer mode 09 PID 02 even
        # though their mode 09 support bitmap doesn't advertise it.
        if hasattr(self._obd.commands, "VIN"):
            resp = self._conn.query(self._obd.commands.VIN, force=True)
            if resp.messages:
                info.vin = decode_vin(resp.messages)
        # OBD standard the vehicle conforms to (PID 01 1C)
        if hasattr(self._obd.commands, "OBD_COMPLIANCE"):
            resp = self._conn.query(self._obd.commands.OBD_COMPLIANCE)
            if not resp.is_null():
                info.obd_standard = str(resp.value)
        # ECU name
        if hasattr(self._obd.commands, "ECU_NAME"):
            resp = self._conn.query(self._obd.commands.ECU_NAME)
            if not resp.is_null():
                info.ecu_name = str(resp.value)
        return info

    def list_modules(self) -> list[Module]:
        # python-obd doesn't enumerate modules directly;
        # we report what protocols we see
        modules: list[Module] = []
        if self._conn.is_connected():
            proto = self._conn.protocol_name()
            modules.append(Module(
                address="0x7E0",
                name="Engine Control Module (ECM)",
                protocol=proto,
            ))
        return modules

    def get_freeze_frame(self, dtc_code: str) -> FreezeFrame | None:
        cmd = self._obd.commands.FREEZE_DTC
        response = self._conn.query(cmd)
        if response.is_null():
            return None
        frame = FreezeFrame(dtc_code=dtc_code)
        return frame

    def close(self) -> None:
        self._conn.close()
        logger.info("OBD connection closed")
