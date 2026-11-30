"""Tests for the python-obd response helpers in obd_connection."""

from __future__ import annotations

import json
from types import SimpleNamespace

from obd import decoders

from obd2_mcp.obd_connection import decode_vin, status_to_dict, to_jsonable

SAMPLE_VIN = "1HGCM82633A004352"  # well-known example VIN, not a real customer vehicle


def _msg(data: bytes) -> SimpleNamespace:
    return SimpleNamespace(data=bytearray(data))


class TestDecodeVin:
    def test_j1850_layout_keeps_first_character(self):
        # J1850 VPW: 49 02, then three zero pad bytes, then the 17 characters.
        # python-obd's own decoder drops the leading "1" for this layout.
        data = bytes([0x49, 0x02, 0x00, 0x00, 0x00]) + SAMPLE_VIN.encode()
        assert decode_vin([_msg(data)]) == SAMPLE_VIN

    def test_can_layout(self):
        # CAN: 49 02, a count byte (01), then the 17 characters.
        data = bytes([0x49, 0x02, 0x01]) + SAMPLE_VIN.encode()
        assert decode_vin([_msg(data)]) == SAMPLE_VIN

    def test_empty_response(self):
        assert decode_vin([]) == ""
        assert decode_vin([_msg(bytes([0x49, 0x02]))]) == ""


class TestStatus:
    # Raw PID 01 01 reply captured from a 2004 J1850 VPW truck
    RAW = bytes([0x41, 0x01, 0x85, 0x07, 0x65, 0x00])

    def test_status_to_dict(self):
        status = decoders.status([_msg(self.RAW)])
        d = status_to_dict(status)
        assert d["check_engine_light"] is True
        assert d["dtc_count"] == 5
        assert d["ignition_type"] == "spark"
        assert d["readiness_monitors"]  # at least one monitor reported
        assert set(d["readiness_monitors"].values()) <= {"complete", "incomplete"}
        json.dumps(d)  # must be serialisable

    def test_to_jsonable_handles_status_and_tuples(self):
        status = decoders.status([_msg(self.RAW)])
        assert to_jsonable(status)["dtc_count"] == 5
        assert to_jsonable(("a", (True, False))) == ["a", [True, False]]
        assert to_jsonable(bytearray(b"OK")) == "OK"
        assert to_jsonable(None) is None
