"""Central configuration for Marga-Darshi."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Base directories
BASE_DIR: Path = Path(__file__).resolve().parent
DATA_DIR: Path = BASE_DIR / "data"
AUDIO_DIR: Path = BASE_DIR / "audio"
AUDIO_CACHE_DIR: Path = AUDIO_DIR / "cache"
AUDIO_TMP_DIR: Path = AUDIO_DIR / "tmp"
TEMPLATES_DIR: Path = BASE_DIR / "templates"

# Load .env from marga-darshi/.env if present
load_dotenv(BASE_DIR / ".env")

# Data file paths
CAMPUS_MAP_PATH: Path = DATA_DIR / "campus_map.json"
CAMPUS_FACTS_PATH: Path = DATA_DIR / "campus_facts.json"
DEMAND_LOG_PATH: Path = DATA_DIR / "demand_log.json"

# LLM / Adaption AI settings
ADAPTION_API_KEY: str = os.getenv("ADAPTION_API_KEY", "")
MOCK_LLM: bool = os.getenv("MOCK_LLM", "false").strip().lower() in {"1", "true", "yes"}
LLM_PRIMARY_MODEL: str = "deepseek-v4-flash"
LLM_FALLBACK_MODEL: str = "gemma-4-26b-a4b-it"
LLM_TIMEOUT_S: float = 4.0
LLM_MAX_TOKENS: int = 120
REPLY_MAX_WORDS: int = 20

# Audio / TTS / STT settings
TTS_VOICE: str = "kn-IN-SapnaNeural"
STT_LANGUAGE: str = "kn-IN"
AUDIO_TMP_MAX_AGE_S: int = 300  # 5 minutes SD card hygiene cleanup
ALERT_AUDIO_COOLDOWN_S: float = 4.0  # Rate-limit obstacle / wait_check audio

# Navigation & 2D Simulation settings
MAP_WIDTH_CM: float = float(os.getenv("MAP_WIDTH_CM", "300.0"))
MAP_HEIGHT_CM: float = float(os.getenv("MAP_HEIGHT_CM", "300.0"))
MAP_WIDTH_M: float = MAP_WIDTH_CM / 100.0
MAP_HEIGHT_M: float = MAP_HEIGHT_CM / 100.0
ROAD_WIDTH_CM: float = float(os.getenv("ROAD_WIDTH_CM", "30.0"))
START_NODE: str = os.getenv("START_NODE", "gate_2").strip()  # Initial spawn/reset node only (bot stays at drop-off node until pinged)
START_HEADING_DEG: float = float(os.getenv("START_HEADING_DEG", "270.0"))  # 0=N, 90=E, 180=S, 270=W
CARDINAL_TURN_STEP_DEG: float = 90.0  # Exact perpendicular turn increment (0, +-90, 180)
WALK_SPEED_MPS: float = 1.2
SIM_EDGE_MIN_DURATION_S: float = 2.5
SIM_EDGE_MAX_DURATION_S: float = 4.0
SIM_TICK_INTERVAL_S: float = 0.1
ARRIVAL_DWELL_S: float = 3.0

# Laptop SSH transport and floor calibration
DRIVER_MODE: str = os.getenv("DRIVER_MODE", "sim").strip().lower()
PI_SSH = os.getenv("PI_SSH", "pi@raspberrypi.local")
PI_SSH_LIVE = False
# Direct GPIO / SSH-GPIO distance & turn calibration (defaults to real campus_map.json meters)
GPIO_REAL_DISTANCE: bool = os.getenv("GPIO_REAL_DISTANCE", "true").strip().lower() in {"1", "true", "yes"}
DEMO_EDGE_METERS: float = 1.0  # Physical demo floor distance per graph edge when real_distance=False
USE_REAL_DISTANCE: bool = os.getenv("USE_REAL_DISTANCE", "true").strip().lower() in {"1", "true", "yes"}
DISTANCE_SCALE: float = float(os.getenv("DISTANCE_SCALE", "1.0"))  # Scale factor when real distance is enabled
METER_MS: int = 2000           # Calibrated ms for 1 meter forward at PWM_CRUISE
TURN_PWM: int = 190            # Motor PWM used for autonomous pivot turns
TURN_BRAKE_MS: int = 60        # Active L298N short-brake pulse (ms) after each turn/stop for crisp corners
PRE_TURN_SETTLE_S: float = 0.08  # Brief dead-stop pause before starting a pivot turn
TURN_SETTLE_S: float = 0.15    # Pause after active-braking a turn so chassis inertia settles before driving forward
TURN_LEFT_90_MS: int = 550     # Calibrated ms for 90-deg left spin
TURN_RIGHT_90_MS: int = 550    # Calibrated ms for 90-deg right spin
TURN_180_MS: int = 1100        # Calibrated ms for 180-deg u-turn


def compute_forward_ms(distance_m: float, *, real_distance: bool | None = None) -> int:
    """Return forward drive duration in ms for either real-road or demo-floor mode."""
    if real_distance is None:
        real_distance = USE_REAL_DISTANCE
    meters = max(0.1, float(distance_m)) * DISTANCE_SCALE if real_distance else DEMO_EDGE_METERS
    return max(200, int(meters * METER_MS))

# HAL Sensor & Motor PWM settings (0.75 x 0.5 ft = 22.9 x 15.2 cm robot in 300 x 300 cm floor prototype, ~30 cm roads)
FRONT_OBSTACLE_STOP_CM: float = 12.0
FRONT_OBSTACLE_RESUME_CM: float = 18.0
REAR_USER_FAR_CM: float = 150.0
REAR_USER_FAR_GRACE_S: float = 2.5
REAR_USER_CLOSE_CM: float = 40.0
REAR_USER_CRUISE_CM: float = 120.0

PWM_STOP: int = 0
PWM_CRUISE: int = 175
PWM_BRISK: int = 220

# Hotspot Scoring Weights:
# Score(n) = BasePriority + TimeBoost + (REQUEST_WEIGHT * RecentRequests) - (DISTANCE_PENALTY * DistanceMeters)
HOTSPOT_TIME_BOOST: float = 5.0
HOTSPOT_REQUEST_WEIGHT: float = 2.0
HOTSPOT_DISTANCE_PENALTY: float = 0.5

# Flask server settings
SERVER_HOST: str = os.getenv("HOST", "0.0.0.0")
SERVER_PORT: int = int(os.getenv("PORT", "5000"))
