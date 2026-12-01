# Pull requests ready to open

Status as of 2026-11-30. Both branches are pushed to the fork
(`dialedin2014/obd2-mcp-server`) and are based on upstream `master` at `03d351e`.
**Neither pull request has been opened yet.**

Upstream: https://github.com/petrpatek/obd2-mcp-server (no pull requests yet,
CONTRIBUTING.md asks for `pytest` + `ruff check src/ tests/`).

## How to open them from any PC

No clone needed. In a browser signed in to GitHub as `dialedin2014`:

1. Open the "Open PR" link for the branch below. It compares the fork branch
   against `petrpatek/obd2-mcp-server` `master`.
2. Paste the title and description from this file.
3. Click **Create pull request**.

The two pull requests are independent and can be opened in either order. If upstream
`master` has moved on by then, GitHub shows whether the branch still merges cleanly.

With the GitHub CLI instead (from a clone of the fork):

```bash
gh pr create -R petrpatek/obd2-mcp-server --base master \
  --head dialedin2014:fix/legacy-obd-and-no-response \
  --title "<title>" --body-file <file with the description>
```

---

## 1. `fix/legacy-obd-and-no-response`: ready

**Open PR:** https://github.com/petrpatek/obd2-mcp-server/compare/master...dialedin2014:obd2-mcp-server:fix/legacy-obd-and-no-response

Commits:
- `e808cf1` Pin mcp<2
- `ad6e071` Fix VIN decoding on legacy protocols and clean up live data
- `6bfdf31` Don't report "no codes" when the vehicle doesn't answer

Checks: `pytest` 37 passed / 1 skipped. `ruff check src/ tests/` shows 22
warnings, all already on upstream `master` (none added).

**Title:**

```
Fix mcp 2.x install break, J1850 VIN decoding, and "no response" reported as no codes
```

**Description:**

```markdown
Three small fixes found while running the server against a real vehicle
(2004 Dodge Dakota, SAE J1850 VPW, OBDLink MX+ over Bluetooth, Windows 11 ARM64).

### 1. Pin `mcp<2`
`mcp` 2.x removed the `@server.list_tools()` / `@server.call_tool()` decorator API,
so a fresh `pip install -e .` pulled 2.x and the server crashed on import.

### 2. VIN decoding on legacy protocols + live-data cleanup
- python-obd's VIN decoder assumes the CAN layout and drops the first character
  on J1850 (which pads with `00 00 00`). Many pre-2005 vehicles also don't advertise
  mode 09 PID 02 even though they answer it. The VIN query is now forced and decoded
  from the raw bytes; works for both CAN and legacy layouts.
- `get_vehicle_info` now fills `obd_standard` (PID 01 1C).
- `get_live_data` no longer returns the `PIDS_*` support bitmaps or a Python object
  repr for `STATUS`; STATUS becomes check-engine light / DTC count / readiness monitors.

### 3. Don't report "no codes" when the vehicle doesn't answer
When the ECU doesn't reply (key off, ECU restarting after a stall), python-obd
returns a null response, which `get_dtcs` turned into an empty list, so `read_dtc`
said "All scanned modules report clean." It now raises `VehicleNoResponse` and the
tool returns an error saying the vehicle didn't answer. A vehicle with no codes
(empty reply) still reports clean.

### Testing
- New `tests/test_obd_connection.py`: VIN decoding (J1850 + CAN layouts), STATUS
  conversion from a real captured response, and the no-response vs. no-codes cases.
- `pytest`: 37 passed, 1 skipped. `ruff check`: no new warnings (22 already on master).
- Verified end-to-end on the Dakota through the MCP tools.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## 2. `docs/windows-setup`: ready

**Open PR:** https://github.com/petrpatek/obd2-mcp-server/compare/master...dialedin2014:obd2-mcp-server:docs/windows-setup

Commit:
- `e7d0a34` Add Windows setup guide (new `docs/WINDOWS.md`, three small README additions)

Docs only. No code changes.

**Title:**

```
Add Windows setup guide (install, Bluetooth COM port, Claude config, troubleshooting)
```

**Description:**

```markdown
`setup.sh` and the README cover macOS and Linux only. This adds `docs/WINDOWS.md`
and links it from the README.

The guide covers:
- **Install** in PowerShell, including `--prefer-binary`: on ARM64 / new Python
  versions pip otherwise picks a `cryptography` release that only ships as source
  and fails compiling it with Rust.
- **Pairing a Bluetooth Classic adapter** and why Windows showing it as
  "Not connected" after pairing is normal.
- **Picking the right COM port:** Windows creates an outgoing and an incoming port
  per Bluetooth serial device; how to tell them apart in Settings or with
  `python -m serial.tools.list_ports -v`.
- **Claude Code** (`claude mcp add`) and **Claude Desktop** configuration with
  Windows paths, and a note that the server connects only at startup.
- **Troubleshooting** for errors hit in practice, e.g. `OSError 121 semaphore
  timeout` when a phone app is holding the adapter, plus access denied, wrong
  COM port, and the `mcp` 2.x import error.

README changes: a "On Windows?" pointer in Quick start, the Windows Claude Desktop
config path, and the Windows setup in "Tested with".

Tested with an OBDLink MX+ on Windows 11 ARM64 against a 2004 Dodge Dakota
(J1850 VPW).

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## Not for upstream

- **`windows-support`**: personal working branch. It contains the same fixes plus
  `working-folder/` (truck notes, adapter scripts, MCP config, this file, and the
  feature design). Don't open a pull request from it.

## Possible later pull requests

- **Phase 0 of `FEATURE-module-scanning.md`**: pending/permanent codes and real
  freeze frames. Not started.
- **Multi-module scanning (Phases 1–3)**: open a GitHub issue first, linking the
  design, since it adds a new `profiles/` architecture.
- **High-rate live-data recording**: idea only.

## After opening

- Upstream has never had a pull request, so a reply may take a while. A short issue
  linking the pull requests can help get the maintainer's attention.
- If the maintainer asks for changes, push more commits to the same fork branch
  and the pull request updates automatically.
