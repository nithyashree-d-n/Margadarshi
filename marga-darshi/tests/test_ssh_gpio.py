import ast
from pathlib import Path
import queue
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pi_gpio_bridge as bridge
from hal.ssh_gpio_driver import SshGpioDriver


class TestBridge(unittest.TestCase):
    def test_legacy_syntax(self):
        ast.parse((ROOT / 'pi_gpio_bridge.py').read_text(), feature_version=(3, 5))

    def test_watchdog(self):
        inbox = queue.Queue()
        gpio = Mock()
        motors = bridge.Motors(gpio)
        inbox.put('left 130')
        with patch.object(bridge, 'WATCHDOG', 0.03):
            bridge.serve(motors, inbox)
        self.assertIsNone(motors.current)
        gpio.PWM.return_value.ChangeDutyCycle.assert_called_with(0)
        gpio.cleanup.assert_called_once()

    def test_invalid_command_and_eof(self):
        for bad in ['right 256', 'bad', '']:
            inbox = queue.Queue()
            inbox.put('forward 140')
            inbox.put(bad)
            motors = bridge.Motors(None)
            if bad:
                with self.assertRaises(ValueError):
                    bridge.serve(motors, inbox)
            else:
                bridge.serve(motors, inbox)
            self.assertIsNone(motors.current)

    def test_laptop_to_pi_process(self):
        from app import create_app
        popen = subprocess.Popen

        def launch(cmd, **kwargs):
            self.assertEqual(cmd[0], 'ssh')
            self.assertNotIn('--live', cmd)
            return popen([sys.executable, '-u', str(ROOT / 'pi_gpio_bridge.py')], **kwargs)

        with patch('hal.ssh_gpio_driver.subprocess.Popen', side_effect=launch):
            app = create_app(mock_llm=True, driver_mode='ssh-gpio', enable_tts=False)
            fsm = app.config['FSM']
            self.addCleanup(fsm.shutdown)
            self.assertIsInstance(fsm.driver, SshGpioDriver)
            client = app.test_client()
            res = client.post('/api/manual', json={'direction':'right', 'duration_ms':1000})
            self.assertEqual(res.status_code, 200)
            time.sleep(0.65)
            self.assertGreater(fsm.driver.get_telemetry()['motor_pwm'], 0)
            self.assertIsNone(fsm.driver._process.poll())
            client.post('/api/manual', json={'direction':'stop'})
            self.assertEqual(fsm.driver.get_telemetry()['motor_pwm'], 0)
            fsm.driver.manual_drive('left', 1500)
            fsm.driver._process.kill()
            time.sleep(0.55)
            self.assertTrue(fsm.driver._failed)
            self.assertEqual(fsm.driver.get_telemetry()['motor_pwm'], 0)
            res2 = client.post('/api/manual', json={'direction':'forward', 'duration_ms':200})
            self.assertEqual(res2.status_code, 200)
            self.assertFalse(fsm.driver._failed)
            self.assertGreater(fsm.driver.get_telemetry()['motor_pwm'], 0)
