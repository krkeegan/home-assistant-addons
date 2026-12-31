import runpy
import ssl
import unittest
from pathlib import Path
from unittest.mock import Mock, call, mock_open, patch


START = Path(__file__).resolve().parents[1] / 'alarmdecodermqtt' / 'start.py'
OPTIONS = '{"mqtt_broker":{"mqtt_addr":"broker","mqtt_port":1883},"mqtt_topic":"ad"}'


class LoopStarted(Exception):
    """Stop startup before it opens the AlarmDecoder device."""


@patch('time.sleep')
class MQTTStartupTest(unittest.TestCase):
    def setUp(self):
        paho = Mock()
        mqtt = paho.mqtt.client
        mqtt.MQTT_ERR_SUCCESS = 0
        self.client = mqtt.Client.return_value
        self.client.loop_start.side_effect = LoopStarted
        modules = {
            'alarmdecoder': Mock(), 'alarmdecoder.devices': Mock(),
            'paho': paho, 'paho.mqtt': paho.mqtt, 'paho.mqtt.client': mqtt,
        }
        options = mock_open(read_data=OPTIONS)
        with patch.dict('sys.modules', modules), patch('builtins.open', options):
            self.main = runpy.run_path(str(START))['main']

    def test_ready_broker(self, sleep):
        self.client.connect.return_value = 0
        with self.assertRaises(LoopStarted):
            self.main()
        self.client.connect.assert_called_once_with('broker', 1883, 60)
        sleep.assert_not_called()

    def test_late_broker(self, sleep):
        self.client.connect.side_effect = [ConnectionRefusedError, TimeoutError, 0]
        with self.assertRaises(LoopStarted):
            self.main()
        self.assertEqual(self.client.connect.call_args_list,
                         [call('broker', 1883, 60)] * 3)
        self.assertEqual(sleep.call_args_list, [call(5), call(5)])

    def test_connect_returns_error(self, sleep):
        self.client.connect.side_effect = [7, 0]  # MQTT_ERR_CONN_LOST, then success
        with self.assertRaises(LoopStarted):
            self.main()
        self.assertEqual(self.client.connect.call_count, 2)
        sleep.assert_called_once_with(5)

    def test_unavailable_broker(self, sleep):
        self.client.connect.side_effect = ConnectionRefusedError
        self.main()
        self.assertEqual(self.client.connect.call_count, 7)
        self.assertEqual(sleep.call_args_list, [call(5)] * 6)
        self.client.loop_start.assert_not_called()

    def test_configuration_errors_stop_immediately(self, sleep):
        for error in (ValueError, ssl.SSLCertVerificationError):
            with self.subTest(error=error):
                self.client.connect.reset_mock()
                self.client.connect.side_effect = error
                self.main()
                self.client.connect.assert_called_once()
                sleep.assert_not_called()
                self.client.loop_start.assert_not_called()
