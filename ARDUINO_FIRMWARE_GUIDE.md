# Arduino Firmware & Wiring Guide (Marga-Darshi)

Complete reference for writing, wiring, flashing, and testing the **Arduino Uno / Nano** motor controller for the **6 ft × 6 ft (183 cm × 183 cm)** JNNCE floor prototype (**0.75 × 0.5 ft / 22.9 × 15.2 cm** robot).

> **Existing starter firmware:** `marga-darshi/arduino/margadarshi/margadarshi.ino` already implements the core non-blocking differential drive loop.

---

## 1. Hardware Pinout (Arduino Uno / Nano + L298N)

| Arduino Pin | L298N Pin | Function |
| :--- | :--- | :--- |
| `D5` (PWM) | `ENA` | Left motor speed (`analogWrite`, **remove ENA jumper cap**) |
| `D6` (PWM) | `ENB` | Right motor speed (`analogWrite`, **remove ENB jumper cap**) |
| `D7` | `IN1` | Left motor direction A |
| `D8` | `IN2` | Left motor direction B |
| `D9` | `IN3` | Right motor direction A |
| `D10` | `IN4` | Right motor direction B |
| `D13` | Onboard LED | Active drive indicator |
| `GND` | `GND` | **Common ground** between battery, L298N, and Arduino |

### Optional Ultrasonic Safety Sensors (Recommended)
- **Front HC-SR04:** `TRIG = D2`, `ECHO = D3` (`FRONT_OBSTACLE_STOP_CM = 12.0` cm in `config.py` for the `28 cm` corridors).
- **Rear HC-SR04 (Visitor Pacing):** `TRIG = D4`, `ECHO = D11` (`REAR_USER_FAR_CM = 150.0` cm).

---

## 2. Serial Protocol (`115200` baud, `\n`-terminated)

`pi_motor_bridge.py` (on Raspberry Pi) and `hal/arduino_driver.py` communicate with the Arduino over USB serial at **`115200` baud**.

### Commands Sent to Arduino (`Pi → Arduino`)
| Command | Meaning | Example |
| :--- | :--- | :--- |
| `F:<ms>:<pwm>` | Drive forward for `<ms>` milliseconds at `<pwm>` (`0–255`) | `F:1200:175` |
| `B:<ms>:<pwm>` | Drive backward (reverse) for `<ms>` milliseconds at `<pwm>` (`0–255`) | `B:800:175` |
| `L:<ms>[:<pwm>]` | Spin left in place for `<ms>` milliseconds (optional `<pwm>`, default `190`) | `L:550` |
| `R:<ms>[:<pwm>]` | Spin right in place for `<ms>` milliseconds (optional `<pwm>`, default `190`) | `R:550` |
| `PAUSE` | Freeze motors immediately, keep remaining `ms` | `PAUSE` |
| `RESUME` | Resume remaining `ms` at previous PWM | `RESUME` |
| `S` | Emergency stop & clear active segment | `S` |

### Responses Sent by Arduino (`Arduino → Pi`)
| Response | When to `Serial.println(...)` |
| :--- | :--- |
| `READY` | Once at the end of `setup()` |
| `DONE` | Immediately when the active `F:` / `L:` / `R:` timer reaches `0` |
| `OBSTACLE` | *(Optional)* When front ultrasonic distance `< 12 cm` |
| `CLEAR` | *(Optional)* When front ultrasonic distance `>= 18 cm` |

---

## 3. Non-Blocking Firmware Design Rules

1. **Never use `delay()` during movement:** Use `millis()` deltas in `loop()` so `S` (Emergency Stop) or `PAUSE` is processed within `1–2 ms` at any time.
2. **Always send `DONE` once per segment:** `pi_motor_bridge.py` increments `done_seq` only when it reads `"DONE\n"`. If `DONE` is missing, the laptop waits until watchdog timeout.
3. **Always `stopAll()` on `S`:** Do **not** send `DONE` on `S` unless you want the bridge to count it; `stopAll()` halts motors and resets `remainingMs = 0`.
4. **Right/Left Motor Trim:** If your two DC motors spin at slightly different speeds, add a trim factor in `applyOutputs()` (e.g., `analogWrite(PIN_ENA, pwm); analogWrite(PIN_ENB, constrain(pwm + 8, 0, 255));`) so the bot drives straight down `24 cm` wide corridors.

---

## 4. Flashing & Testing Checklist

1. **Flash `marga-darshi/arduino/margadarshi/margadarshi.ino`** via Arduino IDE (`115200` baud).
2. **Test in Arduino Serial Monitor (`115200` baud, Newline):**
   - Expect `READY` on boot.
   - Send `F:1000:175` → wheels spin forward for 1 second, then print `DONE`.
   - Send `B:1000:175` → wheels spin backward (reverse) for 1 second, then print `DONE`.
   - Send `L:550` → spins left 90°, prints `DONE`.
   - Send `F:5000:175` then immediately send `S` → stops immediately.

> **No-Sensor Operation:** When ultrasonic sensors are not connected, use the mobile web UI's **🚧 Obstacle** button (`PAUSE`/`RESUME`) to halt autonomous escort and the **D-Pad Remote Controller** (`F:`, `B:`, `L:`, `R:`, `S` via `/api/manual`) to steer manually around obstacles.
3. **Connect Arduino USB to Raspberry Pi:**
   ```bash
   ls /dev/ttyACM* /dev/ttyUSB*
   cd ~/marga-darshi
   python3 pi_motor_bridge.py
   ```
4. **Calibrate on the 6 × 6 ft (183 × 183 cm) floor:** Update `METER_MS`, `TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS`, and `TURN_180_MS` in `marga-darshi/config.py`.
