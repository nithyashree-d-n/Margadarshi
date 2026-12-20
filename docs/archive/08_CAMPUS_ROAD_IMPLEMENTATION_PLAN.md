# 08 — JNNCE 6 ft × 6 ft (183 cm × 183 cm) Floor Prototype Plan

**Goal:** Build and run a paper/thermocol floor prototype of **JNNCE Shivamogga** inside a **6 ft × 6 ft (183 cm × 183 cm)** boundary with **28 cm wide drivable roads** for a **0.75 ft × 0.5 ft (22.9 × 15.2 cm, 27.5 cm turn sweep)** Arduino + Raspberry Pi robot.

---

## Visual Blueprints
- **Printable Image:** `jnnce_6ftx6ft_map.jpg`
- **Vector Blueprint:** `jnnce_6ftx6ft_map.svg`

---

## Campus Layout Summary (North-Up)
- **East Edge — Savalanga Road (`x = 170 cm`):** `Gate 4` (`y = 38`), `Gate 3` (`y = 84`), `Gate 2` (`y = 130`). *(Gate 1 and the southern strip are omitted so all remaining roads are 28 cm wide.)*
- **Gate 2 & Parallel Road Zone:**
  - **Gate 2 Road (`y = 130 cm`):** Straight West past `IDEA Lab` / `CS & DS` (North) and `New CSE Block` / `STEP` (South).
  - **Parallel Bottom Road (`y = 169 cm`):** Runs from `Krishna Hostel` (`x = 44`) past `New CSE Block` to the Front Spine (`x = 128`).
- **Graph Size:** **30 nodes** (3 gates, 10 road junctions, 17 buildings/grounds) and **88 directed edges** in `marga-darshi/data/campus_map.json`.

---

## Implementation Phases

| Phase | Scope | Status |
| :--- | :--- | :--- |
| **1. 6×6 ft Map & Navigation Graph** | `jnnce_6ftx6ft_map.jpg/.svg`, `campus_map.json`, `campus_facts.json`, `config.py` (`START_NODE=gate_2`, `USE_REAL_DISTANCE=True`, `FRONT_OBSTACLE_STOP_CM=12.0`) | Done |
| **2. Voice, LLM & Pi Bridge (No Arduino)** | Adaption AI (`.env`), Kannada/English TTS & STT (`imageio-ffmpeg`), `pi_motor_bridge.py --mock`, Flask UI (`index.html`) | Done |
| **3. Physical Thermocol & Road Build** | Tape `6 × 6 ft (183 × 183 cm)` boundary, lay `28 cm` roads, place labeled paper/thermocol blocks | Ready to build |
| **4. Arduino Firmware & Floor Calibration** | Flash `arduino/margadarshi/margadarshi.ino`, connect to Pi USB, tune `METER_MS` & `TURN_*_MS` (see `ARDUINO_FIRMWARE_GUIDE.md`) | Pending Arduino |
