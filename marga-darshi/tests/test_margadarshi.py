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
from core.brain import CampusBrain
from core.hotspot import HotspotEngine
from core.navigator import CampusNavigator
from hal.sim_driver import SimRobotDriver
from pi_motor_bridge import ArduinoSerialBridge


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

        acc = self.brain.understand("Yes, tell me", current_node="gate_2", awaiting_info_offer=True)
        self.assertEqual(acc["intent"], "accept_info")

        dec = self.brain.understand("No thanks", current_node="gate_2", awaiting_info_offer=True)
        self.assertEqual(dec["intent"], "decline_info")

    def test_hotspot_scoring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hs = HotspotEngine(navigator=self.nav, demand_log_path=Path(tmp) / "demand.json")
            hs.record_request("idea_lab")
            hs.record_request("idea_lab")
            report = hs.score_all("gate_2")
            self.assertIn("winner", report)
            self.assertGreater(len(report["ranked"]), 0)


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

    def test_pi_bridge_mock_accepts_all_directions(self) -> None:
        bridge = ArduinoSerialBridge(port=None, baud=115200, mock=True)
        for cmd in ("F:200:175", "B:200:175", "L:200:190", "R:200:190", "PAUSE", "RESUME", "S"):
            resp = bridge.send_cmd(cmd)
            self.assertTrue(resp["ok"], msg=f"Failed on {cmd}")
        bridge.close()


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

    def test_in_transit_info_offer_decision_loop_and_fine_tuning(self) -> None:
        # 1. Long journey (gate_2 -> library_aiml, ~10.0s) should offer detailed visitor info
        self.client.post("/api/talk", json={"text": "Where is Library?"})
        escort_res = self.client.post("/api/talk", json={"text": "Yes"}).get_json()
        self.assertTrue(escort_res["state"]["awaiting_info_offer"])
        self.assertEqual(escort_res["state"]["info_offer_tier"], "detailed")

        # Accept offer -> delivers useful visitor info (amenities/office/contact) in EN & KN
        info_res = self.client.post("/api/talk", json={"text": "Yes, tell me"}).get_json()
        self.assertEqual(info_res["intent"], "accept_info")
        self.assertFalse(info_res["state"]["awaiting_info_offer"])
        self.assertIn("Central Library", info_res["english_reply"])
        self.assertEqual(info_res["state"]["caption_kn"], info_res["kannada_reply"])

        # 2. Reset and test declining info offer does not cancel escort
        self.client.post("/api/reset")
        self.client.post("/api/talk", json={"text": "Where is Library?"})
        self.client.post("/api/talk", json={"text": "Yes"})
        dec_res = self.client.post("/api/talk", json={"text": "No thanks"}).get_json()
        self.assertEqual(dec_res["intent"], "decline_info")
        self.assertFalse(dec_res["state"]["awaiting_info_offer"])
        self.assertIn(dec_res["state"]["state"], ("ESCORT", "ARRIVAL"))

        # 3. Short journey (gate_2 -> j_front_2, 1 edge < 5.0s) should skip info offer
        self.client.post("/api/reset")
        fsm = self.app.config["FSM"]
        should_offer, tier = fsm._decide_info_offer("j_front_2", 3.0)
        self.assertFalse(should_offer)
        should_offer_short, tier_short = fsm._decide_info_offer("admin_block", 3.0)
        self.assertFalse(should_offer_short)
        self.assertEqual(tier_short, "skip_short")
        should_offer_brief, tier_brief = fsm._decide_info_offer("admin_block", 7.5)
        self.assertTrue(should_offer_brief)
        self.assertEqual(tier_brief, "brief")

        # 4. Direct FAQ button query returns visitor info for current/pending node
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
