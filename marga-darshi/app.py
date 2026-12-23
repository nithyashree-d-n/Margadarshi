"""Flask HTTPS server and REST API for Marga-Darshi."""

from __future__ import annotations

import argparse
import json
import os
import time
from typing import Any

from flask import Flask, Response, jsonify, render_template, request, send_from_directory, stream_with_context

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

    @app.get("/api/route")
    def api_route() -> Any:
        src = (request.args.get("from") or "").strip()
        dst = (request.args.get("to") or "").strip()
        if not src or not dst:
            return jsonify({"error": "Query params 'from' and 'to' are required."}), 400
        if src not in fsm.navigator.nodes:
            return jsonify({"error": f"Unknown 'from' node: '{src}'."}), 400
        if dst not in fsm.navigator.nodes:
            return jsonify({"error": f"Unknown 'to' node: '{dst}'."}), 400

        heading_raw = request.args.get("heading")
        if heading_raw is not None and heading_raw.strip() != "":
            try:
                hdg = float(heading_raw)
            except ValueError:
                return jsonify({"error": f"Invalid numeric 'heading': '{heading_raw}'."}), 400
        else:
            telemetry = fsm.driver.get_telemetry()
            hdg = float(telemetry.get("heading", config.START_HEADING_DEG))

        motion_raw = (request.args.get("motion") or "forward").strip().lower()
        if motion_raw not in {"forward", "backward"}:
            return jsonify({"error": f"Invalid 'motion': '{motion_raw}'. Use 'forward' or 'backward'."}), 400
        is_backward = motion_raw == "backward"

        try:
            route = fsm.navigator.build_route(
                start_node=src,
                target_node=dst,
                current_heading=hdg,
                allow_uturn=is_backward,
                motion=motion_raw,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(route.to_dict()), 200

    @app.post("/api/map/save")
    def api_map_save() -> Any:
        payload = request.get_json(silent=True) or {}
        nodes = payload.get("nodes")
        edges = payload.get("edges")
        if not isinstance(nodes, dict) or not nodes or not isinstance(edges, list):
            return jsonify({"error": "Payload must include non-empty 'nodes' dict and 'edges' list."}), 400
        for edge in edges:
            src, dst = edge.get("from"), edge.get("to")
            if src not in nodes or dst not in nodes:
                return jsonify({"error": f"Edge references unknown node: {src} -> {dst}"}), 400

        doc = {
            "campus": str(payload.get("campus") or "JNNCE, Navule, Shivamogga — Live Mapped"),
            "nodes": nodes,
            "edges": edges,
        }
        config.CAMPUS_MAP_PATH.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")

        facts = fsm._facts.copy()
        for nid, ndata in nodes.items():
            if nid not in facts:
                facts[nid] = f"{ndata.get('label', nid)} at JNNCE Shivamogga campus."
        config.CAMPUS_FACTS_PATH.write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")

        data = fsm.reload_map()
        return jsonify({"ok": True, "map": data})

    @app.get("/api/state")
    def api_state() -> Any:
        return jsonify(fsm.get_state(consume_alert=True))

    @app.post("/api/gps")
    def api_gps() -> Any:
        payload = request.get_json(silent=True) or {}
        if "lat" not in payload or "lon" not in payload:
            return jsonify({"error": "Missing lat/lon"}), 400
        try:
            lat = float(payload["lat"])
            lon = float(payload["lon"])
            acc = float(payload.get("accuracy_m", 10.0))
            spd = float(payload["speed_mps"]) if payload.get("speed_mps") is not None else None
            hdg = float(payload["heading_deg"]) if payload.get("heading_deg") is not None else None
            snap = payload.get("snap_enabled")
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid GPS numeric fields"}), 400

        state = fsm.update_gps(
            lat=lat,
            lon=lon,
            accuracy_m=acc,
            speed_mps=spd,
            heading_deg=hdg,
            snap_enabled=bool(snap) if snap is not None else None,
        )
        return jsonify(state)

    @app.get("/api/stream")
    def api_stream() -> Response:
        def _events():
            last_blob = ""
            last_beat = 0.0
            while True:
                st = fsm.get_state(consume_alert=True)
                blob = json.dumps(st, separators=(",", ":"))
                now = time.time()
                if blob != last_blob or (now - last_beat) >= 2.0 or st.get("alert_audio_url"):
                    last_blob = blob
                    last_beat = now
                    yield f"data: {blob}\n\n"
                time.sleep(0.45)

        return Response(
            stream_with_context(_events()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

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

    @app.post("/api/ping")
    def api_ping() -> Any:
        payload = request.get_json(silent=True) or {}
        node_id = payload.get("node_id")
        use_gps = bool(payload.get("use_gps", False))
        try:
            state = fsm.ping_to_location(
                node_id=str(node_id).strip() if node_id else None,
                use_gps=use_gps,
            )
            return jsonify(state)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/manual")
    def api_manual() -> Any:
        payload = request.get_json(silent=True) or {}
        direction = str(payload.get("direction", "")).strip().lower()
        if direction not in {"forward", "backward", "left", "right", "stop"}:
            return jsonify({"error": "Invalid direction. Use forward, backward, left, right, or stop."}), 400
        try:
            duration_ms = int(payload.get("duration_ms", 400))
            pwm = int(payload["pwm"]) if payload.get("pwm") is not None else None
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid numeric duration_ms or pwm."}), 400
        try:
            return jsonify(fsm.manual_control(direction=direction, duration_ms=duration_ms, pwm=pwm))
        except (ValueError, ConnectionError, OSError) as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/reset")
    def api_reset() -> Any:
        return jsonify(fsm.reset(navigate_home=True))

    @app.post("/api/stop")
    def api_stop() -> Any:
        return jsonify(fsm.reset(navigate_home=False))

    @app.get("/audio/<path:subpath>")
    def serve_audio(subpath: str) -> Any:
        return send_from_directory(str(config.AUDIO_DIR), subpath)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Marga-Darshi JNNCE Campus Guide Server")
    parser.add_argument("--mock-llm", action="store_true", help="Run with 0-token mock LLM mode")
    parser.add_argument(
        "--driver",
        choices=["sim", "ssh-gpio", "gpio"],
        help="Simulation, laptop SSH to Pi, or direct GPIO on a modern Pi",
    )
    parser.add_argument("--pi-ssh", default=config.PI_SSH, help="Pi SSH user@host")
    parser.add_argument("--live-gpio", action="store_true", help="Enable physical outputs over SSH")
    parser.add_argument("--skip-audio-cache", action="store_true", help="Skip startup voice downloads")
    parser.add_argument(
        "--start-node",
        default=None,
        help="Initial robot node ID (e.g. gate_2, new_cse_block, idea_lab)",
    )
    parser.add_argument(
        "--start-heading",
        type=float,
        default=None,
        help="Initial robot compass heading in degrees (0=N, 90=E, 180=S, 270=W)",
    )
    parser.add_argument(
        "--real-road",
        action="store_true",
        help="Use actual campus_map.json edge distances (m) instead of 1m demo floor edges",
    )
    parser.add_argument(
        "--distance-scale",
        type=float,
        default=None,
        help="Scale multiplier for --real-road (default: 1.0 = 1:1 real meters)",
    )
    parser.add_argument("--no-ssl", action="store_true", help="Run plain HTTP instead of adhoc HTTPS")
    parser.add_argument("--port", type=int, default=config.SERVER_PORT, help="Server port")
    args = parser.parse_args()

    if (args.driver or config.DRIVER_MODE) == "ssh-gpio":
        config.SERVER_HOST = os.getenv("HOST", "127.0.0.1")
        config.PI_SSH = args.pi_ssh
        config.PI_SSH_LIVE = args.live_gpio
    elif args.live_gpio:
        parser.error("--live-gpio requires --driver ssh-gpio")
    if args.start_node:
        config.START_NODE = args.start_node.strip()
    if args.start_heading is not None:
        config.START_HEADING_DEG = (round(args.start_heading / 90.0) * 90.0) % 360.0
    if args.real_road:
        config.USE_REAL_DISTANCE = True
        config.GPIO_REAL_DISTANCE = True
    if args.distance_scale is not None:
        config.DISTANCE_SCALE = args.distance_scale

    if not args.skip_audio_cache:
        ensure_cache(overwrite=False)
    app = create_app(
        mock_llm=True if args.mock_llm else None,
        driver_mode=args.driver,
    )
    ssl_ctx = None if args.no_ssl else "adhoc"
    fsm: MargaDarshiFSM = app.config["FSM"]
    try:
        if ssl_ctx is None:
            app.run(host=config.SERVER_HOST, port=args.port, threaded=True)
        else:
            import ssl
            from werkzeug.serving import ThreadedWSGIServer, generate_adhoc_ssl_context

            ctx = generate_adhoc_ssl_context()

            class NonBlockingSSLServer(ThreadedWSGIServer):
                """Run TLS handshake per worker thread with a timeout so idle browser sockets cannot stall accept()."""

                def __init__(self, *s_args: Any, **s_kwargs: Any) -> None:
                    super().__init__(*s_args, **s_kwargs)
                    self.socket = ctx.wrap_socket(
                        self.socket,
                        server_side=True,
                        do_handshake_on_connect=False,
                    )
                    self.ssl_context = ctx

                def process_request_thread(self, request: Any, client_address: Any) -> None:
                    try:
                        request.settimeout(5.0)
                        request.do_handshake()
                        request.settimeout(None)
                    except (OSError, ssl.SSLError):
                        self.shutdown_request(request)
                        return
                    super().process_request_thread(request, client_address)

            server = NonBlockingSSLServer(config.SERVER_HOST, args.port, app)
            scheme = "https"
            print(f" * Serving Flask app '{app.name}' (non-blocking TLS)")
            print(f" * Running on all addresses ({config.SERVER_HOST})")
            if config.SERVER_HOST == "0.0.0.0":
                print(f" * Running on {scheme}://127.0.0.1:{args.port}")
            print(f" * Press CTRL+C to quit")
            try:
                server.serve_forever()
            finally:
                server.server_close()
    finally:
        fsm.shutdown()


if __name__ == "__main__":
    main()
