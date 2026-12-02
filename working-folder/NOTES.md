# working-folder — Windows / Dakota scratch area

Temporary notes, config and helper scripts for running obd2-mcp-server on a
**Surface Pro X (Windows 11 on ARM64)** with an **OBDLink MX+** against a
**2004 Dodge Dakota**. Nothing in the server imports from this folder.

To remove it later: `git rm -r working-folder && git commit -m "Remove working-folder"`

| File | Purpose |
|------|---------|
| `NOTES.md` | This file: findings and the step-by-step plan |
| `check_adapter.py` | Talks to the adapter directly with python-obd (no MCP). Run this first on the truck |
| `smoke_test.py` | Starts the MCP server like Claude would and calls every tool (mock or `--port COMx`) |
| `mcp-config.json` | MCP server entries (mock + real truck) for Claude Code / Claude Desktop |
| `FEATURE-module-scanning.md` | Design draft: reading codes from every module (body, ABS, airbag…) |
| `PR-STATUS.md` | Which fork branches are ready for upstream PRs, with links, titles and descriptions |

---

## 1. Findings from the first Windows run (2026-11-29)

- **Python 3.15.2 ARM64** is the only Python on this machine. It works.
- `pip install -e ".[dev]"` failed: pip picked a `cryptography` release that only
  ships as source, and compiling it needs Rust. Fix: **`--prefer-binary`**, which
  uses the prebuilt `cryptography-46.0.3-cp311-abi3-win_arm64` wheel.
- `mcp` 2.x removed the `@server.list_tools()` / `@server.call_tool()` decorator
  API that `server.py` uses, so the server crashed on import. **`pyproject.toml`
  now pins `mcp>=1.0.0,<2`** (the only change outside this folder). Installed: mcp 1.30.0.
- After both fixes: pytest has 28 passed, 1 skipped. The mock server answers all
  11 tools over stdio.
- `pip install -e .` rewrites the committed `src/obd2_mcp_server.egg-info/`.
  Those changes were reverted, not committed. The folder should probably be in `.gitignore`.

Install command that works on this machine (from the repo root):

```powershell
.venv\Scripts\python.exe -m pip install --prefer-binary -e ".[dev]"
```

## 2. What to expect from a 2004 Dakota

- **Protocol: SAE J1850 VPW** (Chrysler's pre-CAN OBD-II bus, 10.4 kbps). The MX+
  supports it. The server goes through python-obd, which auto-detects the protocol,
  so no code change is needed to connect.
- **Generic OBD-II only.** Chrysler's body/airbag/ABS modules on this truck sit on a
  proprietary bus (PCI) that generic OBD-II requests don't reach. Expect
  **P-codes from the engine/transmission controller (PCM)** only. B/C/U codes from
  other modules won't appear, unlike the Ford mock demo.
- What should work: `read_dtc` (stored codes), `get_live_data` (RPM, temps, fuel
  trims, O2, etc.), `clear_dtc`, and `explain_dtc` / `search_dtc_database`. The
  database has 423 Dodge, 222 Chrysler and 202 Jeep codes, plus generic codes.
- What will be weak or misleading with the current code (`obd_connection.py`):
  - `get_vehicle_info`: the VIN request (mode 09) is often unsupported on 2004
    trucks, so it will likely come back blank.
  - `list_modules` always reports one "ECM at 0x7E0". That's a CAN address, which
    is cosmetic and wrong on J1850.
  - `get_freeze_frame` returns an empty frame. It's a stub for real adapters.
  - The `module` argument of `read_dtc` / `clear_dtc` is ignored on real adapters.
  - `explain_dtc` isn't tied to the vehicle's make. A code can come back with,
    say, BMW wording. When reading the explanations, prefer `search_dtc_database`
    or the Dodge brand list.
  - The server connects **once at startup**. If the truck is off or the adapter
    isn't reachable then, it stays disconnected until restarted.

## 3. Step-by-step plan

### A. Pair the OBDLink MX+ (Bluetooth Classic / SPP)
1. Plug the MX+ into the OBD port (under the dash, left of the steering column).
   Turn the key to **ON** (engine off is fine for codes; run it for live data).
2. Press the **Connect** button on the MX+ to make it discoverable.
3. Windows: **Settings > Bluetooth & devices > Add device > Bluetooth** and pick
   "OBDLink MX+". Confirm the pairing prompt (it uses secure simple pairing; if a PIN
   is asked, try the one in the MX+ manual).
4. Find the COM port: **More Bluetooth settings > COM Ports** tab. Use the
   **Outgoing** port for OBDLink MX+. Or run:
   ```powershell
   .venv\Scripts\python.exe working-folder\check_adapter.py --list-ports
   ```
   Today only the Surface's internal UARTs (COM1–COM4) show up.
5. Close the OBDLink phone/PC app if it's connected. Only one program can hold the port.

### B. Prove the adapter talks to the truck (no MCP yet)
```powershell
.venv\Scripts\python.exe working-folder\check_adapter.py --port COM5
```
Expect `Protocol: SAE J1850 VPW`, a list of codes (or "none") and live readings.
If it connects but data is empty, retry with `--slow`. Use `--debug` to see the
raw adapter traffic.

### C. Prove the MCP server works against the truck
```powershell
.venv\Scripts\python.exe working-folder\smoke_test.py --port COM5
```
`clear_dtc` is always sent with `confirm=false`, so this never erases codes.

### D. Hook it into Claude
Edit `COM5` in `mcp-config.json` to the real port first.

**Claude Code** (this terminal), user scope:
```powershell
claude mcp add obd2-mock -- C:\src\git\gh\obd2-mcp-server\.venv\Scripts\obd2-mcp.exe --mock
claude mcp add obd2-dakota -- C:\src\git\gh\obd2-mcp-server\.venv\Scripts\obd2-mcp.exe --port COM5
```
Then restart Claude Code and check `/mcp`. Remove later with `claude mcp remove obd2-dakota`.

**Claude Desktop**: merge the `mcpServers` block from `mcp-config.json` into
`%APPDATA%\Claude\claude_desktop_config.json`, then fully quit and reopen the app.

Practical tip: the Surface sits in the cab, so start Claude *after* the key is ON
and the MX+ is paired, since the server only connects at startup.

### E. Suggested first conversation
- "Read the trouble codes and explain them for a 2004 Dodge Dakota."
- "Show live data at idle. Are the fuel trims and coolant temp normal?"
- Don't clear codes until you've written them down and understood them.

## 4. First connection to the truck (2026-11-30)

- MX+ paired as **COM5** (outgoing). COM6 is the incoming port; ignore it.
  Windows shows the MX+ as "Not connected" except while a program has COM5 open.
  That's normal.
- First attempt failed with `OSError 121 semaphore timeout` because **the phone
  (OBDLink app) was holding the MX+**. It allows only one Bluetooth client at a
  time. Turn off phone Bluetooth before using the Surface.
- Confirmed: **SAE J1850 VPW**, 52 supported commands, key ON / engine off.
  `check_adapter.py` and `smoke_test.py --port COM5` both work.
- Stored codes (the MCP `read_dtc` got all 9; the direct check's single read only got the first 5):
  - EVAP: P0456 (very small leak), P0440
  - O2 heaters: P0032 (bank 1 sensor 1), P0052 (bank 2 sensor 1), both "circuit high"
  - Transmission: P0700 (MIL request), P0876 (TFP sensor D range/performance),
    P0732 / P0733 / P0734 (incorrect ratio in gears 2, 3 and 4)
- Engine-off live data isn't meaningful (fuel trims showed -32.8%, timing -64°).
  Re-read with the engine running and warm.
- Code issues seen on the real truck:
  - `get_vehicle_info` VIN comes back empty. python-obd thinks mode 09 is
    unsupported, but a forced query (`force=True`) returns it, minus its first
    character.
  - `get_live_data` without a PID list includes raw bitmaps and a Python object
    repr for `STATUS`.

### Fixed on the branch since then
- VIN decodes in full on J1850 (forced mode 09 query, raw-byte decode), and
  `obd_standard` is filled in. `get_live_data` drops the PIDS_* bitmaps and
  reports STATUS as check engine light / DTC count / readiness monitors.
- **No reply no longer looks like "clean".** After the truck stalled, `read_dtc`
  said "No DTCs, all modules clean" because python-obd's null response was
  treated as an empty code list. `get_dtcs` now raises `VehicleNoResponse`, so
  the tool returns an error saying the vehicle didn't answer. Empty live data
  now carries a note explaining the same thing.
- The MCP server running inside Claude Code only picks up code changes after
  a restart (`/mcp`, then reconnect `obd2-dakota`, or restart Claude Code).

## 5. Idle / stall testing (2026-11-30, diagnosis revised 2026-12-01)

This replaces an earlier version that was too confident. It separates what was
measured or reported from what is only inferred.

### Owner's history
As reported by the owner:
- Onset was sudden: parked at a convenience store for 10 minutes, and the problem
  began when restarting. No fuel was bought.
- A few drives before that: a very, very subtle sag in idle coming to a stoplight.
- While warming up, RPM had to be held at about 1100 to keep it from stalling.
- Revs cleanly.
- Right when the temperature hit the test target (announced at 83°C), it sounded like
  the fan clutch disengaged and the engine began running much more smoothly.
- After the Drive test, it stalled going back into Park.
- Transmission: had issues like those described in the session, which went away by
  themselves a couple of months ago, or at least got a lot better. (Described then:
  starting in 2nd, revving high or flaring between shifts, or shifting normally after
  a restart and then not. The owner didn't say which applied.)

Not yet known: whether it idles unaided from a cold start, the elevation (79 kPa
suggests about 2,000 m), and any recent repairs, battery work, rain or rodents.

### Measured (generic OBD-II, a few samples only)

| Condition | RPM | MAP | Timing | Other |
|---|---|---|---|---|
| Held, 59°C | 1151 | 25 kPa | 25.5° | throttle 14.9%, LTFT +3.9 / +1.6% |
| Held, 83°C | 1327 | 22 kPa | 27° | throttle 14.9% |
| Park, pedal released | 503–531 | 35 kPa | 20° | throttle 12.2% |
| Drive, foot on brake | 554–622 | 43–44 kPa | 6–16.5° | load 27–28% |

- Stalled on the shift back to Park (reported; not captured in the data).
- Key-on MAP was 79 kPa. Engine-off O2 readings were 1.27 V on all four sensors.
- Front O2: B1S1 0.155–0.195 V in three samples, B2S1 0.215 V in one sample. Too
  few samples to say they never switched.
- Open loop in both fuel-status samples (59°C and 83°C). The reported reason was
  "engine load OR fuel cut due to deceleration", not an O2 fault.
- Same 9 codes after the stall; no P0505. Coolant 91°C.
- Distance with the check engine light on: 14,302 km. Doesn't date any one code.

### Interpretation (not proven)
- **Leading suspect: IAC motor, plunger or passage sticking.** The earlier sag plus
  sudden onset after a restart fits a sticky plunger. Buildup may contribute, but
  buildup alone usually worsens gradually.
- **The IAC is not cleared.** No IAC position was read; the sensor read was throttle
  position. Higher RPM in Drive and no P0505 don't prove the motor works.
- **Purge valve stuck open** is possible (P0440/P0456 don't prove it).
- **Fuel pressure is lower on the list** because it revs cleanly, but not cleared.
  As far as known there is no pressure sensor, so it needs a gauge. Open-loop
  trims don't clear fueling.
- **Vacuum leak:** strong manifold vacuum makes a big leak less likely, not impossible.
- **O2 heaters:** shared wiring, power or PCM fault possible. They may not explain
  the open loop; flat readings could also be a real lean condition.
- **Converter clutch stuck on:** less likely (idled in Drive), not ruled out.
- **Transmission codes** are stored and may date from the earlier rough spell.
  Improving by itself doesn't mean fixed.
- **Recent battery disconnect:** less likely, since codes and distance survived.

### Plan
1. Battery voltage, grounds, fuses, connectors, rodent damage; IAC plug.
2. Key off: remove the IAC, inspect and photograph the plunger and passage, clean.
   Don't move the plunger by hand or turn the key on while it's out. Check the
   O-ring. Verify screw torque (about 60 in-lb from memory) in the manual.
   The air box/duct only has to come off if needed for access or bore cleaning.
3. At idle, pinch the purge hose and see if the idle improves.
4. Still bad: replace the IAC and follow the service manual's relearn procedure.
5. Still bad: fuel pressure gauge test; check MAP, throttle and coolant sensors.
6. Separately: O2 heater circuits, transmission fluid, gas cap.

Heavy carbon supports cleaning; a clean plunger points to the motor or wiring.

Generic OBD-II here gives no IAC position or detailed transmission data.

**Safety:** don't drive it until the stalling is fixed. A stall loses power steering
and reduces brake assist. Run it outdoors only.

## 6. Possible code follow-ups (not done)
- Lower python-obd `fast` mode / add a `--no-fast` flag if VPW reads are flaky.
- Make `list_modules` report the real protocol instead of a fake CAN address.
- Add reconnect-on-demand so the server survives starting before the truck is on.
- Pass the vehicle make into `explain_dtc` (e.g. a `--make dodge` flag).
- Stop tracking `src/obd2_mcp_server.egg-info/`.
