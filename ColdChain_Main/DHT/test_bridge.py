import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from django.test import SimpleTestCase

spec = importlib.util.spec_from_file_location("mqtt_bridge", Path(__file__).resolve().parent.parent / "scripts" / "mqtt_bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class Target:
    def __init__(self, statuses):
        self.statuses, self.calls = list(statuses), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.calls.append((self.headers.get("X-Sensor-Key"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(outer.statuses.pop(0) if outer.statuses else 201)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/post/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class BridgeTests(SimpleTestCase):
    def test_parse(self):
        self.assertEqual(bridge.parse(b'{"temperature": 5, "humidity": 40}')[0], {"temperature": 5.0, "humidity": 40.0})
        for bad in (b"x", b"[]", b'{"temperature": 5}', b'{"temperature": "5", "humidity": 4}',
                    b'{"temperature": true, "humidity": 4}', b'{"temperature": NaN, "humidity": 4}',
                    b'{"temperature": 5, "humidity": 120}'):
            self.assertIsNone(bridge.parse(bad)[0], bad)

    def test_invalid_reading_is_forwarded(self):
        values, error = bridge.parse(b'{"device_id": "F1", "temperature": null, "humidity": null, "sensor_ok": false}')
        self.assertEqual((values["sensor_ok"], values["device_id"], error), (False, "F1", None))

    def test_forward_sends_key_and_json(self):
        target = Target([201])
        self.addCleanup(target.stop)
        ok, text = bridge.forward({"temperature": 5.0, "humidity": 40.0}, target.url, "k1", sleep=lambda s: None)
        self.assertEqual((ok, text), (True, "HTTP 201"))
        self.assertEqual(target.calls, [("k1", {"temperature": 5.0, "humidity": 40.0})])

    def test_retries_on_server_error_but_not_on_client_error(self):
        flaky = Target([503, 503, 201])
        self.addCleanup(flaky.stop)
        self.assertTrue(bridge.forward({"temperature": 5.0, "humidity": 40.0}, flaky.url, "k", sleep=lambda s: None)[0])
        self.assertEqual(len(flaky.calls), 3)
        wrong_key = Target([403])
        self.addCleanup(wrong_key.stop)
        ok, text = bridge.forward({"temperature": 5.0, "humidity": 40.0}, wrong_key.url, "bad", sleep=lambda s: None)
        self.assertFalse(ok)
        self.assertIn("403", text)
        self.assertEqual(len(wrong_key.calls), 1)

    def test_gives_up_when_server_unreachable(self):
        ok, text = bridge.forward({"temperature": 5.0, "humidity": 40.0}, "http://127.0.0.1:9/post/", "k", sleep=lambda s: None)
        self.assertFalse(ok)
        self.assertIn("PERDUE", text)
