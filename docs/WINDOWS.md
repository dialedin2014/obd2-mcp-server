# Running on Windows

`setup.sh` is macOS/Linux only. This guide covers installing on Windows, pairing a
Bluetooth Classic adapter, finding its COM port, and connecting Claude.

Tested on Windows 11 ARM64 (Surface Pro X), Python 3.15, OBDLink MX+ over
Bluetooth, and a 2004 Dodge Dakota (SAE J1850 VPW). x64 Windows works the same way.

## 1. Install

You need Python 3.10+ (from [python.org](https://www.python.org/downloads/windows/)
or the Microsoft Store). On an ARM64 PC, use the ARM64 build.

In PowerShell, from the repo folder:

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install --prefer-binary -e .
.venv\Scripts\obd2-mcp.exe --mock
```

- **Use `--prefer-binary`.** Without it, pip may pick a newer release of a
  dependency (for example `cryptography`) that only ships as source code for your
  Python/CPU, then fail trying to compile it with Rust. `--prefer-binary` uses the
  newest version that has a prebuilt wheel. This happens most often on ARM64 and
  on brand-new Python versions.
- Windows venvs put executables in `.venv\Scripts\`, not `.venv/bin/`.
- To use `obd2-mcp` without the full path, activate the venv with
  `.venv\Scripts\Activate.ps1`. If PowerShell blocks the script, run
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
- `--mock` runs the MCP server over stdio, so it sits waiting for a client. That's
  expected. Press Ctrl+C to stop it.

## 2. Pair a Bluetooth adapter (Bluetooth Classic / SPP)

Adapters such as the OBDLink MX+, OBDLink LX and most "ELM327 Bluetooth" dongles
use Bluetooth Classic serial (SPP). Windows turns them into a virtual COM port.

1. Plug the adapter into the OBD-II port and turn the ignition to **ON** (engine can
   be off).
2. Put the adapter in pairing mode. On the OBDLink MX+, press its button.
3. **Settings > Bluetooth & devices > Add device > Bluetooth**, then pick the adapter.
   Some dongles ask for a PIN, usually `1234` or `0000`.

**"Paired" then "Not connected" is normal.** The adapter connects briefly to pair,
then Windows shows it as not connected until a program opens its COM port.

## 3. Find the COM port

Windows creates **two** COM ports for each Bluetooth serial device:

- **Outgoing:** the PC connects to the adapter. **Use this one.**
- **Incoming:** the adapter connects to the PC. Not used.

To find them, open **Settings > Bluetooth & devices > Devices > More Bluetooth
settings > COM Ports** tab and look for the *Outgoing* entry for your adapter.
Or list them from the command line (pyserial is installed with the package):

```powershell
.venv\Scripts\python.exe -m serial.tools.list_ports -v
```

Both show up as "Standard Serial over Bluetooth link". The outgoing port's hardware
ID ends with the adapter's Bluetooth address, while the incoming one shows zeros:

```
COM5
    desc: Standard Serial over Bluetooth link (COM5)
    hwid: BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&001D\5&270C176A&0&00043EA1B2C3_C00000000
COM6
    desc: Standard Serial over Bluetooth link (COM6)
    hwid: BTHENUM\{00001101-0000-1000-8000-00805F9B34FB}_LOCALMFG&0000\5&270C176A&0&000000000000_00000006
```

Here COM5 is the outgoing port (`00043EA1B2C3` is the adapter's address) and COM6 is
the incoming port (all zeros). Built-in serial devices may also appear in the list.

Then test it:

```powershell
.venv\Scripts\obd2-mcp.exe --port COM5 --log-level DEBUG
```

Look for `Connected: COM5 (protocol: ...)` in the log, then press Ctrl+C.

## 4. Connect Claude

The server opens the COM port **once, at startup**. Start Claude after the ignition
is ON and the adapter is paired. If you turn the car off and on again, restart the
server (in Claude Code, `/mcp` lets you reconnect it).

### Claude Code

```powershell
claude mcp add obd2 -- C:\path\to\obd2-mcp-server\.venv\Scripts\obd2-mcp.exe --port COM5
```

Use `--mock` instead of `--port COM5` for the demo vehicle. Check it with `/mcp`.

### Claude Desktop

Open **Settings > Developer > Edit Config** (normally
`%APPDATA%\Claude\claude_desktop_config.json`) and add the following. Backslashes
must be doubled in JSON.

```json
{
  "mcpServers": {
    "obd2": {
      "command": "C:\\path\\to\\obd2-mcp-server\\.venv\\Scripts\\obd2-mcp.exe",
      "args": ["--port", "COM5"]
    }
  }
}
```

Fully quit Claude Desktop (from the system tray, not just closing the window) and
reopen it.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `could not open port 'COM5': OSError(22, 'The semaphore timeout period has expired.', None, 121)` | Windows couldn't reach the adapter over Bluetooth. Most often **another device is connected to it**, such as a phone running the OBDLink or Torque app (these adapters accept one Bluetooth client at a time). Turn off the phone's Bluetooth. Otherwise the adapter is asleep or out of range: turn the ignition ON, check its LEDs, and keep the PC in the cab. |
| `could not open port 'COM5': PermissionError(13, 'Access is denied.')` | Another program on this PC has the port open, such as OBDLink's PC software or another copy of the server. Close it. |
| Connects, but the protocol is never detected / "Car not connected" | Ignition isn't ON, or you picked the **incoming** COM port. Use the outgoing one. |
| `pip install` fails building `cryptography` (Rust / maturin / cargo errors) | Reinstall with `--prefer-binary` (see section 1). |
| `AttributeError: 'Server' object has no attribute 'list_tools'` | `mcp` 2.x is installed. Install 1.x: `.venv\Scripts\python.exe -m pip install "mcp<2"`. |
| The adapter worked, then stopped after the car was switched off | The server only connects at startup. Restart it (or reconnect it in Claude). |

BLE-only adapters (`--ble`) haven't been tested on Windows yet.
