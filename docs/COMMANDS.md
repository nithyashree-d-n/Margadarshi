# Marga-Darshi — Commands (Run One After Another)

---

## First-Time Setup (Run Once)

### Step 1 — Laptop Setup
- **Where:** Windows Laptop → VS Code PowerShell terminal
- **When:** First time only

```powershell
Set-Location .\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Step 2 — Run Tests
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** After setup or any code change

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Step 3 — Check Raspberry Pi IP
- **Where:** Raspberry Pi terminal
- **When:** Every time the Pi connects to Wi-Fi / hotspot

```sh
hostname -I
```

### Step 4 — Verify Pi GPIO Library (SSH mode)
- **Where:** Raspberry Pi terminal
- **When:** First time only

```sh
python3 -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"
```

---

## Run Live Robot (Laptop + Raspberry Pi over SSH + Mobile Phone)

### Step 1 — Go to Project Folder
- **Where:** Windows Laptop → VS Code PowerShell
- **When:** Every session

```powershell
Set-Location .\marga-darshi
```

### Step 2 — Copy Motor Bridge to Pi
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** First time, or after updating `pi_gpio_bridge.py`

```powershell
$PiIP = "<PI_IP>"
scp .\pi_gpio_bridge.py "pi@${PiIP}:pi_gpio_bridge.py"
```

### Step 3 — Start Live Robot + Mobile HTTPS Server
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** To run the real robot (add `--mock-llm` if `ADAPTION_API_KEY` is not set)

```powershell
$PiIP = "<PI_IP>"
$env:HOST = "0.0.0.0"
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --live-gpio
```

### Step 4 — Find Laptop IP (if needed for Mobile Phone)
- **Where:** Windows Laptop → new VS Code PowerShell tab
- **When:** When opening the UI on your phone browser

```powershell
(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -match "Wi-Fi" }).IPAddress
```

### Step 5 — Open UI on Phone
- **Where:** Mobile phone browser (same Wi-Fi/hotspot as Laptop and Pi)
- **When:** After Step 3 prints the Flask startup banner

```text
https://<LAPTOP_IP>:5000
```

---

## Run Directly on Raspberry Pi (No Laptop Needed)

### Step 1 — First-Time Pi Setup
- **Where:** Raspberry Pi terminal
- **When:** First time only

```sh
cd ~/Margadarshi/marga-darshi
python3 pi_pin_check.py
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

### Step 2 — Start Server on Pi
- **Where:** Raspberry Pi terminal (`~/Margadarshi/marga-darshi`)
- **When:** Every session (add `--mock-llm` if no API key)

```sh
.venv/bin/python app.py --driver gpio --start-node gate_2 --start-heading 270
```

### Step 3 — Open UI on Phone
- **Where:** Mobile phone browser (same Wi-Fi/hotspot as Pi)
- **When:** After Step 2 starts

```text
https://<PI_IP>:5000
```

---

## Run Simulation Only (No Raspberry Pi)

### Step 1 — Go to Project Folder
- **Where:** Windows Laptop → VS Code PowerShell
- **When:** Every session

```powershell
Set-Location .\marga-darshi
```

### Step 2 — Start Simulator (HTTPS for Phone)
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** When testing with phone mic/GPS without hardware

```powershell
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm
```

### Step 2 (Alt) — Start Simulator (HTTP for Laptop Only)
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** Quick local browser preview

```powershell
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
```

### Step 3 — Open UI
- **Where:** Laptop browser (for HTTP alt) or Phone browser (for HTTPS)
- **When:** After server starts

```text
http://127.0.0.1:5000
```

---

## Utility Commands

### Generate Kannada Audio Cache
- **Where:** Windows Laptop → VS Code PowerShell (`marga-darshi/`)
- **When:** Once, or after changing cached phrases

```powershell
.\.venv\Scripts\python.exe audio\generate_cache.py
```

### Clear `HOST` Env Var
- **Where:** Windows Laptop → VS Code PowerShell
- **When:** After stopping `ssh-gpio` mode if you want default host binding back

```powershell
Remove-Item Env:HOST
```

---

## Quick Run on Laptop (Copy & Paste)

- **Where:** Windows Laptop → VS Code PowerShell
- **When:** Anytime you want to run Marga-Darshi on your laptop

```powershell
Set-Location .\marga-darshi
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
```

Then open: `http://127.0.0.1:5000`
