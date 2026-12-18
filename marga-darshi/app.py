"""Flask HTTPS server and REST API for Marga-Darshi."""

from __future__ import annotations

import argparse
from typing import Any

from flask import Flask, jsonify, render_template, request, send_from_directory

import config
from audio.generate_cache import ensure_cache
from audio.stt_wrapper import transcribe_audio_bytes
from core.brain import CampusBrain
from core.navigator import CampusNavigator
from main import MargaDarshiFSM


def create_app(
    mock_llm: bool | None = None,
    driver_mode: str | None = None,
    enable_tts: bool = True,
    arrival_dwell_s: float = config.ARRIVAL_DWELL_S,
) -> Flask:
    """Application factory for Marga-Darshi Flask server."""
    app = Flask(__name__, template_folder=str(config.TEMPLATES_DIR))

    nav = CampusNavigator()
    brain = CampusBrain(navigator=nav, mock_llm=mock_llm)
    fsm = MargaDarshiFSM(
        driver_mode=driver_mode,
        navigator=nav,
        brain=brain,
        arrival_dwell_s=arrival_dwell_s,
        enable_tts=enable_tts,
    )
    app.config["FSM"] = fsm

    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/api/map")
    def api_map() -> Any:
        return jsonify(fsm.get_map_data())

    @app.get("/api/state")
    def api_state() -> Any:
        return jsonify(fsm.get_state(consume_alert=True))

    @app.post("/api/talk")
    def api_talk() -> Any:
        user_text = ""

        if "audio" in request.files:
            audio_file = request.files["audio"]
            raw_bytes = audio_file.read()
            transcript, err = transcribe_audio_bytes(
                audio_bytes=raw_bytes,
                filename=audio_file.filename or "recording.webm",
            )
            if err:
                return jsonify({"error": err, "audio_url": "/audio/cache/unsafe.mp3"}), 400
            user_text = transcript
        else:
            payload = request.get_json(silent=True) or {}
            user_text = str(payload.get("text") or request.form.get("text") or "").strip()

        if not user_text:
            return jsonify({"error": "No speech or text provided."}), 400

        result = fsm.handle_talk(user_text)
        return jsonify(result)

    @app.post("/api/sim/obstacle")
    def api_sim_obstacle() -> Any:
        payload = request.get_json(silent=True) or {}
        if "active" in payload:
            active = bool(payload["active"])
        else:
            active = not fsm.get_state()["obstacle_active"]
        return jsonify(fsm.set_obstacle(active))

    @app.post("/api/sim/user_far")
    def api_sim_user_far() -> Any:
        payload = request.get_json(silent=True) or {}
        if "active" in payload:
            active = bool(payload["active"])
        else:
            active = not fsm.get_state()["user_far_active"]
        return jsonify(fsm.set_user_far(active))

    @app.post("/api/reset")
    def api_reset() -> Any:
        return jsonify(fsm.reset())

    @app.post("/api/stop")
    def api_stop() -> Any:
        return jsonify(fsm.reset())

    @app.get("/audio/<path:subpath>")
    def serve_audio(subpath: str) -> Any:
        return send_from_directory(str(config.AUDIO_DIR), subpath)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Marga-Darshi JNNCE Campus Guide Server")
    parser.add_argument("--mock-llm", action="store_true", help="Run with 0-token mock LLM mode")
    parser.add_argument(
        "--driver",
        choices=["sim", "arduino"],
        default=None,
        help="Select HAL driver (sim or arduino)",
    )
    parser.add_argument("--no-ssl", action="store_true", help="Run plain HTTP instead of adhoc HTTPS")
    parser.add_argument("--port", type=int, default=config.SERVER_PORT, help="Server port")
    args = parser.parse_args()

    ensure_cache(overwrite=False)
    app = create_app(
        mock_llm=True if args.mock_llm else None,
        driver_mode=args.driver,
    )
    ssl_ctx = None if args.no_ssl else "adhoc"
    fsm: MargaDarshiFSM = app.config["FSM"]
    try:
        app.run(host=config.SERVER_HOST, port=args.port, ssl_context=ssl_ctx, threaded=True)
    finally:
        fsm.shutdown()


if __name__ == "__main__":
    main()
