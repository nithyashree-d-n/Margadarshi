# JNNCE 6 ft × 6 ft (183 cm × 183 cm) Floor Prototype Guide

Use [jnnce_6ftx6ft_map.jpg](../assets/maps/jnnce_6ftx6ft_map.jpg) or [jnnce_6ftx6ft_map.svg](../assets/maps/jnnce_6ftx6ft_map.svg) as your floor layout guide for the **0.75 × 0.5 ft (22.9 × 15.2 cm)** Raspberry Pi robot.

---

## Step 1: Lay Out the 6 ft × 6 ft (183 cm × 183 cm) Floor Grid

1. **Outer Boundary:** Mark a **6 ft × 6 ft (183 cm × 183 cm)** square on the floor with masking tape. Mark `1 ft (30.5 cm)` intervals along the top and left edges.
2. **Drivable Robot Roads (`28 cm` wide):** Lay dark paper or tape strips along:
   - **East Edge (Savalanga Road):** `x = 170 cm` (`Gate 4` at `y = 38`, `Gate 3` at `y = 84`, `Gate 2` at `y = 130`)
   - **Front Campus Spine:** `x = 128 cm` (`y = 38` to `169`)
   - **Inner Campus Spine:** `x = 44 cm` (`y = 38` to `169`)
   - **Horizontal Roads:** `y = 38` (Gate 4), `y = 84` (Gate 3), `y = 130` (Gate 2), `y = 169` (Parallel bottom road, `x = 44` to `128`).
3. **Place Paper / Thermocol Buildings:** Place each block at the `(x, y) cm` center printed on `jnnce_6ftx6ft_map.jpg`.

---

## Step 2: Verify the Map & Test Routes in Simulation

From `marga-darshi/`, run the simulation in [README.md](../README.md) or [COMMANDS.md](COMMANDS.md):

- Test routes like `gate_2` → `new_cse_block` and `gate_2` → `idea_lab` in the UI.
- Open `/map-builder` to inspect or edit the graph. Keep a backup of `marga-darshi/data/campus_map.json` before saving changes.

---

## Step 3: Run & Calibrate on Hardware (`gpio` or `ssh-gpio`)

Follow [SETUP.md](SETUP.md) for either **direct on-Pi** (`--driver gpio`) or **laptop SSH** (`--driver ssh-gpio`). Set the robot's physical starting pose to match the floor mat:

```sh
# Example: starting at Gate 3 facing West (270°)
.venv/bin/python app.py --driver gpio --start-node gate_3 --start-heading 270 --mock-llm --no-ssl

# Example: starting at New CSE Block facing North (0°)
.venv/bin/python app.py --driver gpio --start-node new_cse_block --start-heading 0 --mock-llm --no-ssl
```

### Motor Timing Calibration (`marga-darshi/config.py`)

By default, GPIO drivers assume **1.0 m per graph edge** (`GPIO_REAL_DISTANCE = False`, `DEMO_EDGE_METERS = 1.0`, `METER_MS = 2000` at `PWM_CRUISE = 175`).

1. For supervised floor tests, send a `2000 ms` manual forward pulse and measure the actual distance traveled.
2. If `2000 ms` travels `80 cm`, set `METER_MS = int(2000 * 100 / 80)` → `2500` in `config.py`.
3. Calibrate `TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS`, and `TURN_180_MS` separately in `config.py`.
4. Only enable `--real-road` (and optionally `--distance-scale`) after verifying graph distances and floor scale.
5. Obstacle and visitor-far alerts depend on manual UI input (`/api/sim/obstacle`, `/api/sim/user_far`). Always keep a physical motor power cutoff available.
