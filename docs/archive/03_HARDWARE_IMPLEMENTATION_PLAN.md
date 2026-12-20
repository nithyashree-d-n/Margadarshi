# 03 — Beginner-Friendly Hardware & Safety Guide: Marga-Darshi

> **Hardware on Hand:** **Raspberry Pi 3 Model B+ (2017, 1 GB RAM)** [Public Lab] + **Arduino (Uno/Nano)** + **DC Motors & Wheels** + **Personal Android Phone** + **Personal i7 Laptop**  
> **Experience Level:** Beginner-friendly, step-by-step, with strict component-protection rules so **nothing gets burned or spoiled**.

---

## 1. Raspberry Pi 3 Model B+ (2017) — What You Must Know

Your Pi 3B+ has **1 GB RAM** and a **Micro-USB 5V power port**. Keep these 4 rules in mind so it runs fast and never corrupts:

1. **Power Supply (5V 2.5A Micro-USB):**
   - Use a good **5V 2.5A–3A wall adapter or power bank** with a thick Micro-USB cable.
   - **Never** power the Pi 3B+ from your laptop's USB port (it only gives ~0.5A–0.9A, causing random reboots and Wi-Fi drops).
   - If you see a small **yellow lightning bolt** on screen or slow Wi-Fi, your cable/power bank is too weak.
2. **Protect the 1 GB RAM (Keep It Light):**
   - **Do NOT open Chrome, YouTube, or VS Code on the Pi itself**—it will freeze at 1 GB RAM.
   - Run only the Python Flask server (`app.py`) on the Pi. Do all code editing on your i7 laptop and copy files via `scp`.
3. **Always Shut Down Cleanly:**
   - **Never** yank the Micro-USB cable while the Pi is on! Always run `sudo shutdown -h now` over SSH and wait ~10 seconds until the green `ACT` LED stops blinking. Yanking power can corrupt the SD card.
4. **Wi-Fi Tip:**
   - Pi 3B+ supports both 2.4 GHz and 5 GHz, but **2.4 GHz Mobile Hotspot** has better range and stability indoors.

---

## 2. Golden Hardware Safety Rules (Read Before Touching Any Wire!)

Because we are short on spare parts, follow these **6 non-negotiable habits** to avoid frying your Pi, Arduino, or motor driver:

1. **Rule of Zero-Power Wiring:** **Unplug BOTH** the Pi power bank and the motor battery **every single time** before plugging, unplugging, or adjusting any wire. One slipped wire under power can short `+12V` into a `5V` pin and destroy the board instantly.
2. **Never Put Bare Boards on Metal:** Never rest the Pi, Arduino, or L298N directly on a metal table, aluminum laptop body, or foil. Always place them on **cardboard, wood, plastic, or a dry notebook** so the metal pins underneath don't short-circuit.
3. **Check `+` and `-` Twice (Polarity):** Before tightening battery wires into the L298N, verify **Red (`+`) $\rightarrow$ `+12V`** and **Black (`-`) $\rightarrow$ `GND`**. Reversing battery polarity burns the driver chip in 1 second.
4. **Never Connect Motors Directly to Arduino:** Arduino pins can only supply tiny sensor currents (`~20 mA`). DC motors pull `300–1000+ mA` and will permanently kill the Arduino if wired directly. Always go **Arduino $\rightarrow$ L298N Motor Driver $\rightarrow$ Motors**.
5. **USB-Only Between Pi and Arduino:** Connect the Pi 3B+ to the Arduino **only via USB cable** (never wire Pi GPIO pins directly to Arduino pins—Pi is `3.3V` and Arduino is `5V`).
6. **First Test = Wheels in the Air:** Whenever you upload new motor code, prop the robot chassis on a small box/book so the **wheels spin freely in the air**. Keep one hand near the battery plug so you can unplug immediately if anything spins the wrong way or gets warm.

---

## 3. Critical Prerequisite Check (Motor Driver & Battery)

Before wiring your motors and wheels, confirm you have:
1. **L298N (or L293D) Motor Driver Module** (needed between Arduino and motors).
2. **External Motor Battery Pack** (`7.4V–12V` Li-ion 2S/3S pack, or `6x–8x AA` battery holder).

---

## 4. Step-by-Step Wiring Guide (Beginner-Safe)

Do all steps below with **ALL POWER UNPLUGGED**:

### Step A: Motors $\rightarrow$ L298N Driver
1. Connect the two wires of the **Left Motor** to L298N **`OUT1`** and **`OUT2`** screw terminals.
2. Connect the two wires of the **Right Motor** to L298N **`OUT3`** and **`OUT4`** screw terminals.
   *(Don't worry if a wheel spins backward later—you can just swap its two wires or swap `IN1/IN2` in code.)*

### Step B: Arduino $\rightarrow$ L298N Signal Wires (Only 7 Wires!)
1. **Remove the two black jumper caps** on **`ENA`** and **`ENB`** on the L298N (this lets Arduino control wheel speed).
2. **Keep the `5V-EN` jumper ON** (next to the `+12V / GND / +5V` screw block), and **leave the L298N `+5V` screw terminal EMPTY** (do NOT wire it to Arduino—Arduino gets 5V from the Pi USB cable).
3. Plug these female-to-male jumper wires carefully:

| L298N Pin | Arduino Uno/Nano Pin | What It Does |
| :--- | :---: | :--- |
| **`ENA`** | `D5` (PWM) | Left wheel speed |
| **`IN1`** | `D7` | Left wheel direction A |
| **`IN2`** | `D8` | Left wheel direction B |
| **`IN3`** | `D9` | Right wheel direction A |
| **`IN4`** | `D10` | Right wheel direction B |
| **`ENB`** | `D6` (PWM) | Right wheel speed |
| **`GND`** *(middle screw)* | **`GND`** on Arduino | **Mandatory Common Ground!** |

### Step C: Motor Battery $\rightarrow$ L298N Power
1. Connect Battery **`+` (Red)** to L298N **`+12V`** screw terminal.
2. Connect Battery **`-` (Black)** to L298N **`GND`** screw terminal (sharing the terminal with the Arduino `GND` wire).

### Step D: Strain Relief (Prevents Loose Wires)
- Gently tug every wire to make sure screw terminals are tight and Dupont pins sit all the way down.
- Use **electrical tape or hot glue** around the Arduino/L298N pin headers so vibrations from driving don't shake a wire loose.

---

## 5. Dual-Rail Power Architecture (Visual Check)

```text
[boAt PB435 (USB-A Port, 5V/3A)] ──(Micro-USB PWR IN)──► [Pi 3B+] ──(USB Cable)──► [Arduino Uno/Nano]
                                                                                          │
[7.4V–12V Battery] ────────────────────────────────────► [L298N Driver]                   │
                                                               │                          │
                                                          (Common GND) ◄──────────────────┘
```

- **boAt PB435 Power Bank Rule:** Plug into **USB-A 1 or USB-A 2** on the PB435 (never its Micro-USB input port) $\rightarrow$ Pi 3B+ `PWR IN`. Keep the PB435 dedicated to the Pi only during the demo so plugging/unplugging a second fast-charge device doesn't cause a brief power dip.
- **Personal Laptop & Phone Isolation:** Your personal i7 laptop (`Public` Firewall ON) and personal Android phone **never** connect via USB to the Pi or Arduino—only over Wi-Fi (`SSH`/`scp`/Chrome Incognito HTTPS).

---

## 6. Optional: HC-05 Bluetooth Module (Pi $\leftrightarrow$ Arduino)

You also have an **HC-05 Bluetooth module**. While **USB cable (`115200` baud) is still recommended** when Pi and Arduino sit on the same chassis (zero pairing drops, powers Arduino automatically), here is how to use HC-05 safely if you ever want wireless Pi $\leftrightarrow$ Arduino:

1. **Voltage Safety (Critical!):** HC-05 `RX` pin is **3.3V logic** (even though `VCC` is `5V`). Use a `1kΩ + 2kΩ` voltage divider between Arduino `TX` (`5V`) and HC-05 `RX`, or only use HC-05 if you have resistors.
2. **Upload Rule:** **Always unplug HC-05 from Arduino `D0/D1` (`RX/TX`) before clicking Upload in Arduino IDE**, otherwise code upload will fail.
3. **Baud Rate & Port:** HC-05 defaults to **`9600` baud** in data mode. Update `Serial.begin(9600)` in `margadarshi.ino` and `SERIAL_BAUD = 9600` in `config.py`, then bind `/dev/rfcomm0` on the Pi (`arduino_driver.py` auto-detects `/dev/rfcomm*`).
4. **Extra Power Note:** Without the Pi USB cable, the Arduino will need its own `5V` or `7–9V` supply.

---

## 6. How Missing Sensors & Audio Work Without Extra Hardware

| Missing Part | How We Handle It | Real Physical Effect |
| :--- | :--- | :--- |
| **USB Mic & Speaker** | Android Phone Chrome (`https://<pi-ip>:5000`) | Phone mic records Kannada; phone speaker plays Kannada replies loudly. |
| **Front Ultrasonic (`<35 cm`)** | **Obstacle** button on Phone/Laptop UI (`O`) | Pi sends `PAUSE` to Arduino $\rightarrow$ **physically stops wheels** + plays `obstacle.mp3`. |
| **Rear Ultrasonic (`>150 cm`)** | **Visitor Far** button on UI (`F`) | Pi sends `PAUSE` to Arduino $\rightarrow$ **physically pauses wheels** + plays `wait_check.mp3`. |

---

## 7. Safe First Power-On & Calibration Checklist

1. **Pre-Power Check:** Lift wheels onto a box. Double-check `+12V`/`GND` polarity and common `GND`.
2. **Plug USB (Arduino $\leftrightarrow$ Laptop or Pi) First:** Upload `margadarshi.ino`.
3. **Plug Motor Battery:** Feel the L298N chip lightly after 5 seconds—if it's cool and no smell/smoke, you're good!
4. **Serial Monitor Test (`115200` baud):** Send `F:2000:180`, `L:600`, `R:600`, `PAUSE`, `RESUME`, `S`. If one wheel spins backward, swap its 2 motor wires at `OUT1/OUT2` (with battery unplugged!).
5. **Floor Calibration (Hour 17):** Put on the demo floor, measure `1 meter` forward (`METER_MS`) and `90°` turns (`TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS`), and save in `config.py`.
