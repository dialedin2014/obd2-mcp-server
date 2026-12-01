# Feature idea: read codes from every module, not just the engine

Status: **idea / design draft** (2026-11-30). Nothing implemented yet.

## Problem

`read_dtc` on a real adapter only sends the generic OBD-II "stored codes"
request (mode 03). Only the emissions-related controllers answer that: the
engine computer (PCM) and, on some vehicles, the transmission controller.

On the 2004 Dodge Dakota test truck that returned 9 powertrain codes. The
body controller, ABS, airbag, instrument cluster and immobilizer were never
asked, so any B/C/U codes they hold are invisible. The mock adapter (a Ford)
pretends to read seven modules; the real adapter path doesn't.

Related gaps in `RealOBDConnection` today:

- `list_modules` returns one hard-coded "ECM at 0x7E0", even on J1850.
- The `module` argument of `read_dtc` / `clear_dtc` is ignored.
- Pending (mode 07) and permanent (mode 0A) codes aren't read.
- `get_freeze_frame` returns an empty placeholder.

## Goal

1. Discover which modules a vehicle actually has.
2. Read stored codes from each of them, decoded to P/B/C/U codes, and explain
   them with the existing per-brand code database.
3. Do it **read-only and safely**, with an architecture that works for more than
   one manufacturer and bus type.

## Background: what the Dakota's bus looks like

- The OBD port's J1850 pin carries Chrysler's **PCI bus**, which is plain
  **SAE J1850 VPW** (10.4 kbit/s). The body modules sit on that same bus, so the
  MX+ can physically reach them. They just ignore generic OBD-II requests and
  answer Chrysler's own requests instead.
- A Jeep owner's notes ([malykh.com, 2019][kj]) report reading the PCI bus with
  an ordinary ELM327:
  - Request: `24 <module address> <service> <data…>`. The ELM327 can't take a
    two-byte header via `ATSH`, so set a three-byte header that includes the
    service byte: `ATSH 24 xx yy`.
  - Replies start with `26 <module address>`. ELM filtering is loose, so check
    those bytes yourself. Also recommended: `ATIFR0` (no in-frame responses), `ATH1`
    (show headers), and `ATSP2` (force J1850 VPW).
  - Addresses seen on a 2007 Jeep Cherokee KJ: `0x40` body controller (BCM),
    `0x58` airbag (SRS/ORC), `0x60` instrument cluster, `0xC0` immobilizer (SKIM).
  - A harmless read of a module's part number is shown in a follow-up post
    ([malykh.com, 2022][pn]).
- The [ELM327 datasheet][elm] documents custom headers and J1850 settings, but not
  Chrysler's services. The OBDLink MX+ uses an STN chip, which is ELM327-compatible
  plus extra `ST` commands (including better monitor/filter options).

**Unknowns:** whether the Dakota uses the same addresses, the ABS and
transmission controller addresses, and the request for reading codes from a
module. All Chrysler-proprietary and not found published yet.

## Plan

### Phase 0: quick wins for every vehicle (upstream-friendly)

- `read_dtc` also reads **pending** (mode 07) and **permanent** (mode 0A)
  codes and tags each with `status`. Treat "no response" as unsupported, not as
  an error, for these extra modes.
- `get_freeze_frame` returns real data (mode 02 PIDs for frame 0).
- `list_modules` reports the real protocol and stops claiming a CAN address on
  non-CAN vehicles.
- Tests with the mock plus fake python-obd responses, the same way as
  `tests/test_obd_connection.py`.

### Phase 1: discover the Dakota's modules (read-only)

A script in `working-folder/` first, a server feature later.

1. **Passive listen (sends nothing):** with the key ON, put the adapter in monitor
   mode (`ATMA`, or `STMA` on STN) with headers on for about 10 seconds. PCI modules
   broadcast status frames constantly, so the source addresses seen are the
   modules present. Save the raw capture to a file.
2. **Gentle identification:** for each address found, send the part-number read
   from [the 2022 post][pn] and record who answers and with what.
3. Output: a table of address, answered?, part number, and a guessed name.

### Phase 2: learn how to read codes from a module

The most reliable path is to observe a real Chrysler-capable tool:

- **AlfaOBD** (Windows/Android) supports Dodge trucks and works with OBDLink
  adapters. Run the Windows version through a virtual serial-port pair
  (**com0com**) with a logger in the middle, forwarding to the MX+'s COM port.
  Then read codes from each module in AlfaOBD and capture the exact request and
  reply bytes.
- Alternatives: OBDLink's own enhanced-diagnostics option for Chrysler (if
  available for this vehicle), or published J2190 / Chrysler PCI references if
  any turn up.
- Write down each module's read-codes request, reply layout and code encoding.
  The 2-byte DTC encoding is probably the standard SAE one (top two bits give
  P/C/B/U), but confirm against codes AlfaOBD shows.

### Phase 3: build it into the server

- **Manufacturer/bus profiles**, for example `src/obd2_mcp/profiles/`:
  - `chrysler_pci.py`: address map, request builders, reply parsers.
  - `uds_can.py`: 2008+ CAN vehicles. Read codes per module with UDS service
    `0x19` (ReadDTCInformation) at the module's request/response IDs. Same
    interface, so most of the work generalizes beyond Dodge.
  - The Ford layout the mock already models (HS-CAN / MS-CAN addresses) becomes
    a real profile instead of mock-only data.
- **Low-level send path:** a small helper on `RealOBDConnection` that sets the
  header (`ATSH`), sends raw bytes and returns raw reply frames, built on
  python-obd's interface or `OBDCommand(header=...)`. The profiles use only this.
- **Profile selection:** CLI flag (`--profile chrysler-pci`) first. Later,
  auto-select from the detected protocol plus the VIN manufacturer code (`1D7` = Dodge truck).
- **Tool changes:**
  - `list_modules`: real discovery results (cached for the session).
  - `read_dtc(module=...)`: per-module codes; with no module, scan all
    discovered modules and group results by module.
  - `explain_dtc`: pass the vehicle's make so explanations come from the right
    brand database (today a P0171 can come back with BMW wording).
- **Tests:** record real request/reply frames from the Dakota (VIN removed) as
  fixtures, and add a mock "Chrysler PCI" vehicle so it can be demoed without a car.

## Safety rules (apply to every phase)

- **Read-only services only.** No writes, routines, actuator tests, ECU resets,
  security access, or programming requests. Keep an allowlist of permitted
  service bytes and refuse anything else in the low-level send helper.
- Never send anything to the immobilizer (`0xC0`) beyond identification, and
  nothing to the airbag module beyond identification and code reads.
- Clearing codes in non-engine modules requires an explicit per-module
  confirmation, separate from the existing `clear_dtc` confirm.
- Rate-limit requests and stop scanning on repeated errors. A wrong read request
  is normally just ignored, but the bus shouldn't be flooded.
- Don't run a scan while driving.

## Practical notes

- The adapter allows one Bluetooth client at a time, and the MCP server holds the
  COM port while it runs. Disconnect it (`/mcp` in Claude Code) before running
  scripts directly, and keep the phone's Bluetooth off.
- Keep the VIN and raw captures that contain it out of anything pushed upstream.

## Upstream path

- Phase 0 is a self-contained pull request.
- Phases 1–3 are better proposed as a GitHub issue first, linking this design,
  since it adds a new `profiles/` architecture.

## Related idea: high-rate recording

Separate feature discussed the same day: `record_live_data` and
`start_recording` / `stop_recording` with a stop trigger (for example
`RPM < 300`) to capture the seconds before a stall at the fastest rate the bus
allows. On J1850 VPW that's roughly 10–15 requests per second in total; on CAN it's much
faster. Worth its own design note.

## Sources

- [malykh.com: Reading the PCI (J1850 VPW) bus with an ELM327, PCI modules of a Jeep Cherokee KJ][kj]
- [malykh.com: PCI (J1850 VPW): reading the module part number][pn]
- [ELM327 datasheet (Elm Electronics)][elm]

[kj]: https://malykh.blogspot.com/2019/02/pci-j1850-vpw-elm327-jeep-cherokee-kj.html
[pn]: https://malykh.blogspot.com/2022/11/pci-j1850-vpw.html
[elm]: https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf
