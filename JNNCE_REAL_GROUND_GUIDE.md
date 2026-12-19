# JNNCE 6 ft × 6 ft (183 cm × 183 cm) Floor Prototype Guide

Use `jnnce_6ftx6ft_map.jpg` (or `.svg`) as your exact floor layout guide for your **0.75 × 0.5 ft (22.9 × 15.2 cm)** Arduino robot.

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

## Step 2: Verify Map Graph Integrity

```powershell
d:\Margadarshi\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, r'd:\Margadarshi\marga-darshi'); from core.navigator import CampusNavigator; nav = CampusNavigator(); print('Nodes:', len(nav.nodes)); print('Gate 2 -> New CSE:', nav.plan_route('gate_2', 'new_cse_block').path); print('Gate 2 -> IDEA Lab:', nav.plan_route('gate_2', 'idea_lab').path)"
```

---

## Step 3: Calibrate Arduino Motor Timings on Your Floor

Once the Arduino bot is built, tune these 4 constants in `marga-darshi/config.py` on the actual floor surface:

- `METER_MS` (default `2000`): Milliseconds to drive **1.00 meter** (`100 cm`) straight at `PWM_CRUISE` (`175`).
  - *Tip:* Command `F:2000:175` over Serial. If the bot travels `80 cm` instead of `100 cm`, set `METER_MS = int(2000 * 100 / 80) = 2500`.
- `TURN_LEFT_90_MS` (default `550`): Milliseconds for an exact **90° left** spin (`L:550`).
- `TURN_RIGHT_90_MS` (default `550`): Milliseconds for an exact **90° right** spin (`R:550`).
- `TURN_180_MS` (default `1100`): Milliseconds for a **180° U-turn** (`R:1100`).

---

## Step 4: Launch at Any Gate or Building

`START_NODE` defaults to `gate_2` (facing West `270°` into campus) with `USE_REAL_DISTANCE=True` (drives exact floor meters from `campus_map.json`).

```powershell
# Start at Gate 2 (default)
python app.py --driver remote --pi-url http://10.232.62.230:5001

# Start at Gate 3 facing West (270 deg)
python app.py --driver remote --pi-url http://10.232.62.230:5001 --start-node gate_3 --start-heading 270

# Start at New CSE Block facing North (0 deg)
python app.py --driver remote --pi-url http://10.232.62.230:5001 --start-node new_cse_block --start-heading 0
```

---

## Step 5: No-Sensor Mobile Obstacle & Remote Override

Because the prototype chassis has no ultrasonic sensors or camera, open `https://<LAPTOP_IP>:5000` on your phone to:
- Tap **🚧 Obstacle** to halt autonomous escort (`PAUSE`) if something blocks the `28 cm` corridor, and tap again to `RESUME`.
- Use the **D-Pad Remote Controller** (**▲ Forward**, **▼ Back**, **◀ Left**, **▶ Right**, **STOP**) to manually steer around obstacles (`POST /api/manual`).
- Use **📍 Call Bot Here** (`POST /api/ping`) to summon the bot from wherever it currently is to your selected campus node (or nearest GPS node).
