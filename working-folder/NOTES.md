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

## 5. Idle / stall testing (2026-11-30)

Symptom: stalls at idle when cold unless held at about 1100 RPM. Server added to
Claude Code as `obd2-dakota` (`--port COM5`); readings came through the MCP tools.

- **Warming up at about 1150 RPM:** intake pressure 22–25 kPa (strong vacuum, a big
  leak is unlikely), long-term trims +3.9% / +1.6%, timing about 25–27°.
- **Still open loop at 83°C.** Front O2 sensors were a flat 0.15–0.2 V and never
  switched. That matches P0032/P0052: the upstream sensors aren't working, so the
  PCM runs on its built-in fuel settings.
- **Warm, in Park, pedal released:** about 500–530 RPM (normal is roughly 650–750),
  throttle closed (12.2%), 35 kPa, timing held at 20°. The PCM is propping up
  the idle with spark advance, which means it's short of idle air.
- **Shifted into Drive (foot on brake):** no stall. RPM went 554 → 622, 44 kPa.
  The torque converter clutch is not stuck locked, and the IAC can still open.
- **Shifted back to Park: stalled.** Load drops, the IAC closes, and airflow
  undershoots. This is a classic dirty throttle body / IAC symptom.
- After the stall: the same 9 codes, no idle-control code (P0505).
  The engine reached 91°C.

**Working diagnosis:** a carbon-restricted throttle body / IAC passage, probably
made worse by the dead upstream O2 sensors. The transmission codes are a separate issue.

**Plan, cheapest first:**
1. Clean the throttle body and IAC passage (engine off), then idle about 10 minutes
   without touching the pedal so the PCM relearns the idle. Retest a cold start.
2. If it still stalls cold, replace the IAC valve.
3. O2 heaters: check the shared wiring, connectors and fuses first (both banks
   failed together), then replace both upstream sensors.
4. Transmission: check the fluid level and condition (hot, running, in Park).
   Ratio codes in 2/3/4 plus P0876 need a transmission shop or a Chrysler-capable
   tool (likely a 45RFE behind the 4.7L).
5. Gas cap for P0456/P0440.

Limits of generic OBD-II on this truck: no IAC position, no transmission
controller data, no idle relearn command. Those need a Chrysler-enhanced tool.

Safety until it's fixed: it can stall when shifting or coasting to a stop, which
loses power steering and brake assist.

## 6. Possible code follow-ups (not done)
- Lower python-obd `fast` mode / add a `--no-fast` flag if VPW reads are flaky.
- Make `list_modules` report the real protocol instead of a fake CAN address.
- Add reconnect-on-demand so the server survives starting before the truck is on.
- Pass the vehicle make into `explain_dtc` (e.g. a `--make dodge` flag).
- Stop tracking `src/obd2_mcp_server.egg-info/`.
