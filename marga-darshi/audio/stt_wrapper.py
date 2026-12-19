"""Browser audio conversion (ffmpeg -> 16kHz WAV) + Kannada STT wrapper."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path

import speech_recognition as sr

import config


def _resolve_ffmpeg_bin() -> str | None:
    """Locate ffmpeg on PATH or fall back to imageio-ffmpeg's bundled binary."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        return ffmpeg_bin
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _convert_to_wav(src_path: Path, wav_path: Path) -> str | None:
    """Convert uploaded browser audio (e.g. WebM/Opus) to 16 kHz mono WAV."""
    ffmpeg_bin = _resolve_ffmpeg_bin()
    if not ffmpeg_bin:
        return "ffmpeg is not installed on this host; use WAV or quick-text input."

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(src_path),
        "-ar",
        "16000",
        "-ac",
        "1",
        str(wav_path),
    ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=10,
        check=False,
    )
    if proc.returncode != 0 or not wav_path.exists():
        return "Audio conversion failed."
    return None


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    language: str = config.STT_LANGUAGE,
) -> tuple[str, str | None]:
    """Transcribe uploaded audio bytes to text using Google STT (kn-IN).

    Returns (transcript_text, error_message_or_none).
    """
    if not audio_bytes:
        return "", "Empty audio payload."

    config.AUDIO_TMP_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower() or ".webm"
    uid = uuid.uuid4().hex[:10]
    src_path = config.AUDIO_TMP_DIR / f"stt_{uid}{ext}"
    wav_path = config.AUDIO_TMP_DIR / f"stt_{uid}.wav"

    try:
        src_path.write_bytes(audio_bytes)
        if ext == ".wav":
            target_wav = src_path
        else:
            conv_err = _convert_to_wav(src_path, wav_path)
            if conv_err:
                return "", conv_err
            target_wav = wav_path

        recognizer = sr.Recognizer()
        with sr.AudioFile(str(target_wav)) as source:
            audio_data = recognizer.record(source)

        text = recognizer.recognize_google(audio_data, language=language)
        return text.strip(), None
    except sr.UnknownValueError:
        return "", "Could not understand speech clearly."
    except sr.RequestError as exc:
        return "", f"Speech recognition service unavailable: {exc}"
    except Exception as exc:
        return "", f"STT error: {exc}"
    finally:
        for p in (src_path, wav_path):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass
