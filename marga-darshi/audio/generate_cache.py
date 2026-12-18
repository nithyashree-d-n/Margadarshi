"""Pre-generate static Kannada MP3s in audio/cache/ for instant/offline playback."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly as `python audio/generate_cache.py`
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import config
from audio.tts_wrapper import synthesize_to_file

STATIC_PHRASES: dict[str, str] = {
    "greeting": "ನಮಸ್ಕಾರ! ನಾನು ಮಾರ್ಗದರ್ಶಿ. ಜೆಎನ್‌ಎನ್‌ಸಿಇ ಕ್ಯಾಂಪಸ್‌ನಲ್ಲಿ ನಿಮಗೆ ಎಲ್ಲಿಗೆ ಹೋಗಬೇಕು?",
    "thinking": "ಒಂದು ನಿಮಿಷ, ದಯವಿಟ್ಟು ನಿರೀಕ್ಷಿಸಿ.",
    "follow_me": "ಸರಿ, ದಯವಿಟ್ಟು ನನ್ನನ್ನು ಅನುಸರಿಸಿ.",
    "obstacle": "ಮುಂದೆ ಅಡೆತಡೆ ಇದೆ, ದಯವಿಟ್ಟು ಒಂದು ಕ್ಷಣ ನಿಲ್ಲಿ.",
    "wait_check": "ನೀವು ಸ್ವಲ್ಪ ದೂರದಲ್ಲಿದ್ದೀರಿ, ನಾನು ನಿಮಗಾಗಿ ಕಾಯುತ್ತಿದ್ದೇನೆ.",
    "arrived": "ನಾವು ನಿಮ್ಮ ಗಮ್ಯಸ್ಥಾನವನ್ನು ತಲುಪಿದ್ದೇವೆ. ಧನ್ಯವಾದಗಳು!",
    "unsafe": "ಕ್ಷಮಿಸಿ, ನಾನು ಆ ವಿನಂತಿಯನ್ನು ಪ್ರಕ್ರಿಯೆಗೊಳಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ.",
    "dest_main_gate": "ಮುಖ್ಯ ದ್ವಾರದ ಕಡೆಗೆ ನೇರವಾಗಿ ಹೋಗಿ.",
    "dest_admin_block": "ಆಡಳಿತ ವಿಭಾಗಕ್ಕೆ ನೇರವಾಗಿ ಮುಂದೆ ಹೋಗಿ.",
    "dest_library": "ಆಡಳಿತ ವಿಭಾಗದಿಂದ ಎಡಕ್ಕೆ ತಿರುಗಿ ಗ್ರಂಥಾಲಯಕ್ಕೆ ಹೋಗಿ.",
    "dest_cse_block": "ಆಡಳಿತ ವಿಭಾಗದಿಂದ ಬಲಕ್ಕೆ ತಿರುಗಿ ಸಿಎಸ್‌ಇ ವಿಭಾಗಕ್ಕೆ ಹೋಗಿ.",
    "dest_ece_block": "ಆಡಳಿತ ವಿಭಾಗದಿಂದ ಮುಂದೆ ಹೋಗಿ ಈಸಿಇ ವಿಭಾಗವನ್ನು ತಲುಪಿ.",
    "dest_auditorium": "ಆಡಳಿತ ವಿಭಾಗದಿಂದ ಈಸಿಇ ಮಾರ್ಗವಾಗಿ ಹೈ-ಟೆಕ್ ಸಭಾಂಗಣಕ್ಕೆ ಹೋಗಿ.",
}


def ensure_cache(overwrite: bool = False) -> dict[str, bool]:
    """Generate any missing static Kannada MP3s in audio/cache/."""
    config.AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    results: dict[str, bool] = {}

    for key, kannada_text in STATIC_PHRASES.items():
        out_path = config.AUDIO_CACHE_DIR / f"{key}.mp3"
        if out_path.exists() and out_path.stat().st_size > 0 and not overwrite:
            results[key] = True
            continue
        try:
            synthesize_to_file(text=kannada_text, output_path=out_path)
            results[key] = out_path.exists() and out_path.stat().st_size > 0
        except Exception as exc:
            print(f"[generate_cache] Failed '{key}': {exc}")
            results[key] = False

    return results


if __name__ == "__main__":
    status = ensure_cache(overwrite=False)
    ok_count = sum(1 for v in status.values() if v)
    print(f"Generated/verified {ok_count}/{len(status)} cached MP3s in {config.AUDIO_CACHE_DIR}")
