# Run Commands — Raspberry Pi + Mobile UI (VS Code Terminal)

Use these commands to **run Marga-Darshi for real** with the Raspberry Pi and control it from your **mobile phone browser** over HTTPS (required for phone microphone & GPS).

> **Before running:**
> - Connect your **Raspberry Pi**, **Laptop** (if using SSH mode), and **Mobile Phone** to the **same private Wi-Fi / mobile hotspot**.
> - Keep wheels raised or a physical motor power switch within reach on first run.

---

## Option 1: Laptop + Raspberry Pi over SSH (`--driver ssh-gpio`) + Mobile UI

Run these in the **VS Code PowerShell Terminal** on Windows inside `D:\Margadarshi\marga-darshi`:

### 1. Copy the motor bridge to the Pi *(once, or after updates)*
```powershell
$PiIP = "10.232.62.230"   # Replace with your Pi's IP from `hostname -I`
scp .\pi_gpio_bridge.py "pi@${PiIP}:pi_gpio_bridge.py"
```

### 2. Run Live Robot + Mobile HTTPS Server
```powershell
$PiIP = "10.232.62.230"   # Replace with your Pi's IP
$env:HOST = "0.0.0.0"     # Allow mobile phone on the same Wi-Fi/hotspot to connect
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --live-gpio
```
*(If you have not set `ADAPTION_API_KEY` in `.env` yet, add `--mock-llm` to the command above.)*

### 3. Open on Your Mobile Phone
1. Find your laptop's hotspot/Wi-Fi IPv4 address (printed in the Flask startup banner, or run `(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -match "Wi-Fi" }).IPAddress`).
2. On your **mobile browser**, open:
   **`https://<LAPTOP_IP>:5000`**
3. Tap **Advanced -> Proceed** to accept the local self-signed HTTPS certificate.

---

## Option 2: Run Directly on Raspberry Pi (`--driver gpio`, No Laptop Needed) + Mobile UI

Run these on the **Raspberry Pi** (via Pi terminal or VS Code Remote-SSH) inside `~/Margadarshi/marga-darshi`:

```sh
.venv/bin/python app.py --driver gpio
```
*(Add `--mock-llm` if running without `ADAPTION_API_KEY` in `.env`. Add `--real-road --distance-scale 1.0 --start-node gate_2 --start-heading 270` after calibrating `METER_MS` and `TURN_*_MS` in `config.py`.)*

### Open on Your Mobile Phone
On your **mobile browser** (same Wi-Fi/hotspot as the Pi), open:
**`https://<PI_IP>:5000`**

---

## Option 3: Laptop Simulation Only (`--driver sim`, No Pi)

Run in **VS Code PowerShell Terminal** inside `D:\Margadarshi\marga-darshi`:

```powershell
# With Mobile UI (HTTPS)
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm

# Laptop-only quick preview (HTTP)
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
```

---

## First-Time Setup (From 0 — Only Needed Once)

### Windows Laptop (`D:\Margadarshi\marga-darshi` in VS Code PowerShell)
```powershell
Set-Location .\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # Edit .env to set ADAPTION_API_KEY
```

### Raspberry Pi (`~/Margadarshi/marga-darshi` on the Pi)
- **If using Option 1 (`ssh-gpio`):** Only `RPi.GPIO` is needed on the Pi (`python3 -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"`). Do **not** install Flask requirements on the Pi.
- **If using Option 2 (`gpio` direct):**
  ```sh
  cd ~/Margadarshi/marga-darshi
  python3 pi_pin_check.py   # Optional: verify pins with L298N unplugged
  python3 -m venv --system-site-packages .venv
  .venv/bin/python -m pip install -r requirements.txt
  cp .env.example .env      # Edit .env to set ADAPTION_API_KEY
  ```

---

## Useful Checks & Flags

| Task | Command (inside `marga-darshi`) |
| --- | --- |
| Stop the running server | Press **`Ctrl + C`** in the terminal |
| Port `5000` is busy | Add `--port 5005` |
| Run unit tests (24 tests, safe without hardware) | `.\.venv\Scripts\python.exe -m unittest discover -s tests` |
| Pre-generate Kannada audio cache | `.\.venv\Scripts\python.exe audio\generate_cache.py` |
| Skip audio download at startup | Add `--skip-audio-cache` |
| Offline NLU/RAG without API key | Add `--mock-llm` |
| Reset `HOST` env var in PowerShell | `Remove-Item Env:HOST` |

### CLI Flags & `.env` Reference

| CLI Flag | Env Var (`.env`) | Default | Description |
| --- | --- | --- | --- |
| `--driver` | `DRIVER_MODE` | `sim` | `sim`, `gpio` (direct Pi), or `ssh-gpio` (laptop-to-Pi) |
| `--pi-ssh` | `PI_SSH` | `pi@raspberrypi.local` | SSH target `user@host` for `ssh-gpio` |
| `--live-gpio` | — | `False` | Enable live motor pins over `ssh-gpio` |
| `--mock-llm` | `MOCK_LLM` | `false` | Use 0-token offline NLU/RAG instead of Adaption AI |
| `--skip-audio-cache` | — | `False` | Skip startup Edge-TTS cache check |
| `--start-node` | `START_NODE` | `gate_2` | Initial node ID (`gate_2`, `gate_3`, `new_cse_block`, `idea_lab`, etc.) |
| `--start-heading` | `START_HEADING_DEG` | `270.0` | Initial heading in degrees (`0`=N, `90`=E, `180`=S, `270`=W) |
| `--real-road` | `USE_REAL_DISTANCE` | `false` (GPIO) / `true` (sim) | Use real `campus_map.json` edge meters instead of `1.0 m` demo edges |
| `--distance-scale` | `DISTANCE_SCALE` | `1.0` | Scale multiplier for `--real-road` |
| `--no-ssl` | — | `False` | Run plain HTTP instead of adhoc HTTPS |
| `--port` | `PORT` | `5000` | Server port |
| — | `HOST` | `0.0.0.0` (`127.0.0.1` in `ssh-gpio`) | Bind IP address |
| — | `ADAPTION_API_KEY` | `""` | API key for live Adaption AI |
