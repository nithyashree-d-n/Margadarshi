"""Automated unit & integration tests for Marga-Darshi (no hardware required)."""

from __future__ import annotations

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

    def test_latest_map_has_30_nodes_and_all_reachable(self) -> None:
        self.assertEqual(len(self.nav.nodes), 30)
        for node_id in self.nav.nodes:
            path, dist, _ = self.nav.find_path("gate_2", node_id)
            self.assertGreaterEqual(len(path), 1)
            self.assertGreaterEqual(dist, 0.0)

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

    def test_exact_turn_angles_and_proportional_gpio_phases(self) -> None:
        self.assertEqual(compute_turn_angle(270.0, 90.0), 180.0)
        self.assertEqual(compute_turn_angle(10.0, 350.0), -20.0)
        self.assertEqual(compute_turn_angle(350.0, 10.0), 20.0)

        route = self.nav.build_route("gate_2", "idea_lab", current_heading=270.0)
        self.assertGreaterEqual(len(route.segments), 2)
        last_seg = route.segments[-1].to_dict()
        self.assertAlmostEqual(last_seg["turn_deg"], 38.4, places=1)

        phase, delta = GpioRobotDriver._compute_turn_phase(last_seg)
        self.assertIsNotNone(phase)
        self.assertEqual(phase[0], "right")
        expected_ms = round(38.4 / 90.0 * config.TURN_RIGHT_90_MS)
        self.assertEqual(phase[1], expected_ms)
        self.assertAlmostEqual(delta, 38.4, places=1)
        self.assertTrue(config.GPIO_REAL_DISTANCE)

    def test_routes_stay_inside_campus_not_main_road(self) -> None:
        route = self.nav.build_route("gate_2", "admin_block", current_heading=270.0)
        self.assertEqual(route.path, ["gate_2", "j_front_2", "j_front_3", "admin_block"])
        for node_id in self.nav.nodes:
            if node_id in {"gate_3", "gate_4"}:
                continue
            path, _, _ = self.nav.find_path("gate_2", node_id)
            self.assertNotIn("gate_3", path)
            self.assertNotIn("gate_4", path)


class TestSimDriverAndPiBridge(unittest.TestCase):
    def test_sim_manual_drive_updates_pose(self) -> None:
        drv = SimRobotDriver(start_node="gate_2", start_xy=(50.0, 50.0), start_heading=0.0)
        drv.manual_drive("forward", duration_ms=250, pwm=175)
        time.sleep(0.32)
        tel = drv.get_telemetry()
        self.assertLess(tel["y"], 50.0)  # Heading 0 (North) decreases Y in SVG

        drv.manual_drive("right", duration_ms=250, pwm=175)
        time.sleep(0.32)
        tel2 = drv.get_telemetry()
        self.assertGreater(tel2["heading"], 0.0)

        drv.manual_drive("backward", duration_ms=200, pwm=175)
        time.sleep(0.25)
        drv.manual_drive("stop")
        self.assertEqual(drv.get_telemetry()["motor_pwm"], 0)


class TestFlaskAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(mock_llm=True, driver_mode="sim", enable_tts=False, arrival_dwell_s=0.1)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.app.config["FSM"].shutdown()

    def test_ui_and_map_endpoints(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"dpad-stop", r.data)
        self.assertIn(b"obs-btn", r.data)
        self.assertIn(b"caption-kn", r.data)
        self.assertIn(b"mobile-tabs", r.data)
        self.assertIn(b"faq-chips", r.data)

        st = self.client.get("/api/state").get_json()
        self.assertIn("caption", st)
        self.assertIn("caption_kn", st)
        self.assertTrue(st["caption_kn"])

        m = self.client.get("/api/map").get_json()
        self.assertEqual(len(m["nodes"]), 30)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
