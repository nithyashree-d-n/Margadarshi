"""Edge-TTS Kannada wrapper with automatic temp file cleanup."""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

import edge_tts

import config


async def _save_tts_async(text: str, output_path: Path, voice: str) -> None:
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(output_path))


def synthesize_to_file(
    text: str,
    output_path: Path | str,
    voice: str = config.TTS_VOICE,
) -> Path:
    """Synchronously synthesize text to an MP3 file using edge-tts."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(_save_tts_async(text=text, output_path=dest, voice=voice))
    return dest


def cleanup_old_tmp(max_age_s: int = config.AUDIO_TMP_MAX_AGE_S) -> int:
    """Remove temporary audio files older than max_age_s seconds."""
    if not config.AUDIO_TMP_DIR.exists():
        return 0
    now = time.time()
    removed = 0
    for path in config.AUDIO_TMP_DIR.iterdir():
        if path.is_file() and path.suffix.lower() in {".mp3", ".wav", ".webm", ".ogg"}:
            try:
                if (now - path.stat().st_mtime) > max_age_s:
                    path.unlink()
                    removed += 1
            except OSError:
                pass
    return removed


def speak_dynamic(
    text: str,
    fallback_url: str = "/audio/cache/greeting.mp3",
    voice: str = config.TTS_VOICE,
) -> tuple[str, bool]:
    """Generate a temporary Kannada MP3 and return (audio_url, used_fallback)."""
    cleanup_old_tmp()
    config.AUDIO_TMP_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"tts_{uuid.uuid4().hex[:10]}.mp3"
    out_path = config.AUDIO_TMP_DIR / filename

    try:
        synthesize_to_file(text=text, output_path=out_path, voice=voice)
        if out_path.exists() and out_path.stat().st_size > 0:
            return f"/audio/tmp/{filename}", False
    except Exception:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass

    return fallback_url, True
