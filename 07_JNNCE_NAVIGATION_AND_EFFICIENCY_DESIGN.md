# 07 — JNNCE Shivamogga Navigation & Efficiency Design: Marga-Darshi

> **Target Area:** Jawaharlal Nehru New College of Engineering (JNNCE), Navule, Shivamogga (55-acre campus)  
> **Status:** Design Approved — Implementation Started (Folder structure & `.venv` initialized)

---

## 1. How Navigation Is Connected (JNNCE Campus Graph)

To make Marga-Darshi genuinely useful for JNNCE visitors (parents, new students, event guests) while keeping the demo crisp in 3 minutes, we model the **core JNNCE academic & visitor spine** as a **bidirectional weighted graph** in `data/campus_map.json`.

### A. JNNCE Node & Alias Map (6 Core Landmarks)

| Node ID | JNNCE Landmark | Kannada / Kanglish / English Aliases (for `brain.py` & Offline Fallback) | Map `(x, y)` |
| :--- | :--- | :--- | :---: |
| `main_gate` | **JNNCE Main Gate** | `"main gate"`, `"entrance"`, `"gate"`, `"ಮುಖ್ಯ ದ್ವಾರ"`, `"ಗೇಟ್"` | `(50, 90)` |
| `admin_block` | **Administrative Block** | `"admin"`, `"administrative block"`, `"principal office"`, `"office"`, `"ಅಡ್ಮಿನ್ ಬ್ಲಾಕ್"` | `(50, 62)` |
| `library` | **Library & Info Center** | `"library"`, `"reading hall"`, `"books"`, `"ಗ್ರಂಥಾಲಯ"`, `"ಲೈಬ್ರರಿ"` | `(18, 45)` |
| `cse_block` | **CSE Department Block** | `"cse"`, `"cs"`, `"computer science"`, `"cse lab"`, `"ಸಿಎಸ್ಇ"`, `"ಕಂಪ್ಯೂಟರ್ ಸೈನ್ಸ್"` | `(82, 45)` |
| `ece_block` | **ECE / ISE Block** | `"ece"`, `"ise"`, `"electronics"`, `"ಈಸಿಇ"`, `"ಐಎಸ್ಇ"` | `(82, 20)` |
| `auditorium` | **Hi-Tech Auditorium** | `"auditorium"`, `"hi-tech auditorium"`, `"seminar hall"`, `"ಸಭಾಂಗಣ"`, `"ಆಡಿಟೋರಿಯಂ"` | `(50, 15)` |

*(Note: Exact inter-block distances in `campus_map.json` are configurable parameters—you can plug in paced/Google-Maps distances for JNNCE Navule in 2 minutes without touching any Python code.)*

### B. Connecting Nodes, Paths & 2D Simulation

```text
                [auditorium] (50,15)
                   /        \
           35m    /          \   30m
                 /            \
  [library] (18,45)         [ece_block] (82,20)
         \                    /
      40m \                  / 25m
           \                /
        [admin_block] (50,62) ──── 45m ──── [cse_block] (82,45)
                |
                | 60m
                |
          [main_gate] (50,90)
```

1. **Voice $\rightarrow$ Canonical Node:** User says *"JNNCE CSE block ellide?"* $\rightarrow$ `brain.py` resolves `"CSE Department Block"` $\rightarrow$ `target_node = "cse_block"`.
2. **Graph Solver (`navigator.py` — Dijkstra):** Computes the shortest weighted path (e.g., `main_gate -> admin_block -> cse_block`, total `105 m`).
3. **Heading & Turn Generator:** Using `current_heading` (`0°=N, 90°=E, 180°=S, 270°=W`) and edge bearings, generates:
   - **Verbal Kannada/English directions** using real JNNCE distances (*"Walk 60 meters straight to Administrative Block, then turn right for 45 meters to CSE Block"*).
   - **Drive Segments** for `hal/sim_driver.py` (`--driver sim`) or `hal/arduino_driver.py` (`--driver arduino`).
4. **Demo Time-Scaling (`SIM_SPEED_MULTIPLIER` & `DEMO_EDGE_METERS`):**
   - Real JNNCE walks (e.g., `105 m`) take ~90 seconds in real life—too long for a 3-minute judge demo.
   - We separate **`distance_m`** (used for realistic directions & hotspot math) from **`sim_duration_s`** (clamped to `2.5–4.0s` per edge in `config.py` for `sim_driver.py`) and **`DEMO_EDGE_METERS` / `METER_MS` / `TURN_*_MS`** (calibrated physical Arduino floor timing in `config.py` for `arduino_driver.py`), so both the 2D map and physical robot complete an escort smoothly while displaying real JNNCE distances!

---

## 2. Smart Engineer Check: BFS vs. Dijkstra

In our earlier draft we mentioned `BFS`, which assumes every edge has equal cost.
- **Why switch to Dijkstra?** At JNNCE, `main_gate -> admin_block` (`60 m`) is much longer than `ece_block -> auditorium` (`30 m`). Unweighted BFS only counts *hops*, which can choose a longer physical route.
- **Cost:** Python's `heapq` Dijkstra is ~15 lines of code, `< 1 ms` runtime, and `₹0` extra cost. **Verdict: Upgrade `navigator.py` to Dijkstra.**

---

## 3. How We Ensure Efficiency Across 5 Key Parameters

To prove to judges that Marga-Darshi is engineered for real-world efficiency (not just a toy script), we track and enforce five measurable parameters:

| Efficiency Pillar | Parameter / Metric | Target | How We Enforce It in Code (Zero-Cost) |
| :--- | :--- | :--- | :--- |
| **1. Routing Efficiency** | Shortest Path + Turn Overhead | `< 1 ms` solve, minimal turns | • **Dijkstra** over `distance_m` in `navigator.py`.<br>• Track `current_heading` so the bot never announces redundant U-turns. |
| **2. Voice & AI Latency + Zero Token Runout** | Time from Mic Stop $\rightarrow$ Audio Start & Token Spend | `< 2.5 s` (cloud) / `< 50 ms` (local/cached); **0 risk of quota exhaustion** | • Play `thinking.mp3` immediately (`< 50 ms`) after upload.<br>• **Local-First Fast-Path:** Known JNNCE destinations, Yes/No confirmations, and PII blocks are resolved **locally with 0 LLM tokens** (`< 5 ms`).<br>• **In-Memory Query Cache + `--mock-llm` Dev Mode:** Testing & repeated demo queries burn **0 tokens**.<br>• **Single-call JSON** only for ambiguous queries, capped at `max_tokens=120` + `4.0s` timeout. |
| **3. Escort & Safety Efficiency** | Reaction Time + Anti-Jitter | `< 100 ms` halt, zero alert spam | • **Hysteresis:** Stop at `< 35 cm`, resume only at `>= 45 cm` (prevents flicker).<br>• **Audio Rate-Limit:** Never replay `obstacle.mp3` / `wait_check.mp3` more than once every `4.0s`.<br>• **Adaptive Pacing:** `220 PWM` (`< 40 cm`), `175 PWM` (`40–120 cm`), `0 PWM` (`> 150 cm` for `2.5s`). |
| **4. Hotspot Demand Efficiency** | Deadhead Distance vs. Demand Coverage | High-demand placement with minimal empty travel | • `Score(n) = BasePriority + TimeBoost + (2 * RecentRequests) - (0.5 * DistanceFromCurrent)`.<br>• JNNCE Peak Windows: `Main_Gate` & `Admin_Block` (`8:30–10:30 AM`), `Library` (`12:30–2:30 PM`), `Auditorium` (`3:00–5:00 PM`).<br>• Distance penalty `(-0.5 * m)` stops the bot from crossing the whole 55-acre campus for a tiny score gain. |
| **5. Edge Compute & Storage Efficiency** | Pi CPU, RAM & SD Card Hygiene | `< 40%` CPU, `< 250 MB` RAM, zero SD bloat | • Lightweight `500 ms` HTTP JSON polling (no heavy WebSocket daemons).<br>• **Auto-cleanup:** Delete temporary user WAV/MP3 files older than `5 minutes` so the lab Pi's SD card never fills up.<br>• Pre-cache static Kannada MP3s once at setup. |

---

## 4. Live "Efficiency Dashboard" on the UI (Bonus Judge Feature)

On the phone/laptop web UI, we can show a compact **"Efficiency Metrics"** strip updated live from `/api/state`:
- **Last AI Latency:** e.g., `1.18 s (Adaption AI)` or `0.01 s (Offline Fallback)`
- **Path Efficiency:** e.g., `105 m (Shortest of 2 routes)`
- **Escort Mode:** `Arduino Drive (175 PWM)` / `Cruise (175 PWM)` / `Brisk (220 PWM)` / `Halted (Obstacle)`
- **Hotspot Winner:** e.g., `admin_block (Score: 13.0)`

This turns invisible software engineering into visible, verifiable proof for judges—at **zero extra cost**.
