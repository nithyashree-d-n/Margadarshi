# JNNCE 6 ft × 6 ft (183 cm × 183 cm) Floor Prototype Guide

Use the [JPG](../assets/maps/jnnce_6ftx6ft_map.jpg) or [SVG](../assets/maps/jnnce_6ftx6ft_map.svg) as your exact floor layout guide for your **0.75 × 0.5 ft (22.9 × 15.2 cm)** Raspberry Pi robot.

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

## Verify the map and calibrate

From the application folder, run the simulation in [the quick start](../README.md).
Check Gate 2 to New CSE and Gate 2 to IDEA Lab on the map. Use the map builder
at /map-builder to inspect the graph. Keep a backup before editing campus_map.json.

Follow [SSH setup](SETUP.md) for a dry run. Set the initial position with
--start-node gate_3 --start-heading 270 or --start-node new_cse_block --start-heading 0.

The GPIO driver assumes one metre per edge by default. For supervised floor
tests measure actual travel at cruise PWM. If a 2000 ms pulse travels 80 cm,
estimate METER_MS as 2000 times 100 divided by 80, or 2500. Calibrate
TURN_LEFT_90_MS, TURN_RIGHT_90_MS and TURN_180_MS separately in config.py.
Only enable --real-road after checking the graph distances and floor scale.
Obstacle and visitor alerts depend on manual input. Keep a physical cutoff available.
