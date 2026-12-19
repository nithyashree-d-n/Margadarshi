"""Thread-safe Finite State Machine (FSM) Orchestrator for Marga-Darshi."""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from typing import Any

import config
from audio.tts_wrapper import speak_dynamic
from core.brain import CampusBrain
from core.geo import LiveGpsTracker
from core.hotspot import HotspotEngine
from core.navigator import CampusNavigator
from hal.base_driver import RobotDriver
from hal.sim_driver import SimRobotDriver


class MargaDarshiFSM:
    """Coordinates voice NLU, Dijkstra routing, HAL escort, and hotspot repositioning."""

    def __init__(
        self,
        driver: RobotDriver | None = None,
        driver_mode: str | None = None,
        navigator: CampusNavigator | None = None,
        brain: CampusBrain | None = None,
        hotspot: HotspotEngine | None = None,
        arrival_dwell_s: float = config.ARRIVAL_DWELL_S,
        enable_tts: bool = True,
    ) -> None:
        self.navigator = navigator or CampusNavigator()
        start_info = self.navigator.nodes[config.START_NODE]
        if driver is not None:
            self.driver: RobotDriver = driver
        else:
            mode = (driver_mode or config.DRIVER_MODE).strip().lower()
            if mode == "arduino":
                from hal.arduino_driver import ArduinoRobotDriver

                self.driver = ArduinoRobotDriver(
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=config.START_HEADING_DEG,
                )
            elif mode == "remote":
                from hal.remote_arduino_driver import RemoteArduinoDriver

                self.driver = RemoteArduinoDriver(
                    bridge_url=config.PI_BRIDGE_URL,
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=config.START_HEADING_DEG,
                )
            else:
                self.driver = SimRobotDriver(
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=config.START_HEADING_DEG,
                )
        self.brain = brain or CampusBrain(navigator=self.navigator)
        self.hotspot = hotspot or HotspotEngine(navigator=self.navigator)
        self.gps = LiveGpsTracker(self.navigator.nodes)
        self.arrival_dwell_s = float(arrival_dwell_s)
        self.enable_tts = enable_tts

        self._facts: dict[str, str] = self._load_facts()
        self._lock = threading.Lock()
        self._worker_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

        self._state: str = "IDLE"
        self._pending_destination: str | None = None
        self._awaiting_escort_confirm: bool = False
        self._active_path: list[str] = []
        self._hotspot_report: dict[str, Any] | None = None

        start_label = self.navigator.nodes.get(config.START_NODE, {}).get("label", config.START_NODE)
        self._last_ai_latency_ms: float = 0.0
        self._last_ai_source: str = "ready"
        self._last_path_summary: str = f"Ready at {start_label}"
        self._privacy_blocked_count: int = 0
        self._last_caption: str = "Namaskara! Tap Talk or choose a JNNCE block."

        self._pending_alert_audio: str | None = None
        self._last_alert_ts: dict[str, float] = {}
        self._logs: deque[str] = deque(maxlen=25)
        self._log(f"System initialized at {start_label}.")

    def _load_facts(self) -> dict[str, str]:
        if not config.CAMPUS_FACTS_PATH.exists():
            return {}
        with config.CAMPUS_FACTS_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self._logs.append(f"[{stamp}] {message}")

    def _tts(self, text: str, fallback_url: str) -> str:
        if not self.enable_tts:
            return fallback_url
        url, _ = speak_dynamic(text=text, fallback_url=fallback_url)
        return url

    def _queue_alert_audio(self, key: str, audio_url: str) -> None:
        now = time.monotonic()
        last = self._last_alert_ts.get(key, 0.0)
        if (now - last) >= config.ALERT_AUDIO_COOLDOWN_S:
            self._last_alert_ts[key] = now
            self._pending_alert_audio = audio_url

    def handle_talk(self, user_text: str) -> dict[str, Any]:
        """Process a visitor query (from STT or quick-text) and advance FSM."""
        telemetry = self.driver.get_telemetry()
        with self._lock:
            awaiting = self._awaiting_escort_confirm
            pending_dest = self._pending_destination

        nlu = self.brain.understand(
            user_text=user_text,
            current_node=telemetry["current_node"],
            current_heading=telemetry["heading"],
            awaiting_escort_confirm=awaiting,
        )

        intent = nlu["intent"]
        destination = nlu.get("destination")
        en_reply = nlu["english_reply"]
        kn_reply = nlu["kannada_reply"]
        privacy_blocked = bool(nlu.get("privacy_blocked", False))

        with self._lock:
            self._last_ai_latency_ms = float(nlu.get("latency_ms", 0.0))
            self._last_ai_source = str(nlu.get("source", "unknown"))
            if privacy_blocked:
                self._privacy_blocked_count += 1
                self._log(f"PRIVACY GUARDRAIL BLOCKED: '{user_text[:40]}'")

        audio_url = "/audio/cache/greeting.mp3"

        if intent == "ask_location" and destination:
            self.hotspot.record_request(destination)
            if destination == telemetry["current_node"]:
                with self._lock:
                    self._state = "IDLE"
                    self._pending_destination = None
                    self._awaiting_escort_confirm = False
                    self._active_path = []
                    self._last_caption = en_reply
                    self._log(f"Visitor already at {destination}.")
                audio_url = self._tts(kn_reply, "/audio/cache/arrived.mp3")
            else:
                route = self.navigator.build_route(
                    start_node=telemetry["current_node"],
                    target_node=destination,
                    current_heading=telemetry["heading"],
                )
                with self._lock:
                    self._state = "DIRECTIONS"
                    self._pending_destination = destination
                    self._awaiting_escort_confirm = True
                    self._active_path = route.path
                    self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"
                    self._last_caption = en_reply
                    self._log(f"Directions to {destination}: {round(route.total_distance_m, 2):g} m.")
                fallback = f"/audio/cache/dest_{destination}.mp3"
                audio_url = self._tts(kn_reply, fallback)

        elif intent == "confirm_escort" and pending_dest:
            with self._lock:
                self._awaiting_escort_confirm = False
                self._last_caption = "Follow me! Starting escort."
                self._log(f"Escort confirmed to {pending_dest}.")
            audio_url = "/audio/cache/follow_me.mp3"
            self._start_escort_worker(target_node=pending_dest)

        elif intent == "decline_escort":
            with self._lock:
                self._state = "IDLE"
                self._pending_destination = None
                self._awaiting_escort_confirm = False
                self._active_path = []
                self._last_caption = en_reply
                self._log("Visitor declined escort; returning to IDLE.")
            audio_url = self._tts(kn_reply, "/audio/cache/greeting.mp3")

        elif intent == "unsafe_or_unknown":
            with self._lock:
                if not awaiting:
                    self._state = "IDLE"
                self._last_caption = en_reply
                self._log(f"Handled unsafe/unknown query ({self._last_ai_source}).")
            audio_url = "/audio/cache/unsafe.mp3" if privacy_blocked else self._tts(
                kn_reply, "/audio/cache/unsafe.mp3"
            )

        else:
            with self._lock:
                self._last_caption = en_reply
                self._log(f"Reply ({intent}): {en_reply}")
            audio_url = self._tts(kn_reply, "/audio/cache/greeting.mp3")

        return {
            "user_text": user_text,
            "intent": intent,
            "destination": destination or pending_dest,
            "english_reply": en_reply,
            "kannada_reply": kn_reply,
            "audio_url": audio_url,
            "privacy_blocked": privacy_blocked,
            "state": self.get_state(),
        }

    def _start_escort_worker(self, target_node: str) -> None:
        with self._worker_lock:
            self._stop_existing_worker_locked()
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._run_escort_and_reposition,
                args=(target_node,),
                daemon=True,
                name="EscortWorker",
            )
            self._worker_thread.start()

    def _stop_existing_worker_locked(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._stop_event.set()
            self._worker_thread.join(timeout=0.5)
        self._worker_thread = None

    def _execute_route(self, route_segments: list[dict[str, Any]], phase_state: str) -> bool:
        for idx, seg in enumerate(route_segments):
            if self._stop_event.is_set():
                return False

            with self._lock:
                self._state = phase_state

            completed = self.driver.move_segment(seg, stop_event=self._stop_event)
            if not completed:
                return False

            arrived_node = seg["to"]
            # Speak/log in-transit fact at intermediate nodes during ESCORT
            is_intermediate = idx < len(route_segments) - 1
            if phase_state == "ESCORT" and is_intermediate and arrived_node in self._facts:
                fact = self._facts[arrived_node]
                with self._lock:
                    self._last_caption = fact
                    self._log(f"In-transit fact ({arrived_node}): {fact}")

        return True

    def _run_escort_and_reposition(self, target_node: str) -> None:
        telemetry = self.driver.get_telemetry()
        route = self.navigator.build_route(
            start_node=telemetry["current_node"],
            target_node=target_node,
            current_heading=telemetry["heading"],
        )

        with self._lock:
            self._state = "ESCORT"
            self._active_path = route.path
            self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"

        if not self._execute_route([s.to_dict() for s in route.segments], "ESCORT"):
            return

        # ARRIVAL
        with self._lock:
            self._state = "ARRIVAL"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._pending_alert_audio = "/audio/cache/arrived.mp3"
            label = self.navigator.nodes[target_node]["label"]
            self._last_caption = f"Arrived at {label}!"
            self._log(f"Arrived at {target_node}.")

        # Dwell at destination before hotspot repositioning (interruptible by Reset)
        if self._stop_event.wait(timeout=self.arrival_dwell_s):
            return

        # HOTSPOT SCORING & REPOSITION
        report = self.hotspot.score_all(current_node=target_node)
        winner = report["winner"]
        with self._lock:
            self._hotspot_report = report
            self._log(f"Hotspot winner: {winner} (Score: {report['winner_score']})")

        if winner != target_node:
            cur_tel = self.driver.get_telemetry()
            repo_route = self.navigator.build_route(
                start_node=cur_tel["current_node"],
                target_node=winner,
                current_heading=cur_tel["heading"],
            )
            with self._lock:
                self._state = "REPOSITION"
                self._active_path = repo_route.path
                self._last_caption = f"Repositioning to hotspot: {report['winner_label']}."
            if not self._execute_route([s.to_dict() for s in repo_route.segments], "REPOSITION"):
                return

        with self._lock:
            self._state = "IDLE"
            self._active_path = []
            self._last_caption = f"Ready at {self.navigator.nodes[winner]['label']}."
            self._log(f"FSM returned to IDLE at {winner}.")

    def set_obstacle(self, active: bool) -> dict[str, Any]:
        """Toggle manual/simulated front obstacle halt."""
        self.driver.set_obstacle(active)
        with self._lock:
            if active:
                self._log("OBSTACLE: Front obstacle flagged — Motors halted.")
                self._queue_alert_audio("obstacle", "/audio/cache/obstacle.mp3")
            else:
                self._log("OBSTACLE: Obstacle cleared — Resuming.")
        return self.get_state()

    def set_user_far(self, active: bool) -> dict[str, Any]:
        """Toggle simulated rear visitor pacing alert (>150 cm)."""
        self.driver.set_user_far(active)
        with self._lock:
            if active:
                self._log("SIM: Visitor too far (>150 cm) — Waiting.")
                self._queue_alert_audio("user_far", "/audio/cache/wait_check.mp3")
            else:
                self._log("SIM: Visitor back in range — Resuming.")
        return self.get_state()

    def manual_control(
        self,
        direction: str,
        duration_ms: int = 400,
        pwm: int | None = None,
    ) -> dict[str, Any]:
        """Handle manual remote-control movement (overrides active autonomous escort)."""
        dir_clean = direction.strip().lower()
        if dir_clean not in {"forward", "backward", "left", "right", "stop"}:
            raise ValueError(f"Invalid direction: {direction}")

        with self._worker_lock:
            self._stop_existing_worker_locked()

        self.driver.manual_drive(dir_clean, duration_ms=duration_ms, pwm=pwm)
        with self._lock:
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._active_path = []
            if dir_clean == "stop":
                self._state = "IDLE"
                self._last_caption = "Manual stop."
                self._log("MANUAL: Robot stopped.")
            else:
                self._state = "MANUAL"
                self._last_caption = f"Manual remote: {dir_clean.title()}."
                self._log(f"MANUAL: {dir_clean.title()} ({duration_ms} ms).")
        return self.get_state()

    def reset(self) -> dict[str, Any]:
        """Cancel any active escort/reposition thread and reset to START_NODE."""
        with self._worker_lock:
            self._stop_existing_worker_locked()

        self.driver.set_obstacle(False)
        self.driver.set_user_far(False)
        start_info = self.navigator.nodes[config.START_NODE]
        start_label = start_info.get("label", config.START_NODE)
        self.driver.set_position(
            node_id=config.START_NODE,
            x=float(start_info["x"]),
            y=float(start_info["y"]),
            heading=config.START_HEADING_DEG,
        )
        self.hotspot.reset_demand()

        with self._lock:
            self._state = "IDLE"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._active_path = []
            self._hotspot_report = None
            self._pending_alert_audio = None
            self._last_alert_ts.clear()
            self._last_path_summary = f"Ready at {start_label}"
            self._last_caption = f"System reset. Ready at {start_label}."
            self._log(f"System reset to IDLE at {start_label}.")

        return self.get_state()

    def get_state(self, consume_alert: bool = False) -> dict[str, Any]:
        """Return full live state snapshot for /api/state polling."""
        telemetry = self.driver.get_telemetry()
        with self._lock:
            effective_state = self._state
            if effective_state in {"ESCORT", "REPOSITION"} and (
                telemetry["obstacle_active"] or telemetry["user_far_active"]
            ):
                effective_state = "PAUSED_ALERT"

            alert_url = self._pending_alert_audio
            if consume_alert:
                self._pending_alert_audio = None

            return {
                "state": effective_state,
                "current_node": telemetry["current_node"],
                "target_node": telemetry["target_node"],
                "pending_destination": self._pending_destination,
                "awaiting_escort_confirm": self._awaiting_escort_confirm,
                "x": telemetry["x"],
                "y": telemetry["y"],
                "heading": telemetry["heading"],
                "progress": telemetry["segment_progress"],
                "front_cm": telemetry["front_cm"],
                "rear_cm": telemetry["rear_cm"],
                "motor_pwm": telemetry["motor_pwm"],
                "escort_mode": telemetry["escort_mode"],
                "obstacle_active": telemetry["obstacle_active"],
                "user_far_active": telemetry["user_far_active"],
                "active_path": list(self._active_path),
                "alert_audio_url": alert_url,
                "hotspot_scores": self._hotspot_report,
                "last_ai_latency_ms": self._last_ai_latency_ms,
                "last_ai_source": self._last_ai_source,
                "last_path_summary": self._last_path_summary,
                "privacy_blocked_count": self._privacy_blocked_count,
                "caption": self._last_caption,
                "log_line": self._logs[-1] if self._logs else "",
                "logs": list(self._logs),
                **self.gps.snapshot(),
            }

    def update_gps(
        self,
        lat: float,
        lon: float,
        accuracy_m: float = 10.0,
        speed_mps: float | None = None,
        heading_deg: float | None = None,
        snap_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Ingest live phone GPS fix and optionally snap IDLE robot position."""
        snap = self.gps.update(
            lat=lat,
            lon=lon,
            accuracy_m=accuracy_m,
            speed_mps=speed_mps,
            heading_deg=heading_deg,
            snap_enabled=snap_enabled,
        )
        nearest = snap.get("gps_nearest_node")
        dist = snap.get("gps_nearest_dist_m")
        if (
            snap.get("gps_snap_enabled")
            and nearest
            and dist is not None
            and dist <= 8.0
            and self._state in {"IDLE", "DIRECTIONS", "ARRIVED"}
        ):
            node_info = self.navigator.nodes.get(nearest)
            if node_info:
                self.driver.set_position(
                    nearest,
                    float(node_info["x"]),
                    float(node_info["y"]),
                    config.START_HEADING_DEG,
                )
        return self.get_state()

    def reload_map(self) -> dict[str, Any]:
        """Hot-reload campus_map.json, campus_facts.json, and GPS bounds."""
        self.navigator.reload()
        self.brain.refresh_aliases()
        self._facts = self._load_facts()
        self.gps.refresh_nodes(self.navigator.nodes)
        self._log(f"Map reloaded ({len(self.navigator.nodes)} nodes).")
        return self.get_map_data()

    def get_map_data(self) -> dict[str, Any]:
        """Return static JNNCE nodes and edges for SVG map rendering."""
        edges = []
        for src, items in self.navigator.adj.items():
            for item in items:
                edges.append(
                    {
                        "from": src,
                        "to": item["to"],
                        "distance_m": item["distance_m"],
                        "heading": item["heading"],
                    }
                )
        return {
            "nodes": self.navigator.nodes,
            "edges": edges,
        }

    def shutdown(self) -> None:
        """Stop active worker and halt hardware safely on server exit."""
        with self._worker_lock:
            self._stop_existing_worker_locked()
        self.driver.stop()
        close_fn = getattr(self.driver, "close", None)
        if callable(close_fn):
            close_fn()
