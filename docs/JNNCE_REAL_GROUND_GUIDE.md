# JNNCE Floor Prototype Guide (300 cm × 300 cm Graph)

Use [jnnce_6ftx6ft_map.jpg](../assets/maps/jnnce_6ftx6ft_map.jpg) or [jnnce_6ftx6ft_map.svg](../assets/maps/jnnce_6ftx6ft_map.svg) as a printable visual reference for the **0.75 × 0.5 ft (22.9 × 15.2 cm)** Raspberry Pi robot.

> [!NOTE]
> The active navigation graph in `marga-darshi/data/campus_map.json` uses a **300 cm × 300 cm** (`3.0 m × 3.0 m`) orthogonal grid with **4 gates, 10 road junctions, 24 landmarks (38 nodes total)**, and **30 cm** road lanes. If you print or tape the 6 ft × 6 ft (183 cm × 183 cm) mat, pass `--distance-scale 0.61` (`183 / 300`) when running on hardware so physical travel distances match the mat.

---

## Step 1: Lay Out the Orthogonal Floor Grid

1. **Outer Boundary:** Mark a **300 cm × 300 cm** square on the floor with masking tape (or **183 cm × 183 cm** with `--distance-scale 0.61`).
2. **Drivable Robot Roads (`30 cm` wide):** Lay dark tape strips along the exact centerlines from `campus_map.json`:
   - **East Edge (Savalanga Road — entry gates only, excluded from internal routing):** `x = 284 cm` (`Gate 4` at `y = 50`, `Gate 3` at `y = 114`, `Gate 2` at `y = 174`, `Gate 1` at `y = 276`)
   - **Front Campus Spine:** `x = 223 cm`
   - **Inner Campus Spine:** `x = 69 cm`
   - **Horizontal Campus Roads:** `y = 50 cm`, `y = 114 cm`, `y = 174 cm`, `y = 220 cm`, `y = 276 cm`
3. **Place Paper / Thermocol Buildings:** Place each block at its `building_x_cm, building_y_cm` coordinate from `marga-darshi/data/campus_map.json` so the road centerlines stay clear for the robot.

---

## Step 2: Verify the Map & Test Routes in Simulation

From `marga-darshi/`, run the simulation in [README.md](../README.md) or [COMMANDS.md](COMMANDS.md):

- Test routes like `gate_2` → `new_cse_block` and `gate_2` → `idea_lab` in the web UI.
- Verify that all internal routes stay inside the campus spines (never using Savalanga main road) and execute exact `90°` orthogonal turns.
- Keep a backup of `marga-darshi/data/campus_map.json` before saving custom edits via `POST /api/map/save`.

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

By default, GPIO drivers use **real `campus_map.json` edge distances** (`GPIO_REAL_DISTANCE = True`, `USE_REAL_DISTANCE = True`, `METER_MS = 2000` at `PWM_CRUISE = 175`):

1. For supervised floor tests, send a `2000 ms` manual forward pulse and measure the actual distance traveled.
2. If `2000 ms` travels `80 cm`, set `METER_MS = int(2000 * 100 / 80)` → `2500` in `config.py`.
3. Calibrate `TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS`, and `TURN_180_MS` separately (with `TURN_PWM = 190` and `TURN_BRAKE_MS = 60`).
4. To scale distances for a smaller mat (like 6 ft × 6 ft), pass `--real-road --distance-scale 0.61`.
5. Obstacle and visitor-far alerts depend on manual UI input (`/api/sim/obstacle`, `/api/sim/user_far`). Always keep a physical motor power cutoff available.
