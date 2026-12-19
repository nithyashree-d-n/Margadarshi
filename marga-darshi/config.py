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
START_NODE: str = os.getenv("START_NODE", "gate_2").strip()
START_HEADING_DEG: float = float(os.getenv("START_HEADING_DEG", "270.0"))  # 0=N, 90=E, 180=S, 270=W
WALK_SPEED_MPS: float = 1.2
SIM_EDGE_MIN_DURATION_S: float = 2.5
SIM_EDGE_MAX_DURATION_S: float = 4.0
SIM_TICK_INTERVAL_S: float = 0.1
ARRIVAL_DWELL_S: float = 3.0

# In-transit Visitor Info Offer Decision Loop thresholds (seconds)
INFO_OFFER_MIN_JOURNEY_S: float = 5.0   # Below this, skip offering info (journey too short)
INFO_BRIEF_MAX_JOURNEY_S: float = 9.0   # Between min and this -> brief; >= this -> detailed

# HAL Driver, Arduino Serial & Floor Calibration settings
DRIVER_MODE: str = os.getenv("DRIVER_MODE", "sim").strip().lower()  # "sim", "gpio", "arduino", or "remote"
PI_BRIDGE_URL: str = os.getenv("PI_BRIDGE_URL", "http://10.232.62.230:5001").strip()
SERIAL_PORT: str = os.getenv("SERIAL_PORT", "").strip()  # Empty = auto-detect /dev/ttyACM0 or /dev/ttyUSB0
SERIAL_BAUD: int = 115200
# Direct GPIO requires explicit opt-in to full-length open-loop moves.
GPIO_REAL_DISTANCE = False
DEMO_EDGE_METERS: float = 1.0  # Physical demo floor distance per graph edge
USE_REAL_DISTANCE: bool = os.getenv("USE_REAL_DISTANCE", "true").strip().lower() in {"1", "true", "yes"}
DISTANCE_SCALE: float = float(os.getenv("DISTANCE_SCALE", "1.0"))  # Scale factor when USE_REAL_DISTANCE=True
METER_MS: int = 2000           # Calibrated ms for 1 meter forward at PWM_CRUISE
TURN_LEFT_90_MS: int = 550     # Calibrated ms for 90-deg left spin
TURN_RIGHT_90_MS: int = 550    # Calibrated ms for 90-deg right spin
TURN_180_MS: int = 1100        # Calibrated ms for 180-deg u-turn


def compute_forward_ms(distance_m: float, *, real_distance: bool | None = None) -> int:
    """Return forward drive duration in ms for either real-road or demo-floor mode."""
    if real_distance is None:
        real_distance = USE_REAL_DISTANCE
    meters = max(0.1, float(distance_m)) * DISTANCE_SCALE if real_distance else DEMO_EDGE_METERS
    return max(200, int(meters * METER_MS))

# HAL Sensor & Motor PWM settings (0.75 x 0.5 ft = 22.9 x 15.2 cm robot in 28 cm roads)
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
