# Marga-Darshi Complete Startup & Operations Guide

Step-by-step commands to bring up both the **Raspberry Pi motor bridge** and the **Windows PowerShell laptop server**, verify the **Adaption AI** `.env` configuration, and test the full system.

---

## Architecture Overview

- **Laptop (Windows PowerShell):** Runs `app.py` (Flask server, Adaption AI via `.env`, TTS/STT audio, navigation FSM, and web UI on port `5000`).
- **Raspberry Pi (`10.232.62.230`):** Runs `pi_motor_bridge.py` (lightweight HTTP-to-Serial bridge on port `5001`). Your `ADAPTION_API_KEY` stays on the laptop and never needs to be copied to the Pi.
- **Arduino:** Connected to the Raspberry Pi via USB serial (`/dev/ttyACM0` or `/dev/ttyUSB0`, `115200` baud).

---

## Step 0: Pre-Flight Checks (Laptop PowerShell)

### 1. Verify `.env` and `ADAPTION_API_KEY`

Check that `d:\Margadarshi\marga-darshi\.env` exists and is loaded by `config.py`:

```powershell
d:\Margadarshi\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, r'd:\Margadarshi\marga-darshi'); import config; k = config.ADAPTION_API_KEY; print('Key set:', bool(k) and k not in {'YOUR_REAL_KEY', 'your_adaption_api_key_here'}, '| len:', len(k), '| MOCK_LLM:', config.MOCK_LLM)"
```

Expected output:
```text
Key set: True | len: 48 | MOCK_LLM: False
```

If `.env` is missing or needs updating, run (replacing `YOUR_REAL_KEY` with your key from `https://adaptionlabs.ai/app` → **Settings → API keys**):

```powershell
@"
ADAPTION_API_KEY=YOUR_REAL_KEY
MOCK_LLM=false
"@ | Set-Content -Encoding UTF8 d:\Margadarshi\marga-darshi\.env
```

---

## Step 1: Start the Raspberry Pi Motor Bridge (SSH / Pi Terminal)

1. **Connect to the Raspberry Pi over SSH** from a PowerShell window (update the username/IP if your network changed):
   ```powershell
   ssh pi@10.232.62.230
   ```

2. **(Optional) Check that the Arduino USB serial device is detected:**
   ```bash
   ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
   ```
   *(You should see `/dev/ttyACM0` or `/dev/ttyUSB0`. Make sure `pyserial` is installed on the Pi: `pip3 install pyserial` if needed.)*

3. **Navigate to the project directory and start the bridge:**
   ```bash
   cd ~/marga-darshi
   python3 pi_motor_bridge.py
   ```
   Expected output:
   ```text
   Pi Motor Bridge listening on 0.0.0.0:5001 -> /dev/ttyACM0
   ```

4. **Optional Pi Bridge Flags:**
   ```bash
   # Specify a serial port explicitly
   python3 pi_motor_bridge.py --port /dev/ttyACM0 --baud 115200

   # Run without an Arduino connected (mock serial mode for testing)
   python3 pi_motor_bridge.py --mock

   # Change HTTP listen port (default: 5001)
   python3 pi_motor_bridge.py --http-port 5001
   ```

> Leave this SSH terminal open while running the robot.

---

## Step 2: Verify Pi Bridge Connectivity (Laptop PowerShell)

Open a **second** PowerShell window on your Windows laptop and confirm the laptop can reach the Pi bridge:

```powershell
Invoke-RestMethod http://10.232.62.230:5001/health
```

If it returns JSON status without a connection error, the Pi bridge is reachable.

---

## Step 3: Activate the Python Virtual Environment (Laptop PowerShell)

In your **laptop** PowerShell window:

```powershell
cd d:\Margadarshi
.\.venv\Scripts\Activate.ps1
cd d:\Margadarshi\marga-darshi
```

- Your prompt should now show `(.venv)`.
- **If PowerShell blocks `Activate.ps1`**, allow local scripts for your user once and retry:
  ```powershell
  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
  .\.venv\Scripts\Activate.ps1
  ```
- **If you need to reinstall/update dependencies** inside `.venv`:
  ```powershell
  pip install -r requirements.txt
  ```

---

## Step 4: Start the Marga-Darshi Laptop Server

From `d:\Margadarshi\marga-darshi` with `(.venv)` active:

### Mode A: Live Robot (Remote Raspberry Pi + Adaption AI)

```powershell
# Defaults to --start-node gate_2 and USE_REAL_DISTANCE=True for the 6x6 ft floor map
python app.py --driver remote --pi-url http://10.232.62.230:5001
```

### Mode B: Laptop Simulation Only (No Pi / Arduino Required)

```powershell
python app.py --driver sim
```

### Optional Server Flags

| Flag | Purpose |
| :--- | :--- |
| `--start-node gate_2` | Override starting node (`gate_2`, `gate_3`, `gate_4`, `new_cse_block`, `idea_lab`, etc.) |
| `--start-heading 270` | Override initial compass heading (`0`=N, `90`=E, `180`=S, `270`=W) |
| `--no-ssl` | Run plain HTTP (`http://...`) instead of adhoc HTTPS (`https://...`) |
| `--mock-llm` | Use 0-token mock LLM responses instead of calling Adaption AI |
| `--port 5000` | Change server port (default is `5000`) |
| `--pi-url http://<PI_IP>:5001` | Override `PI_BRIDGE_URL` from `config.py` |

Example (plain HTTP + simulation + real Adaption AI):
```powershell
python app.py --driver sim --no-ssl
```

---

## Step 5: Open & Use the Web Interface

1. Open your browser:
   - **Default (HTTPS):** `https://localhost:5000` *(accept the self-signed certificate warning in the browser)*
   - **If using `--no-ssl`:** `http://localhost:5000`
   - **From another device on the same Wi-Fi (e.g., phone/tablet):** `https://<LAPTOP_IP>:5000` *(HTTPS is required by browsers for microphone access on non-localhost URLs)*
2. Test a voice or text campus query in the UI to confirm **Adaption AI** responds and navigation/motor commands dispatch.
3. **No-Sensor Mobile Safety & Remote Controller:**
   - **🚧 Obstacle (O):** Halts autonomous escort immediately (`PAUSE` to Arduino + Kannada obstacle audio) and resumes when tapped again (`RESUME`).
   - **👣 Visitor Far (F):** Pauses escort if the visitor falls behind (`PAUSE` + Kannada wait audio) and resumes when tapped again.
   - **Manual Remote D-Pad (`POST /api/manual`):** Hold or tap **▲ / ▼ / ◀ / ▶ / STOP** (or use Arrow keys / `W A S D` / `Space` on desktop) with Slow (`140`), Cruise (`175`), or Brisk (`220`) PWM to steer the bot manually in all directions around obstacles.
4. **Ping / Call Bot to Your Location (`POST /api/ping`):**
   - Select your current campus node/building in the **📍 Call Bot Here** dropdown (or tap **📡 Ping GPS** when GPS Stream is active) to dispatch the bot from wherever it is to your location, where it will wait in `IDLE` for your request.

---

## Step 6: Stopping Services & Troubleshooting

- **Stop either server cleanly:** Press `Ctrl + C` in its terminal window.
- **Pi bridge unreachable (`Connection refused` / timeout):**
  - Confirm laptop and Pi are on the same network/hotspot.
  - Check the Pi's current IP with `hostname -I` on the Pi and pass `--pi-url http://<NEW_IP>:5001` to `app.py`.
- **Serial port permission denied on Pi (`/dev/ttyACM0`):**
  - Add user to `dialout` group once: `sudo usermod -a -G dialout $USER` (then log out and back in).
- **Port `5000` already in use on Windows:**
  - Run `python app.py --driver remote --pi-url http://10.232.62.230:5001 --port 5005` or stop the conflicting process.
