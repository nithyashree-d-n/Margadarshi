"""Exercise actual gpiozero devices on virtual Raspberry Pi pins."""
import sys
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from gpiozero.pins.mock import MockFactory, MockPWMPin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config
from hal.gpio_driver import GpioRobotDriver


SEGMENT = dict(to="b", from_xy=(0, 0), to_xy=(3, 4), heading=90, distance_m=1)
SEGMENT["from"] = "a"


class TestGPIO(unittest.TestCase):
    def setUp(self):
        self.factory = MockFactory(pin_class=MockPWMPin)
        self.driver = GpioRobotDriver(pin_factory=self.factory)
        self.addCleanup(self.driver.close)

    def pins(self):
        return tuple(self.factory.pin(pin).state for pin in (17, 27, 22, 23, 12, 13))

    def wait_for(self, condition):
        deadline = time.monotonic() + 1
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)

    def test_manual_outputs_and_stop(self):
        self.assertFalse(any(self.pins()))
        for direction, bits in [('forward', '1010'), ('backward', '0101'),
                                ('left', '0110'), ('right', '1001')]:
            self.driver.manual_drive(direction, pwm=150)
            self.assertEqual(self.pins(), tuple(map(int, bits)) + (150/255, 150/255))
        self.driver.manual_drive('stop')
        self.assertFalse(any(self.pins()))

    def test_manual_expiry_override_and_clamping(self):
        self.driver.manual_drive('forward', 30)
        self.wait_for(lambda: not any(self.pins()))
        self.driver.manual_drive('left', 30)
        self.driver.manual_drive('right', 9000, 300)
        time.sleep(.06)
        self.assertEqual(self.pins(), (1, 0, 0, 1, 1, 1))
        self.driver.manual_drive('forward', pwm=0)
        self.assertFalse(any(self.pins()))

    def test_reset_and_shutdown(self):
        self.driver.manual_drive('left')
        self.driver.set_position('gate', 5, 7)
        self.assertFalse(any(self.pins()))
        self.driver.manual_drive('forward')
        self.driver.close()
        self.driver.manual_drive('right')
        self.assertFalse(any(self.pins()))

    def test_alerts_block_manual(self):
        self.driver.manual_drive('forward')
        self.driver.set_obstacle(True)
        self.assertFalse(any(self.pins()))
        self.driver.set_user_far(True)
        self.driver.set_obstacle(False)
        self.driver.manual_drive('left')
        self.assertFalse(any(self.pins()))
        self.driver.set_user_far(False)
        self.assertFalse(any(self.pins()))

    @patch.object(config, "compute_forward_ms", return_value=60)
    @patch.object(config, "TURN_LEFT_90_MS", 40)
    def test_turn_then_advance(self, _):
        self.driver.set_position("a", 0, 0, heading=180.0)
        with patch.object(self.driver, "_drive", wraps=self.driver._drive) as drive:
            self.assertTrue(self.driver.move_segment(dict(SEGMENT, turn="left")))
            self.assertEqual([call.args[0] for call in drive.call_args_list], ["left", "forward"])
        self.assertFalse(any(self.pins()))
        state = self.driver.get_telemetry()
        self.assertEqual((state["current_node"], state["segment_progress"]), ("b", 1))

    @patch.object(config, "compute_forward_ms", return_value=80)
    def test_move_segment_backward_pins_and_pose(self, _):
        self.driver.set_position("j_front_2", 74.33, 58.0, heading=270.0)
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
        }
        observed_pins = []
        done = threading.Event()
        results = []

        def run():
            try:
                results.append(self.driver.move_segment(seg))
            finally:
                done.set()

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        while not done.is_set():
            p = self.pins()
            if p[4] > 0:
                observed_pins.append(p[:4])
            time.sleep(0.005)
        worker.join(1)
        self.assertEqual(results, [True])
        self.assertTrue(observed_pins, "Expected motor enable active during backstep")
        # Exclude active short-brake (1, 1, 1, 1) applied at segment end
        drive_pins = [bits for bits in observed_pins if bits != (1, 1, 1, 1)]
        self.assertTrue(drive_pins, f"Expected backward drive pins, got only: {observed_pins}")
        self.assertTrue(all(bits == (0, 1, 0, 1) for bits in drive_pins), f"Unexpected drive pins: {drive_pins}")
        state = self.driver.get_telemetry()
        self.assertEqual(state["current_node"], "gate_2")
        self.assertAlmostEqual(state["x"], 94.67, places=1)
        self.assertAlmostEqual(state["y"], 58.0, places=1)
        self.assertEqual(state["heading"], 270.0)
        self.assertEqual(state["segment_progress"], 1.0)

    @patch.object(config, "compute_forward_ms", return_value=40)
    @patch.object(config, "TURN_RIGHT_90_MS", 120)
    @patch.object(config, "TURN_LEFT_90_MS", 120)
    @patch.object(config, "TURN_180_MS", 220)
    def test_quantized_90_turn_angle(self, *_):
        from hal.base_driver import quantize_turn_90, snap_heading_90

        # Exact perpendicular quantization: no diagonal 40°/60° turns
        self.assertEqual(quantize_turn_90(38.4), 0.0)
        self.assertEqual(quantize_turn_90(40.0), 0.0)
        self.assertEqual(quantize_turn_90(45.0), 90.0)
        self.assertEqual(quantize_turn_90(60.0), 90.0)
        self.assertEqual(quantize_turn_90(-40.0), 0.0)
        self.assertEqual(quantize_turn_90(-60.0), -90.0)
        self.assertEqual(quantize_turn_90(150.0), 180.0)
        self.assertEqual(quantize_turn_90(-180.0), 180.0)
        self.assertEqual(snap_heading_90(40.0), 0.0)
        self.assertEqual(snap_heading_90(60.0), 90.0)
        self.assertEqual(snap_heading_90(210.0), 180.0)
        self.assertEqual(snap_heading_90(310.0), 270.0)

        # Diagonal <45° produces no turn phase; >=45° snaps to exact 90° calibrated duration
        phase_small, delta_small = GpioRobotDriver._compute_turn_phase({"turn_deg": 40.0})
        self.assertIsNone(phase_small)
        self.assertEqual(delta_small, 0.0)

        phase_45, delta_45 = GpioRobotDriver._compute_turn_phase({"turn": "right", "turn_deg": 45.0})
        self.assertEqual(phase_45, ("right", 120, config.TURN_PWM))
        self.assertEqual(delta_45, 90.0)

        phase_60, delta_60 = GpioRobotDriver._compute_turn_phase({"turn_deg": -60.0})
        self.assertEqual(phase_60, ("left", 120, config.TURN_PWM))
        self.assertEqual(delta_60, -90.0)

        phase_180, delta_180 = GpioRobotDriver._compute_turn_phase({"turn_deg": 150.0})
        self.assertEqual(phase_180, ("right", 220, config.TURN_PWM))
        self.assertEqual(delta_180, 180.0)

        self.driver.set_position("a", 0, 0, heading=270.0)
        self.assertTrue(self.driver.move_segment(dict(SEGMENT, heading=315.0, turn="right", turn_deg=45.0)))
        self.assertEqual(self.driver.get_telemetry()["heading"], 0.0)

        self.driver.set_position("a", 0, 0, heading=0.0)
        self.assertTrue(self.driver.move_segment(dict(SEGMENT, heading=60.0, turn_deg=60.0)))
        self.assertEqual(self.driver.get_telemetry()["heading"], 90.0)

    def test_pause_resume_cancel_and_override(self):
        for override in (False, True):
            cancel = threading.Event()
            results = []
            def run():
                results.append(self.driver.move_segment(SEGMENT, cancel))
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            self.wait_for(lambda: self.pins()[4] > 0)
            self.driver.set_obstacle(True)
            self.assertFalse(any(self.pins()))
            self.driver.set_obstacle(False)
            self.wait_for(lambda: self.pins()[4] > 0)
            if override:
                self.driver.manual_drive("backward", 1000)
            else:
                cancel.set()
            worker.join(1)
            self.assertEqual(results, [False])
            self.assertEqual(bool(self.pins()[4]), override)
            self.assertIsNone(self.driver.get_telemetry()["target_node"])

    def test_partial_write_failure(self):
        enable = self.driver._enables[1]
        write = enable._write

        def fail_on_enable(value):
            if value:
                raise OSError("simulated ENB failure")
            write(value)

        with patch.object(enable, "_write", side_effect=fail_on_enable):
            with self.assertRaises(OSError):
                self.driver.manual_drive("forward")
        self.assertFalse(any(self.pins()))

    def test_gpio_demo_distance(self):
        self.assertEqual(config.compute_forward_ms(150, real_distance=False), 2000)
        self.assertGreater(config.compute_forward_ms(150, real_distance=True), 2000)

    def test_flask_gpio_mode(self):
        from app import create_app
        from gpiozero import Device

        with patch.object(Device, 'pin_factory', MockFactory(pin_class=MockPWMPin)):
            app = create_app(mock_llm=True, driver_mode="gpio", enable_tts=False)
            fsm = app.config["FSM"]
            try:
                self.assertIsInstance(fsm.driver, GpioRobotDriver)
                client = app.test_client()
                state = client.post("/api/manual", json={"direction": "forward"}).get_json()
                self.assertEqual(state["motor_pwm"], config.PWM_CRUISE)
                self.assertIsNone(state["front_cm"])
                state = client.post("/api/stop").get_json()
                self.assertEqual(state["motor_pwm"], 0)
            finally:
                fsm.shutdown()
