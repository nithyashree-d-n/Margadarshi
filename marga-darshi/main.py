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


def _snap_cardinal_deg(angle_deg: float) -> float:
    """Snap any compass angle in degrees to exact cardinal heading (0, 90, 180, 270)."""
    snapped = (round(float(angle_deg) / 90.0) * 90.0) % 360.0
    return 0.0 if snapped == 0.0 else float(snapped)


def _quantize_turn_deg(turn_deg: float) -> float:
    """Quantize any relative turn angle to exact perpendicular degrees (0, ±90, 180)."""
    delta = ((float(turn_deg) + 180.0) % 360.0) - 180.0
    snapped = round(delta / 90.0) * 90.0
    if snapped <= -180.0 or snapped >= 180.0:
        return 180.0
    return 0.0 if snapped == 0.0 else float(snapped)


def _turn_name_from_deg(turn_deg: float) -> str:
    """Map quantized perpendicular turn degrees to canonical turn name."""
    if turn_deg == 0.0:
        return "straight"
    if turn_deg == 90.0:
        return "right"
    if turn_deg == -90.0:
        return "left"
    return "u_turn"


class MargaDarshiFSM:
    """Coordinates voice NLU, Dijkstra routing, and HAL escort (stays at drop-off until pinged)."""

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
        self.driver_mode = "custom"
        if driver is not None:
            self.driver: RobotDriver = driver
        else:
            mode = (driver_mode or config.DRIVER_MODE).strip().lower()
            if mode == "ssh-gpio":
                from hal.ssh_gpio_driver import SshGpioDriver

                self.driver = SshGpioDriver(
                    host=config.PI_SSH, live=config.PI_SSH_LIVE,
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=_snap_cardinal_deg(config.START_HEADING_DEG),
                )
            elif mode == "gpio":
                from hal.gpio_driver import GpioRobotDriver

                self.driver = GpioRobotDriver(
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=_snap_cardinal_deg(config.START_HEADING_DEG),
                )
            elif mode == "sim":
                self.driver = SimRobotDriver(
                    start_node=config.START_NODE,
                    start_xy=(float(start_info["x"]), float(start_info["y"])),
                    start_heading=_snap_cardinal_deg(config.START_HEADING_DEG),
                )
            else:
                raise ValueError("Choose sim, ssh-gpio or gpio for DRIVER_MODE")
            self.driver_mode = mode
            if mode == "ssh-gpio" and not config.PI_SSH_LIVE:
                self.driver_mode = "ssh-gpio (dry run)"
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
        self._journey_type: str | None = None
        self._journey_motion: str = "forward"
        self._pending_destination: str | None = None
        self._awaiting_escort_confirm: bool = False
        self._escort_remaining_s: float = 0.0
        self._active_path: list[str] = []
        self._active_segments: list[dict[str, Any]] = []
        self._hotspot_report: dict[str, Any] | None = None

        start_label = self.navigator.nodes.get(config.START_NODE, {}).get("label", config.START_NODE)
        start_kn_label = self.navigator.nodes.get(config.START_NODE, {}).get("kannada_label", start_label)
        self._last_ai_latency_ms: float = 0.0
        self._last_ai_source: str = "ready"
        self._last_path_summary: str = f"Ready at {start_label}"
        self._privacy_blocked_count: int = 0
        self._last_caption: str = "Namaskara! Tap Talk or choose a JNNCE block."
        self._last_caption_kn: str = "ನಮಸ್ಕಾರ! ಮಾತನಾಡಲು ಒತ್ತಿ ಅಥವಾ JNNCE ಬ್ಲಾಕ್ ಆಯ್ಕೆ ಮಾಡಿ."

        self._pending_alert_audio: str | None = None
        self._last_alert_ts: dict[str, float] = {}
        self._logs: deque[str] = deque(maxlen=25)
        self._log(f"System initialized at {start_label}.")

    def _load_facts(self) -> dict[str, Any]:
        if not config.CAMPUS_FACTS_PATH.exists():
            return {}
        with config.CAMPUS_FACTS_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _get_visitor_info(self, node_id: str | None, tier: str) -> tuple[str, str] | None:
        if not node_id or node_id not in self._facts:
            return None
        entry = self._facts[node_id]
        if isinstance(entry, dict):
            if tier == "detailed":
                en = str(entry.get("detailed_en") or entry.get("brief_en") or "").strip()
                kn = str(entry.get("detailed_kn") or entry.get("brief_kn") or "").strip()
            else:
                en = str(entry.get("brief_en") or entry.get("detailed_en") or "").strip()
                kn = str(entry.get("brief_kn") or entry.get("detailed_kn") or "").strip()
            if en or kn:
                return en, kn
            return None
        text = str(entry).strip()
        return (text, text) if text else None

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
            cur_state = self._state

        nlu = self.brain.understand(
            user_text=user_text,
            current_node=telemetry["current_node"],
            current_heading=_snap_cardinal_deg(telemetry["heading"]),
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

        if intent == "ask_info":
            with self._lock:
                target_info_node = destination or pending_dest or telemetry["current_node"]
            info_pair = self._get_visitor_info(target_info_node, "detailed")
            if info_pair is not None:
                en_reply, kn_reply = info_pair
            with self._lock:
                self._last_caption = en_reply
                self._last_caption_kn = kn_reply
                self._log(f"FAQ visitor info ({target_info_node}).")
            audio_url = self._tts(kn_reply, "/audio/cache/greeting.mp3")

        elif intent == "ask_location" and destination:
            self.hotspot.record_request(destination)
            if destination == telemetry["current_node"]:
                with self._lock:
                    self._state = "IDLE"
                    self._journey_type = None
                    self._journey_motion = "forward"
                    self._pending_destination = None
                    self._awaiting_escort_confirm = False
                    self._active_path = []
                    self._active_segments = []
                    self._last_caption = en_reply
                    self._last_caption_kn = kn_reply
                    self._log(f"Visitor already at {destination}.")
                audio_url = self._tts(kn_reply, "/audio/cache/arrived.mp3")
            else:
                route = self.navigator.build_route(
                    start_node=telemetry["current_node"],
                    target_node=destination,
                    current_heading=_snap_cardinal_deg(telemetry["heading"]),
                    allow_uturn=False,
                    motion="forward",
                )
                with self._lock:
                    self._state = "DIRECTIONS"
                    self._journey_type = None
                    self._journey_motion = "forward"
                    self._pending_destination = destination
                    self._awaiting_escort_confirm = True
                    self._active_path = route.path
                    self._active_segments = [s.to_dict() for s in route.segments]
                    self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"
                    self._last_caption = en_reply
                    self._last_caption_kn = kn_reply
                    self._log(f"Directions to {destination}: {round(route.total_distance_m, 2):g} m.")
                fallback = f"/audio/cache/dest_{destination}.mp3"
                audio_url = self._tts(kn_reply, fallback)

        elif intent == "confirm_escort" and (destination or pending_dest):
            target_dest = destination or pending_dest
            assert target_dest is not None
            if target_dest == telemetry["current_node"]:
                label = self.navigator.nodes[target_dest]["label"]
                kn_label = self.navigator.nodes[target_dest].get("kannada_label", label)
                en_reply = f"You are already at {label}."
                kn_reply = f"ನೀವು ಈಗಾಗಲೇ {kn_label} ಬಳಿ ಇದ್ದೀರಿ."
                with self._lock:
                    self._state = "IDLE"
                    self._journey_type = None
                    self._journey_motion = "forward"
                    self._pending_destination = None
                    self._awaiting_escort_confirm = False
                    self._active_path = []
                    self._active_segments = []
                    self._last_caption = en_reply
                    self._last_caption_kn = kn_reply
                audio_url = self._tts(kn_reply, "/audio/cache/arrived.mp3")
            else:
                self.hotspot.record_request(target_dest)
                route = self.navigator.build_route(
                    start_node=telemetry["current_node"],
                    target_node=target_dest,
                    current_heading=_snap_cardinal_deg(telemetry["heading"]),
                    allow_uturn=False,
                    motion="forward",
                )
                label = self.navigator.nodes[target_dest]["label"]
                kn_label = self.navigator.nodes[target_dest].get("kannada_label", label)
                en_reply = f"Follow me! Taking you to {label}."
                kn_reply = f"ಸರಿ, ದಯವಿಟ್ಟು ನನ್ನನ್ನು ಅನುಸರಿಸಿ! {kn_label} ಕಡೆಗೆ ಹೋಗೋಣ."
                audio_url = "/audio/cache/follow_me.mp3"

                with self._lock:
                    self._journey_type = "escort"
                    self._journey_motion = "forward"
                    self._pending_destination = target_dest
                    self._active_path = route.path
                    self._active_segments = [s.to_dict() for s in route.segments]
                    self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"
                    self._awaiting_escort_confirm = False
                    self._escort_remaining_s = route.total_duration_s
                    self._last_caption = en_reply
                    self._last_caption_kn = kn_reply
                    self._log(f"Escort confirmed to {target_dest} (est {route.total_duration_s:.1f}s).")
                self._start_escort_worker(target_node=target_dest)

        elif intent == "decline_escort":
            with self._lock:
                self._state = "IDLE"
                self._journey_type = None
                self._journey_motion = "forward"
                self._pending_destination = None
                self._awaiting_escort_confirm = False
                self._active_path = []
                self._active_segments = []
                self._last_caption = en_reply
                self._last_caption_kn = kn_reply
                self._log("Visitor declined escort; returning to IDLE.")
            audio_url = self._tts(kn_reply, "/audio/cache/greeting.mp3")

        elif intent == "unsafe_or_unknown":
            with self._lock:
                if not awaiting:
                    self._state = "IDLE"
                self._last_caption = en_reply
                self._last_caption_kn = kn_reply
                self._log(f"Handled unsafe/unknown query ({self._last_ai_source}).")
            audio_url = "/audio/cache/unsafe.mp3" if privacy_blocked else self._tts(
                kn_reply, "/audio/cache/unsafe.mp3"
            )

        else:
            with self._lock:
                self._last_caption = en_reply
                self._last_caption_kn = kn_reply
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
                target=self._run_escort,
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

            rem_s = round(sum(float(s.get("duration_s", 0.0)) for s in route_segments[idx:]), 2)
            with self._lock:
                self._state = phase_state
                if phase_state == "ESCORT":
                    self._escort_remaining_s = rem_s

            exec_seg = dict(seg)
            exec_seg["motion"] = str(exec_seg.get("motion") or "forward").strip().lower()
            if exec_seg.get("travel_heading") is not None:
                exec_seg["travel_heading"] = _snap_cardinal_deg(float(exec_seg["travel_heading"]))
            if "heading" in exec_seg:
                exec_seg["heading"] = _snap_cardinal_deg(float(exec_seg["heading"]))
            if "turn_deg" in exec_seg:
                snapped_turn = _quantize_turn_deg(float(exec_seg["turn_deg"]))
                exec_seg["turn_deg"] = snapped_turn
                exec_seg["turn"] = _turn_name_from_deg(snapped_turn)
                if snapped_turn != 0.0:
                    self._log(
                        f"{phase_state}: Turn {exec_seg['turn']} ({snapped_turn:+.0f}°) "
                        f"toward {exec_seg.get('to', '?')}."
                    )

            try:
                completed = self.driver.move_segment(exec_seg, stop_event=self._stop_event)
            except Exception as exc:
                with self._lock:
                    self._state = "IDLE"
                    self._journey_type = None
                    self._journey_motion = "forward"
                    self._active_path = []
                    self._active_segments = []
                    self._escort_remaining_s = 0.0
                    self._last_caption = f"Motor link error: {exc}"
                    self._last_caption_kn = "ಮೋಟಾರ್ ಸಂಪರ್ಕ ಕಡಿತಗೊಂಡಿದೆ. ದಯವಿಟ್ಟು ಅಪ್ಲಿಕೇಶನ್ ಮರುಪ್ರಾರಂಭಿಸಿ."
                    self._log(f"Driver error during {phase_state}: {exc}")
                return False
            if not completed:
                return False

        return True

    def _run_escort(self, target_node: str) -> None:
        telemetry = self.driver.get_telemetry()
        route = self.navigator.build_route(
            start_node=telemetry["current_node"],
            target_node=target_node,
            current_heading=_snap_cardinal_deg(telemetry["heading"]),
            allow_uturn=False,
            motion="forward",
        )

        with self._lock:
            self._state = "ESCORT"
            self._journey_type = "escort"
            self._journey_motion = "forward"
            self._active_path = route.path
            self._active_segments = [s.to_dict() for s in route.segments]
            self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"

        if not self._execute_route([s.to_dict() for s in route.segments], "ESCORT"):
            return

        # ARRIVAL
        label = self.navigator.nodes[target_node]["label"]
        kn_label = self.navigator.nodes[target_node].get("kannada_label", label)
        with self._lock:
            self._state = "ARRIVAL"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._escort_remaining_s = 0.0
            self._pending_alert_audio = "/audio/cache/arrived.mp3"
            self._last_caption = f"Arrived at {label}!"
            self._last_caption_kn = f"{kn_label} ತಲುಪಿದ್ದೇವೆ!"
            self._log(f"Arrived at {target_node}.")

        # Brief dwell at drop-off location (interruptible by Reset or new command)
        if self._stop_event.wait(timeout=self.arrival_dwell_s):
            return

        # Advisory hotspot scores only — do NOT auto-reposition or return to Gate 2.
        # Robot stays IDLE at its drop-off node until pinged somewhere else.
        report = self.hotspot.score_all(current_node=target_node)
        with self._lock:
            self._hotspot_report = report
            self._state = "IDLE"
            self._journey_type = None
            self._journey_motion = "forward"
            self._active_path = []
            self._active_segments = []
            self._last_caption = f"Ready at {label}. Staying here until called."
            self._last_caption_kn = f"{kn_label} ಬಳಿ ಸಿದ್ಧವಾಗಿದೆ. ಮುಂದಿನ ಕರೆಗೆ ಕಾಯುತ್ತಿದ್ದೇನೆ."
            self._log(
                f"Hotspot advisory: {report['winner']} (Score: {report['winner_score']}); "
                f"staying IDLE at {target_node} until pinged."
            )

    def _run_ping_dispatch(self, target_node: str) -> None:
        telemetry = self.driver.get_telemetry()
        route = self.navigator.build_route(
            start_node=telemetry["current_node"],
            target_node=target_node,
            current_heading=_snap_cardinal_deg(telemetry["heading"]),
            allow_uturn=False,
            motion="forward",
        )

        with self._lock:
            self._state = "DISPATCH"
            self._journey_type = "dispatch"
            self._journey_motion = "forward"
            self._active_path = route.path
            self._active_segments = [s.to_dict() for s in route.segments]
            self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"

        if not self._execute_route([s.to_dict() for s in route.segments], "DISPATCH"):
            return

        label = self.navigator.nodes[target_node]["label"]
        kn_label = self.navigator.nodes[target_node].get("kannada_label", label)
        with self._lock:
            self._state = "IDLE"
            self._journey_type = None
            self._journey_motion = "forward"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._active_path = []
            self._active_segments = []
            self._pending_alert_audio = "/audio/cache/arrived.mp3"
            self._last_caption = f"Arrived at {label}! Tap Talk or choose your destination."
            self._last_caption_kn = f"{kn_label} ಬಳಿ ತಲುಪಿದ್ದೇನೆ! ದಯವಿಟ್ಟು ನಿಮ್ಮ ಗಮ್ಯಸ್ಥಾನವನ್ನು ಕೇಳಿ."
            self._log(f"PING: Arrived at {target_node}; waiting for visitor.")

    def ping_to_location(
        self,
        node_id: str | None = None,
        use_gps: bool = False,
    ) -> dict[str, Any]:
        """Summon the robot from its current location to the visitor's node."""
        if use_gps or not node_id:
            snap = self.gps.snapshot()
            nearest = snap.get("gps_nearest_node")
            if not nearest:
                raise ValueError("GPS location not available yet. Enable GPS Stream or select a location.")
            node_id = str(nearest)

        if node_id not in self.navigator.nodes:
            raise ValueError(f"Unknown campus location: '{node_id}'")

        with self._worker_lock:
            self._stop_existing_worker_locked()

        telemetry = self.driver.get_telemetry()
        node_info = self.navigator.nodes[node_id]
        label = node_info.get("label", node_id)
        kn_label = node_info.get("kannada_label", label)

        if telemetry["current_node"] == node_id:
            with self._lock:
                self._state = "IDLE"
                self._journey_type = None
                self._journey_motion = "forward"
                self._pending_destination = None
                self._awaiting_escort_confirm = False
                self._active_path = []
                self._active_segments = []
                self._pending_alert_audio = "/audio/cache/arrived.mp3"
                self._last_caption = f"I am already at {label}!"
                self._last_caption_kn = f"ನಾನು ಈಗಾಗಲೇ {kn_label} ಬಳಿ ಇದ್ದೇನೆ!"
                self._log(f"PING: Bot is already at {node_id}.")
            return self.get_state()

        self.hotspot.record_request(node_id)
        route = self.navigator.build_route(
            start_node=telemetry["current_node"],
            target_node=node_id,
            current_heading=_snap_cardinal_deg(telemetry["heading"]),
            allow_uturn=False,
            motion="forward",
        )
        with self._lock:
            self._state = "DISPATCH"
            self._journey_type = "dispatch"
            self._journey_motion = "forward"
            self._pending_destination = node_id
            self._awaiting_escort_confirm = False
            self._active_path = route.path
            self._active_segments = [s.to_dict() for s in route.segments]
            self._last_path_summary = f"{round(route.total_distance_m, 2):g} m ({' -> '.join(route.path)})"
            self._last_caption = f"Coming to you at {label}!"
            self._last_caption_kn = f"{kn_label} ಬಳಿಗೆ ಬರುತ್ತಿದ್ದೇನೆ!"
            self._log(
                f"PING: Dispatching from {telemetry['current_node']} to {node_id} "
                f"({round(route.total_distance_m, 2):g} m)."
            )

        with self._worker_lock:
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._run_ping_dispatch,
                args=(node_id,),
                daemon=True,
                name="PingDispatchWorker",
            )
            self._worker_thread.start()

        return self.get_state()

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
            self._journey_type = None
            self._journey_motion = "forward"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._escort_remaining_s = 0.0
            self._active_path = []
            self._active_segments = []
            if dir_clean == "stop":
                self._state = "IDLE"
                self._last_caption = "Manual stop."
                self._last_caption_kn = "ಹಸ್ತಚಾಲಿತ ನಿಲುಗಡೆ."
                self._log("MANUAL: Robot stopped.")
            else:
                kn_dirs = {"forward": "ಮುಂದೆ", "backward": "ಹಿಂದೆ", "left": "ಎಡಕ್ಕೆ", "right": "ಬಲಕ್ಕೆ"}
                self._state = "MANUAL"
                self._last_caption = f"Manual remote: {dir_clean.title()}."
                self._last_caption_kn = f"ಹಸ್ತಚಾಲಿತ ನಿಯಂತ್ರಣ: {kn_dirs.get(dir_clean, dir_clean)}."
                self._log(f"MANUAL: {dir_clean.title()} ({duration_ms} ms).")
        return self.get_state()

    def _turn_to_home_heading(self, target_node: str, target_heading: float) -> bool:
        """Physically rotate in place at target_node to face into campus (START_HEADING_DEG)."""
        telemetry = self.driver.get_telemetry()
        cur_heading = _snap_cardinal_deg(telemetry["heading"])
        turn_delta = _quantize_turn_deg(target_heading - cur_heading)
        if turn_delta == 0.0:
            return True

        node_info = self.navigator.nodes[target_node]
        xy = (float(node_info["x"]), float(node_info["y"]))
        turn_name = _turn_name_from_deg(turn_delta)
        turn_seg: dict[str, Any] = {
            "from": target_node,
            "to": target_node,
            "from_label": node_info.get("label", target_node),
            "to_label": node_info.get("label", target_node),
            "distance_m": 0.0,
            "duration_s": 0.0,
            "heading": target_heading,
            "turn": turn_name,
            "turn_deg": turn_delta,
            "from_xy": xy,
            "to_xy": xy,
        }
        self._log(
            f"RESET: Turning {turn_name} ({turn_delta:+.0f}°) at {target_node} "
            f"to face campus ({target_heading:.0f}°)."
        )
        try:
            return self.driver.move_segment(turn_seg, stop_event=self._stop_event)
        except Exception as exc:
            with self._lock:
                self._state = "IDLE"
                self._journey_type = None
                self._journey_motion = "forward"
                self._active_path = []
                self._active_segments = []
                self._escort_remaining_s = 0.0
                self._last_caption = f"Motor link error: {exc}"
                self._last_caption_kn = "ಮೋಟಾರ್ ಸಂಪರ್ಕ ಕಡಿತಗೊಂಡಿದೆ. ದಯವಿಟ್ಟು ಅಪ್ಲಿಕೇಶನ್ ಮರುಪ್ರಾರಂಭಿಸಿ."
                self._log(f"Driver error during final turn at {target_node}: {exc}")
            return False

    def _run_reset_return(self, target_node: str) -> None:
        telemetry = self.driver.get_telemetry()
        target_heading = _snap_cardinal_deg(config.START_HEADING_DEG)
        if telemetry["current_node"] != target_node:
            route = self.navigator.build_route(
                start_node=telemetry["current_node"],
                target_node=target_node,
                current_heading=_snap_cardinal_deg(telemetry["heading"]),
                allow_uturn=True,
                motion="backward",
            )

            with self._lock:
                self._state = "REPOSITION"
                self._journey_type = "reset_return"
                self._journey_motion = "backward"
                self._active_path = route.path
                self._active_segments = [s.to_dict() for s in route.segments]
                self._last_path_summary = f"{round(route.total_distance_m, 2):g} m backstep ({' -> '.join(route.path)})"

            if not self._execute_route([s.to_dict() for s in route.segments], "REPOSITION"):
                return

        if not self._turn_to_home_heading(target_node, target_heading):
            return

        label = self.navigator.nodes[target_node]["label"]
        kn_label = self.navigator.nodes[target_node].get("kannada_label", label)
        with self._lock:
            self._state = "IDLE"
            self._journey_type = None
            self._journey_motion = "forward"
            self._pending_destination = None
            self._awaiting_escort_confirm = False
            self._escort_remaining_s = 0.0
            self._active_path = []
            self._active_segments = []
            self._pending_alert_audio = "/audio/cache/arrived.mp3"
            self._last_path_summary = f"Ready at {label}"
            self._last_caption = f"System reset. Ready at {label}."
            self._last_caption_kn = f"ಮರುಹೊಂದಿಸಲಾಗಿದೆ. {kn_label} ಬಳಿ ಸಿದ್ಧವಾಗಿದೆ."
            self._log(f"RESET: Backstep return complete; arrived at {label} facing campus ({target_heading:.0f}°).")

    def reset(self, navigate_home: bool = True) -> dict[str, Any]:
        """Cancel any active escort/reposition thread and return to START_NODE."""
        with self._worker_lock:
            self._stop_existing_worker_locked()

        self.driver.set_obstacle(False)
        self.driver.set_user_far(False)
        self.hotspot.reset_demand()

        start_node = config.START_NODE
        start_info = self.navigator.nodes[start_node]
        start_label = start_info.get("label", start_node)
        start_kn = start_info.get("kannada_label", start_label)
        start_heading = _snap_cardinal_deg(config.START_HEADING_DEG)

        if not navigate_home:
            self.driver.stop()
            telemetry = self.driver.get_telemetry()
            cur_node = telemetry["current_node"]
            cur_label = self.navigator.nodes.get(cur_node, {}).get("label", cur_node)
            cur_kn = self.navigator.nodes.get(cur_node, {}).get("kannada_label", cur_label)
            with self._lock:
                self._state = "IDLE"
                self._journey_type = None
                self._journey_motion = "forward"
                self._pending_destination = None
                self._awaiting_escort_confirm = False
                self._escort_remaining_s = 0.0
                self._active_path = []
                self._active_segments = []
                self._hotspot_report = None
                self._pending_alert_audio = None
                self._last_alert_ts.clear()
                self._last_path_summary = f"Stopped at {cur_label}"
                self._last_caption = f"Stopped at {cur_label}."
                self._last_caption_kn = f"{cur_kn} ಬಳಿ ನಿಲುಗಡೆಗೊಳಿಸಲಾಗಿದೆ."
                self._log(f"System stopped at {cur_label}.")
            return self.get_state()

        telemetry = self.driver.get_telemetry()
        cur_node = telemetry["current_node"]
        cur_heading = _snap_cardinal_deg(telemetry["heading"])

        if cur_node == start_node and cur_heading == start_heading:
            self.driver.set_position(
                node_id=start_node,
                x=float(start_info["x"]),
                y=float(start_info["y"]),
                heading=start_heading,
            )
            with self._lock:
                self._state = "IDLE"
                self._journey_type = None
                self._journey_motion = "forward"
                self._pending_destination = None
                self._awaiting_escort_confirm = False
                self._escort_remaining_s = 0.0
                self._active_path = []
                self._active_segments = []
                self._hotspot_report = None
                self._pending_alert_audio = None
                self._last_alert_ts.clear()
                self._last_path_summary = f"Ready at {start_label}"
                self._last_caption = f"System reset. Ready at {start_label}."
                self._last_caption_kn = f"ಮರುಹೊಂದಿಸಲಾಗಿದೆ. {start_kn} ಬಳಿ ಸಿದ್ಧವಾಗಿದೆ."
                self._log(f"System reset to IDLE at {start_label}.")
            return self.get_state()

        if cur_node == start_node:
            with self._lock:
                self._state = "REPOSITION"
                self._journey_type = "reset_return"
                self._journey_motion = "backward"
                self._pending_destination = start_node
                self._awaiting_escort_confirm = False
                self._escort_remaining_s = 0.0
                self._active_path = []
                self._active_segments = []
                self._hotspot_report = None
                self._pending_alert_audio = None
                self._last_alert_ts.clear()
                self._last_path_summary = f"Aligning at {start_label}"
                self._last_caption = f"Reset return: aligning to face campus at {start_label}..."
                self._last_caption_kn = f"ಮರುಹೊಂದಿಸುವಿಕೆ: {start_kn} ಬಳಿ ಕ್ಯಾಂಪಸ್ ಕಡೆಗೆ ತಿರುಗುತ್ತಿದ್ದೇನೆ..."
                self._log(
                    f"RESET: Already at {start_node}; rotating from {cur_heading:.0f}° "
                    f"to face campus ({start_heading:.0f}°)."
                )
            with self._worker_lock:
                self._stop_event.clear()
                self._worker_thread = threading.Thread(
                    target=self._run_reset_return,
                    args=(start_node,),
                    daemon=True,
                    name="ResetReturnWorker",
                )
                self._worker_thread.start()
            return self.get_state()

        route = self.navigator.build_route(
            start_node=cur_node,
            target_node=start_node,
            current_heading=cur_heading,
            allow_uturn=True,
            motion="backward",
        )
        with self._lock:
            self._state = "REPOSITION"
            self._journey_type = "reset_return"
            self._journey_motion = "backward"
            self._pending_destination = start_node
            self._awaiting_escort_confirm = False
            self._escort_remaining_s = route.total_duration_s
            self._active_path = route.path
            self._active_segments = [s.to_dict() for s in route.segments]
            self._hotspot_report = None
            self._pending_alert_audio = None
            self._last_alert_ts.clear()
            self._last_path_summary = f"{round(route.total_distance_m, 2):g} m backstep ({' -> '.join(route.path)})"
            self._last_caption = f"Reset return: backstepping shortest path to {start_label}..."
            self._last_caption_kn = f"ಮರುಹೊಂದಿಸುವಿಕೆ: {start_kn} ಕಡೆಗೆ ಚಿಕ್ಕ ಮಾರ್ಗದಲ್ಲಿ ಹಿಂದಕ್ಕೆ ಹಿಂತಿರುಗುತ್ತಿದ್ದೇನೆ..."
            self._log(
                f"RESET: Reset return journey (shortest-path backstep) from {cur_node} to {start_node} "
                f"({round(route.total_distance_m, 2):g} m)."
            )

        with self._worker_lock:
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._run_reset_return,
                args=(start_node,),
                daemon=True,
                name="ResetReturnWorker",
            )
            self._worker_thread.start()

        return self.get_state()

    def get_state(self, consume_alert: bool = False) -> dict[str, Any]:
        """Return full live state snapshot for /api/state polling."""
        telemetry = self.driver.get_telemetry()
        with self._lock:
            effective_state = self._state
            if effective_state in {"ESCORT", "REPOSITION", "DISPATCH"} and (
                telemetry["obstacle_active"] or telemetry["user_far_active"]
            ):
                effective_state = "PAUSED_ALERT"

            alert_url = self._pending_alert_audio
            if consume_alert:
                self._pending_alert_audio = None

            return {
                "state": effective_state,
                "journey_type": self._journey_type,
                "journey_motion": self._journey_motion,
                "driver_mode": self.driver_mode,
                "current_node": telemetry["current_node"],
                "target_node": telemetry["target_node"],
                "pending_destination": self._pending_destination,
                "awaiting_escort_confirm": self._awaiting_escort_confirm,
                "escort_remaining_s": self._escort_remaining_s,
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
                "active_segments": list(self._active_segments),
                "alert_audio_url": alert_url,
                "hotspot_scores": self._hotspot_report,
                "last_ai_latency_ms": self._last_ai_latency_ms,
                "last_ai_source": self._last_ai_source,
                "last_path_summary": self._last_path_summary,
                "privacy_blocked_count": self._privacy_blocked_count,
                "caption": self._last_caption,
                "caption_kn": self._last_caption_kn,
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
                cur_heading = _snap_cardinal_deg(self.driver.get_telemetry()["heading"])
                self.driver.set_position(
                    nearest,
                    float(node_info["x"]),
                    float(node_info["y"]),
                    cur_heading,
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
                        "heading": _snap_cardinal_deg(item["heading"]),
                    }
                )
        return {
            **self.navigator.meta,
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
