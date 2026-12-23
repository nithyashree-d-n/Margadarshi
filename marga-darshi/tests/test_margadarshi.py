"""Automated unit & integration tests for Marga-Darshi (no hardware required)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app import create_app
import config
from core.brain import CampusBrain
from core.hotspot import HotspotEngine
from core.navigator import CampusNavigator, compute_turn_angle
from hal.gpio_driver import GpioRobotDriver
from hal.sim_driver import SimRobotDriver


class TestNavigatorAndModels(unittest.TestCase):
    def setUp(self) -> None:
        self.nav = CampusNavigator()
        self.brain = CampusBrain(navigator=self.nav, mock_llm=True)

    def test_latest_map_has_38_nodes_and_all_reachable(self) -> None:
        self.assertEqual(len(self.nav.nodes), 38)
        gates = {nid for nid in self.nav.nodes if nid.startswith("gate_")}
        junctions = {nid for nid in self.nav.nodes if nid.startswith("j_")}
        landmarks = set(self.nav.nodes.keys()) - gates - junctions
        self.assertEqual(len(gates), 4)
        self.assertEqual(len(junctions), 10)
        self.assertEqual(len(landmarks), 24)
        for node_id in self.nav.nodes:
            path, dist, _ = self.nav.find_path("gate_2", node_id)
            self.assertGreaterEqual(len(path), 1)
            self.assertGreaterEqual(dist, 0.0)

    def test_map_300x300_dimensions_and_coords(self) -> None:
        map_path = APP_DIR / "data" / "campus_map.json"
        data = json.loads(map_path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("width_cm"), 300)
        self.assertEqual(data.get("height_cm"), 300)
        self.assertEqual(data.get("width_m"), 3.0)
        self.assertEqual(data.get("height_m"), 3.0)
        nodes = data["nodes"]
        self.assertEqual(len(nodes), 38)

        by_id = {n["id"]: n for n in nodes} if isinstance(nodes, list) else nodes
        required_ids = {
            "gate_1", "gate_2", "gate_3", "gate_4",
            "pump_house", "bhadra_hostel", "water_pond",
            "canteen", "society", "water_recycling", "mba_mca_block",
        }
        missing = required_ids - set(by_id.keys())
        self.assertFalse(missing, f"Missing required node IDs: {sorted(missing)}")

        for nid, node in by_id.items():
            x_cm = node["x_cm"]
            y_cm = node["y_cm"]
            self.assertGreaterEqual(x_cm, 0, f"{nid} x_cm < 0")
            self.assertLessEqual(x_cm, 300, f"{nid} x_cm > 300")
            self.assertGreaterEqual(y_cm, 0, f"{nid} y_cm < 0")
            self.assertLessEqual(y_cm, 300, f"{nid} y_cm > 300")
            self.assertAlmostEqual(node["x"], (x_cm / 300.0) * 100.0, delta=0.1, msg=f"{nid} x mismatch")
            self.assertAlmostEqual(node["y"], (y_cm / 300.0) * 100.0, delta=0.1, msg=f"{nid} y mismatch")

    def test_all_pairs_routing_inside_campus_and_orthogonal(self) -> None:
        gates = {"gate_1", "gate_2", "gate_3", "gate_4"}
        cardinals = {0.0, 90.0, 180.0, 270.0}
        allowed_turns = {-90.0, 0.0, 90.0, 180.0}
        node_ids = list(self.nav.nodes.keys())
        self.assertEqual(len(node_ids), 38)

        pair_count = 0
        for src in node_ids:
            for dst in node_ids:
                if src == dst:
                    continue
                pair_count += 1
                path, dist, _ = self.nav.find_path(src, dst)
                self.assertGreaterEqual(len(path), 2, f"Invalid path {src} -> {dst}: {path}")
                self.assertEqual(path[0], src)
                self.assertEqual(path[-1], dst)
                self.assertGreater(dist, 0.0, f"Zero distance {src} -> {dst}")
                if src not in gates and dst not in gates:
                    used_gates = gates.intersection(path)
                    self.assertFalse(
                        used_gates,
                        f"Non-gate route {src} -> {dst} passed through gates {sorted(used_gates)}: {path}",
                    )

        self.assertEqual(pair_count, 38 * 37)

        spot_checks = [
            ("gate_1", "tunga_hostel"),
            ("canteen", "library_aiml"),
            ("mba_mca_block", "cricket_ground"),
            ("gate_2", "pump_house"),
        ]
        for src, dst in spot_checks:
            route = self.nav.build_route(src, dst, current_heading=270.0)
            self.assertIn(route.final_heading, cardinals)
            self.assertGreater(route.total_distance_m, 0.0)
            self.assertTrue(route.segments)
            for seg in route.segments:
                self.assertIn(seg.heading, cardinals, f"Non-cardinal heading in {src} -> {dst}: {seg}")
                self.assertIn(seg.turn_deg, allowed_turns, f"Non-quantized turn in {src} -> {dst}: {seg}")

    def test_submeter_distance_formatting_not_zero(self) -> None:
        route = self.nav.build_route("gate_2", "new_cse_block", current_heading=270.0)
        self.assertGreater(route.total_distance_m, 0.5)
        self.assertNotIn(" 0m ", route.english_directions)
        self.assertIn("m to ", route.english_directions)

    def test_brain_tier0_and_privacy_guardrail(self) -> None:
        res = self.brain.understand("Where is IDEA Lab?", current_node="gate_2", current_heading=270.0)
        self.assertEqual(res["intent"], "ask_location")
        self.assertEqual(res["destination"], "idea_lab")
        self.assertEqual(res["source"], "tier0_local")

        blocked = self.brain.understand("My phone number is 9876543210", current_node="gate_2")
        self.assertTrue(blocked["privacy_blocked"])
        self.assertEqual(blocked["intent"], "unsafe_or_unknown")

    def test_hotspot_scoring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hs = HotspotEngine(navigator=self.nav, demand_log_path=Path(tmp) / "demand.json")
            hs.record_request("idea_lab")
            hs.record_request("idea_lab")
            report = hs.score_all("gate_2")
            self.assertIn("winner", report)
            self.assertGreater(len(report["ranked"]), 0)

    def test_exact_90_degree_turns_and_quantized_gpio_phases(self) -> None:
        from core.geo import snap_heading_90

        cardinals = {0.0, 90.0, 180.0, 270.0}
        allowed_turns = {-90.0, 0.0, 90.0, 180.0}

        # compute_turn_angle always snaps to exact perpendicular 90° increments
        self.assertEqual(compute_turn_angle(270.0, 90.0), 180.0)
        self.assertEqual(compute_turn_angle(10.0, 350.0), 0.0)
        self.assertEqual(compute_turn_angle(350.0, 10.0), 0.0)
        self.assertEqual(compute_turn_angle(0.0, 40.0), 0.0)
        self.assertEqual(compute_turn_angle(0.0, 60.0), 90.0)
        self.assertEqual(compute_turn_angle(0.0, 150.0), 180.0)
        self.assertEqual(compute_turn_angle(90.0, 30.0), -90.0)
        self.assertEqual(snap_heading_90(310.0), 270.0)

        # Every edge in campus_map.json has an exact cardinal heading
        for src, edges in self.nav.adj.items():
            for edge in edges:
                self.assertIn(edge["heading"], cardinals, f"Non-cardinal edge {src} -> {edge['to']}")

        # Diagonal edges are orthogonalized into exact 90° perpendicular legs
        route = self.nav.build_route("gate_2", "idea_lab", current_heading=270.0)
        self.assertGreaterEqual(len(route.segments), 2)
        for seg in route.segments:
            d = seg.to_dict()
            self.assertIn(d["heading"], cardinals)
            self.assertIn(d["turn_deg"], allowed_turns)
            phase, delta = GpioRobotDriver._compute_turn_phase(d)
            if d["turn_deg"] == 0.0:
                self.assertIsNone(phase)
                self.assertEqual(delta, 0.0)
            else:
                self.assertIsNotNone(phase)
                self.assertIn(delta, allowed_turns)
                if delta == 90.0:
                    self.assertEqual(phase[0], "right")
                    self.assertEqual(phase[1], config.TURN_RIGHT_90_MS)
                elif delta == -90.0:
                    self.assertEqual(phase[0], "left")
                    self.assertEqual(phase[1], config.TURN_LEFT_90_MS)
                else:
                    self.assertEqual(phase[1], config.TURN_180_MS)
        self.assertTrue(config.GPIO_REAL_DISTANCE)

        # Spot-check that all routes produce only exact 0/±90/180° turns & cardinal headings
        for target in self.nav.nodes:
            r = self.nav.build_route("gate_2", target, current_heading=270.0)
            self.assertIn(r.final_heading, cardinals)
            for seg in r.segments:
                self.assertIn(seg.heading, cardinals)
                self.assertIn(seg.turn_deg, allowed_turns)

    def test_routes_stay_inside_campus_not_main_road(self) -> None:
        route = self.nav.build_route("gate_2", "admin_block", current_heading=270.0)
        self.assertEqual(route.path, ["gate_2", "j_front_2", "cs_ds_block", "j_front_3", "admin_block"])
        for node_id in self.nav.nodes:
            path, _, _ = self.nav.find_path("gate_2", node_id)
            for gate in ("gate_1", "gate_3", "gate_4"):
                if node_id != gate:
                    self.assertNotIn(gate, path, f"Route gate_2 -> {node_id} passed through {gate}: {path}")

    def test_landmarks_on_road_centerlines_and_no_diagonal_edges(self) -> None:
        road_xs = {69, 223}
        road_ys = {50, 114, 174, 220, 276}
        gates = {nid for nid in self.nav.nodes if nid.startswith("gate_")}
        junctions = {nid for nid in self.nav.nodes if nid.startswith("j_")}
        landmarks = set(self.nav.nodes.keys()) - gates - junctions
        self.assertEqual(len(landmarks), 24)
        for nid in landmarks:
            n = self.nav.nodes[nid]
            self.assertTrue(
                n["x_cm"] in road_xs or n["y_cm"] in road_ys,
                f"Landmark {nid} is off-road at ({n['x_cm']}, {n['y_cm']})",
            )
            for meta in ("building_x_cm", "building_y_cm", "building_x", "building_y"):
                self.assertIn(meta, n, f"Missing {meta} on {nid}")

        raw = json.loads((APP_DIR / "data" / "campus_map.json").read_text(encoding="utf-8"))
        for edge in raw["edges"]:
            a = self.nav.nodes[edge["from"]]
            b = self.nav.nodes[edge["to"]]
            dx = abs(a["x_cm"] - b["x_cm"])
            dy = abs(a["y_cm"] - b["y_cm"])
            self.assertTrue(dx == 0 or dy == 0, f"Diagonal edge found: {edge}")
            self.assertIn(edge["heading"], {0.0, 90.0, 180.0, 270.0}, f"Non-cardinal edge: {edge}")

    def test_forward_routes_between_internal_nodes_have_no_uturns(self) -> None:
        gates = {nid for nid in self.nav.nodes if nid.startswith("gate_")}
        internal = sorted(set(self.nav.nodes.keys()) - gates)
        allowed_no_uturn = {-90.0, 0.0, 90.0}
        for src in internal:
            for h in (0.0, 90.0, 180.0, 270.0):
                # tunga_hostel is a degree-1 leaf connected only to j_inner_4 (heading 90.0°),
                # so starting there facing 270.0° has no non-U-turn exit edge.
                if src == "tunga_hostel" and h == 270.0:
                    continue
                for dst in internal:
                    if src == dst:
                        continue
                    route = self.nav.build_route(src, dst, current_heading=h, allow_uturn=False, motion="forward")
                    self.assertEqual(route.motion, "forward")
                    for seg in route.segments:
                        self.assertEqual(seg.motion, "forward")
                        self.assertIn(
                            seg.turn_deg,
                            allowed_no_uturn,
                            f"U-turn in forward route {src}@{h} -> {dst}: {seg}",
                        )


class TestSimDriverAndPiBridge(unittest.TestCase):
    def test_sim_manual_drive_updates_pose(self) -> None:
        drv = SimRobotDriver(start_node="gate_2", start_xy=(50.0, 50.0), start_heading=0.0)
        drv.manual_drive("forward", duration_ms=250, pwm=175)
        time.sleep(0.32)
        tel = drv.get_telemetry()
        self.assertLess(tel["y"], 50.0)  # Heading 0 (North) decreases Y in SVG

        # Full 90° manual turn snaps cleanly to exact cardinal East (90.0°)
        turn_ms = max(400, int(config.TURN_LEFT_90_MS))
        drv.manual_drive("right", duration_ms=turn_ms, pwm=175)
        time.sleep(turn_ms / 1000.0 + 0.15)
        tel2 = drv.get_telemetry()
        self.assertEqual(tel2["heading"], 90.0)

        drv.manual_drive("backward", duration_ms=200, pwm=175)
        time.sleep(0.25)
        drv.manual_drive("stop")
        self.assertEqual(drv.get_telemetry()["motor_pwm"], 0)

    def test_sim_move_segment_quantizes_diagonal_turn_to_90(self) -> None:
        drv = SimRobotDriver(start_node="gate_2", start_xy=(50.0, 50.0), start_heading=0.0)
        seg_small = {
            "from": "gate_2",
            "to": "a",
            "from_xy": (50.0, 50.0),
            "to_xy": (50.0, 40.0),
            "heading": 40.0,
            "turn_deg": 40.0,
            "duration_s": 0.1,
        }
        self.assertTrue(drv.move_segment(seg_small))
        self.assertEqual(drv.get_telemetry()["heading"], 0.0)

        seg_diag = {
            "from": "a",
            "to": "b",
            "from_xy": (50.0, 40.0),
            "to_xy": (60.0, 40.0),
            "heading": 60.0,
            "turn_deg": 60.0,
            "duration_s": 0.1,
        }
        self.assertTrue(drv.move_segment(seg_diag))
        self.assertEqual(drv.get_telemetry()["heading"], 90.0)

        # Even if turn_deg is stale/0, driver must still turn to match segment heading
        seg_desync = {
            "from": "b",
            "to": "c",
            "from_xy": (60.0, 40.0),
            "to_xy": (60.0, 50.0),
            "heading": 180.0,
            "turn_deg": 0.0,
            "duration_s": 0.1,
        }
        phase, delta = GpioRobotDriver._compute_turn_phase(seg_desync, current_heading=90.0)
        self.assertEqual(delta, 90.0)
        self.assertEqual(phase[0], "right")
        self.assertTrue(drv.move_segment(seg_desync))
        self.assertEqual(drv.get_telemetry()["heading"], 180.0)

    def test_sim_move_segment_backstep_updates_pose_and_reports_mode(self) -> None:
        drv = SimRobotDriver(start_node="j_front_2", start_xy=(74.33, 58.0), start_heading=270.0)
        seg = {
            "from": "j_front_2",
            "to": "gate_2",
            "from_xy": (74.33, 58.0),
            "to_xy": (94.67, 58.0),
            "heading": 270.0,
            "travel_heading": 90.0,
            "turn_deg": 0.0,
            "distance_m": 0.61,
            "motion": "backward",
            "duration_s": 0.15,
        }
        import threading
        seen_modes: list[str] = []
        done = threading.Event()

        def run():
            try:
                self.assertTrue(drv.move_segment(seg))
            finally:
                done.set()

        t = threading.Thread(target=run, daemon=True)
        t.start()
        while not done.is_set():
            seen_modes.append(drv.get_telemetry()["escort_mode"])
            time.sleep(0.02)
        t.join(1.0)
        tel = drv.get_telemetry()
        self.assertTrue(any(m.startswith("Backstep") for m in seen_modes), f"Modes seen: {seen_modes}")
        self.assertEqual(tel["current_node"], "gate_2")
        self.assertAlmostEqual(tel["x"], 94.67, places=1)
        self.assertAlmostEqual(tel["y"], 58.0, places=1)
        self.assertEqual(tel["heading"], 270.0)


class TestFlaskAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(mock_llm=True, driver_mode="sim", enable_tts=False, arrival_dwell_s=0.1)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.app.config["FSM"].shutdown()

    def test_ui_and_map_endpoints(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"300 CM", r.data)
        self.assertIn(b"route-from", r.data)
        self.assertIn(b"route-to", r.data)
        self.assertIn(b"route-preview-info", r.data)
        self.assertIn(b"dpad-stop", r.data)
        self.assertIn(b"obs-btn", r.data)
        self.assertIn(b"caption-kn", r.data)
        self.assertIn(b"faq-chips", r.data)
        self.assertIn(b"heading-indicator", r.data)
        self.assertIn(b"buildOrthogonalRoute", r.data)
        self.assertNotIn(b"Ready at Gate 2", r.data)

        st = self.client.get("/api/state").get_json()
        self.assertIn("caption", st)
        self.assertIn("caption_kn", st)
        self.assertIn("active_segments", st)
        self.assertTrue(st["caption_kn"])

        m = self.client.get("/api/map").get_json()
        self.assertEqual(len(m["nodes"]), 38)

    def test_route_and_map_api_endpoints(self) -> None:
        m_res = self.client.get("/api/map")
        self.assertEqual(m_res.status_code, 200)
        m = m_res.get_json()
        self.assertEqual(m["width_cm"], 300)
        self.assertEqual(m["height_cm"], 300)
        self.assertEqual(len(m["nodes"]), 38)

        rt_res = self.client.get("/api/route?from=gate_1&to=tunga_hostel")
        self.assertEqual(rt_res.status_code, 200)
        rt = rt_res.get_json()
        for key in ("path", "segments", "total_distance_m", "english_directions", "kannada_directions"):
            self.assertIn(key, rt)
        self.assertEqual(rt["path"][0], "gate_1")
        self.assertEqual(rt["path"][-1], "tunga_hostel")
        self.assertGreater(rt["total_distance_m"], 0.0)
        self.assertTrue(rt["segments"])

        bad_missing = self.client.get("/api/route?from=gate_1")
        self.assertEqual(bad_missing.status_code, 400)
        bad_unknown = self.client.get("/api/route?from=gate_1&to=does_not_exist")
        self.assertEqual(bad_unknown.status_code, 400)

        st = self.client.get("/api/state").get_json()
        self.assertIn("active_segments", st)

    def test_talk_returns_bilingual_captions_in_state(self) -> None:
        res = self.client.post("/api/talk", json={"text": "Where is Library?"}).get_json()
        self.assertTrue(res["english_reply"])
        self.assertTrue(res["kannada_reply"])
        self.assertEqual(res["state"]["caption"], res["english_reply"])
        self.assertEqual(res["state"]["caption_kn"], res["kannada_reply"])

    def test_escort_flow_and_direct_faq_without_in_transit_offer(self) -> None:
        # 1. Confirming escort starts ESCORT directly without offering in-transit info
        self.client.post("/api/talk", json={"text": "Where is Library?"})
        escort_res = self.client.post("/api/talk", json={"text": "Yes"}).get_json()
        self.assertEqual(escort_res["intent"], "confirm_escort")
        self.assertIn(escort_res["state"]["state"], ("ESCORT", "ARRIVAL"))
        self.assertNotIn("awaiting_info_offer", escort_res["state"])
        self.assertEqual(escort_res["state"]["current_node"], "gate_2")

        # 2. Direct FAQ button query still returns visitor info
        faq_res = self.client.post("/api/talk", json={"text": "HOD office and chamber?"}).get_json()
        self.assertEqual(faq_res["intent"], "ask_info")
        self.assertTrue(faq_res["english_reply"])
        self.assertTrue(faq_res["kannada_reply"])

    def test_obstacle_visitor_far_and_manual_endpoints(self) -> None:
        # Ask directions & confirm escort
        r1 = self.client.post("/api/talk", json={"text": "IDEA Lab?"}).get_json()
        self.assertEqual(r1["destination"], "idea_lab")
        self.client.post("/api/talk", json={"text": "Yes"})

        # Trigger obstacle -> PAUSED_ALERT
        obs = self.client.post("/api/sim/obstacle", json={"active": True}).get_json()
        self.assertTrue(obs["obstacle_active"])
        self.assertEqual(obs["state"], "PAUSED_ALERT")

        # Clear obstacle
        obs_clear = self.client.post("/api/sim/obstacle", json={"active": False}).get_json()
        self.assertFalse(obs_clear["obstacle_active"])

        # Trigger visitor far
        far = self.client.post("/api/sim/user_far", json={"active": True}).get_json()
        self.assertTrue(far["user_far_active"])

        # Manual remote control overrides to MANUAL / IDLE
        for d in ("forward", "backward", "left", "right"):
            res = self.client.post("/api/manual", json={"direction": d, "duration_ms": 150, "pwm": 175})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.get_json()["state"], "MANUAL")

        stop_res = self.client.post("/api/manual", json={"direction": "stop"})
        self.assertEqual(stop_res.status_code, 200)
        self.assertEqual(stop_res.get_json()["state"], "IDLE")

        bad = self.client.post("/api/manual", json={"direction": "fly"})
        self.assertEqual(bad.status_code, 400)

    def test_gps_snap_does_not_crash(self) -> None:
        # Gate 2 lat/lon from geo.py bounds check
        res = self.client.post(
            "/api/gps",
            json={"lat": 13.9633, "lon": 75.5790, "accuracy_m": 5.0, "snap_enabled": True},
        )
        self.assertEqual(res.status_code, 200)

    def test_ping_bot_to_location(self) -> None:
        # Already at gate_2 -> stays IDLE
        same = self.client.post("/api/ping", json={"node_id": "gate_2"})
        self.assertEqual(same.status_code, 200)
        self.assertEqual(same.get_json()["state"], "IDLE")

        # Ping to idea_lab -> dispatches from gate_2
        disp = self.client.post("/api/ping", json={"node_id": "idea_lab"})
        self.assertEqual(disp.status_code, 200)
        data = disp.get_json()
        self.assertEqual(data["state"], "DISPATCH")
        self.assertEqual(data["pending_destination"], "idea_lab")
        self.assertIn("idea_lab", data["active_path"])

        # Invalid node -> 400
        bad = self.client.post("/api/ping", json={"node_id": "unknown_place"})
        self.assertEqual(bad.status_code, 400)

        # GPS ping without GPS fix -> 400
        no_gps = self.client.post("/api/ping", json={"use_gps": True})
        self.assertEqual(no_gps.status_code, 400)

    def test_direct_escort_command_moves_bot_immediately(self) -> None:
        res = self.client.post("/api/talk", json={"text": "Take me to IDEA Lab"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["intent"], "confirm_escort")
        self.assertEqual(data["destination"], "idea_lab")
        self.assertIn(data["state"]["state"], ("ESCORT", "ARRIVAL"))
        self.assertIn("idea_lab", data["state"]["active_path"])

    def test_dropoff_stays_at_location_and_consecutive_dropoffs(self) -> None:
        """Bot must stay at A after drop-off (no return to Gate 2), then navigate A -> B -> C."""
        from unittest.mock import patch

        cardinals = {0.0, 90.0, 180.0, 270.0}
        fsm = self.app.config["FSM"]

        def fast_move(seg: dict, stop_event=None) -> bool:
            # Assert every segment handed to the driver has exact cardinal heading and 90° turn
            self.assertIn(seg["heading"], cardinals)
            self.assertIn(seg["turn_deg"], {-90.0, 0.0, 90.0, 180.0})
            fsm.driver.set_position(
                seg["to"],
                float(seg["to_xy"][0]),
                float(seg["to_xy"][1]),
                float(seg["heading"]),
            )
            return True

        def wait_idle(timeout: float = 3.0) -> dict:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                st = self.client.get("/api/state").get_json()
                if st["state"] == "IDLE":
                    return st
                time.sleep(0.02)
            self.fail(f"FSM did not reach IDLE within {timeout}s; last={st['state']}")

        seen_states: set[str] = set()
        legs_run: list[tuple[str, str]] = []

        def tracked_fast_move(seg: dict, stop_event=None) -> bool:
            legs_run.append((seg["from"], seg["to"]))
            return fast_move(seg, stop_event)

        with patch.object(fsm.driver, "move_segment", side_effect=tracked_fast_move):
            # 1. Gate 2 -> IDEA Lab (A)
            r1 = self.client.post("/api/talk", json={"text": "Take me to IDEA Lab"}).get_json()
            seen_states.add(r1["state"]["state"])
            st_a = wait_idle()
            self.assertEqual(st_a["current_node"], "idea_lab")
            self.assertEqual(st_a["active_path"], [])
            self.assertIn("Staying here until called", st_a["caption"])
            self.assertIn(st_a["heading"], cardinals)
            # Wait briefly to confirm no delayed auto-return to gate_2 fires
            time.sleep(0.2)
            st_a_later = self.client.get("/api/state").get_json()
            self.assertEqual(st_a_later["state"], "IDLE")
            self.assertEqual(st_a_later["current_node"], "idea_lab")
            self.assertNotIn("REPOSITION", seen_states)

            # 2. IDEA Lab (A) -> Library (B) directly without returning to Gate 2
            legs_run.clear()
            r2 = self.client.post("/api/ping", json={"node_id": "library_aiml"}).get_json()
            self.assertIn(r2["state"], ("DISPATCH", "IDLE"))
            st_b = wait_idle()
            self.assertEqual(st_b["current_node"], "library_aiml")
            self.assertIn(st_b["heading"], cardinals)
            self.assertTrue(legs_run)
            self.assertEqual(legs_run[0][0], "idea_lab")
            self.assertEqual(legs_run[-1][1], "library_aiml")
            self.assertNotIn("gate_2", {n for pair in legs_run for n in pair})

            # 3. Library (B) -> Admin Block (C) via escort command
            legs_run.clear()
            r3 = self.client.post("/api/talk", json={"text": "Take me to Admin Block"}).get_json()
            self.assertEqual(r3["destination"], "admin_block")
            st_c = wait_idle()
            self.assertEqual(st_c["current_node"], "admin_block")
            self.assertEqual(st_c["active_path"], [])
            self.assertIn("Staying here until called", st_c["caption"])
            self.assertIn(st_c["heading"], cardinals)
            self.assertTrue(legs_run)
            self.assertEqual(legs_run[0][0], "library_aiml")
            self.assertEqual(legs_run[-1][1], "admin_block")
            self.assertNotIn("gate_2", {n for pair in legs_run for n in pair})

    def test_reset_physically_returns_to_gate_2(self) -> None:
        """Reset must physically drive back to Gate 2 via move_segment instead of teleporting."""
        from unittest.mock import patch

        fsm = self.app.config["FSM"]
        legs_run: list[tuple[str, str]] = []

        def tracked_move(seg: dict, stop_event=None) -> bool:
            legs_run.append((seg["from"], seg["to"]))
            fsm.driver.set_position(
                seg["to"],
                float(seg["to_xy"][0]),
                float(seg["to_xy"][1]),
                float(seg["heading"]),
            )
            return True

        def wait_idle(timeout: float = 3.0) -> dict:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                st = self.client.get("/api/state").get_json()
                if st["state"] == "IDLE":
                    return st
                time.sleep(0.02)
            self.fail(f"FSM did not reach IDLE within {timeout}s; last={st['state']}")

        # Place bot at idea_lab (away from gate_2)
        idea_info = fsm.navigator.nodes["idea_lab"]
        fsm.driver.set_position("idea_lab", float(idea_info["x"]), float(idea_info["y"]), 270.0)

        # /api/stop must halt in place without moving back to gate_2
        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move):
            stop_st = self.client.post("/api/stop").get_json()
            self.assertEqual(stop_st["state"], "IDLE")
            self.assertEqual(stop_st["current_node"], "idea_lab")
            self.assertEqual(legs_run, [])

        # /api/reset must physically navigate from idea_lab -> gate_2 via shortest-path backstep
        # facing West (270°), opposite travel direction East (90°).
        segs_run: list[dict] = []
        seen_journey_meta: list[tuple[str | None, str]] = []

        def tracked_move_with_seg(seg: dict, stop_event=None) -> bool:
            st_now = fsm.get_state()
            seen_journey_meta.append((st_now.get("journey_type"), st_now.get("journey_motion")))
            segs_run.append(dict(seg))
            return tracked_move(seg, stop_event)

        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move_with_seg):
            res = self.client.post("/api/reset").get_json()
            self.assertIn(res["state"], ("REPOSITION", "IDLE"))
            final = wait_idle()
            self.assertEqual(final["current_node"], "gate_2")
            self.assertEqual(final["heading"], 270.0)
            self.assertEqual(final["active_path"], [])
            self.assertIsNone(final["journey_type"])
            self.assertEqual(final["journey_motion"], "forward")
            self.assertTrue(legs_run)
            self.assertEqual(legs_run[0][0], "idea_lab")
            self.assertEqual(legs_run[-1][1], "gate_2")
            self.assertTrue(seen_journey_meta)
            self.assertTrue(all(jt == "reset_return" and jm == "backward" for jt, jm in seen_journey_meta))
            # All travel segments must be backward with nose heading opposite travel_heading
            travel_segs = [s for s in segs_run if s.get("distance_m", 0.0) > 0.0]
            self.assertTrue(travel_segs)
            for s in travel_segs:
                self.assertEqual(s.get("motion"), "backward")
                self.assertEqual(s.get("heading"), (s.get("travel_heading") + 180.0) % 360.0)
            # Final segment arrives at gate_2 facing West (270° W)
            final_seg = segs_run[-1]
            self.assertEqual(final_seg["to"], "gate_2")
            self.assertEqual(final_seg["heading"], 270.0)

        # Normal escort and dispatch journeys must set motion == "forward"
        segs_run.clear()
        seen_journey_meta.clear()
        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move_with_seg):
            esc = self.client.post("/api/talk", json={"text": "Take me to IDEA Lab"}).get_json()
            self.assertIn(esc["state"]["state"], ("ESCORT", "ARRIVAL", "IDLE"))
            wait_idle()
            self.assertTrue(seen_journey_meta)
            self.assertTrue(all(jt == "escort" and jm == "forward" for jt, jm in seen_journey_meta))
            self.assertTrue(all(s.get("motion") == "forward" for s in segs_run if s.get("distance_m", 0.0) > 0.0))

        segs_run.clear()
        seen_journey_meta.clear()
        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move_with_seg):
            disp = self.client.post("/api/ping", json={"node_id": "library_aiml"}).get_json()
            self.assertIn(disp["state"], ("DISPATCH", "IDLE"))
            wait_idle()
            self.assertTrue(seen_journey_meta)
            self.assertTrue(all(jt == "dispatch" and jm == "forward" for jt, jm in seen_journey_meta))
            self.assertTrue(all(s.get("motion") == "forward" for s in segs_run if s.get("distance_m", 0.0) > 0.0))

        # Reset while already at gate_2 facing outward (90° E Savalanga road) must rotate in place to 270° W
        g2_info = fsm.navigator.nodes["gate_2"]
        fsm.driver.set_position("gate_2", float(g2_info["x"]), float(g2_info["y"]), 90.0)
        segs_run.clear()
        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move_with_seg):
            turn_res = self.client.post("/api/reset").get_json()
            self.assertIn(turn_res["state"], ("REPOSITION", "IDLE"))
            turned = wait_idle()
            self.assertEqual(turned["current_node"], "gate_2")
            self.assertEqual(turned["heading"], 270.0)
            self.assertEqual(len(segs_run), 1)
            self.assertEqual(segs_run[0]["distance_m"], 0.0)
            self.assertEqual(segs_run[0]["heading"], 270.0)

        # Reset while already at gate_2 facing campus (270° W) stays IDLE with no movement
        legs_run.clear()
        with patch.object(fsm.driver, "move_segment", side_effect=tracked_move):
            same = self.client.post("/api/reset").get_json()
            self.assertEqual(same["state"], "IDLE")
            self.assertEqual(same["current_node"], "gate_2")
            self.assertEqual(same["heading"], 270.0)
            self.assertEqual(legs_run, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
