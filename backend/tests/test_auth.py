import _backend
import json
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
import auth
import gleisplan
import server
import live_stream


class Access(unittest.TestCase):
    def setUp(self):
        self.now = 100
        clock = patch.object(auth, "time")
        clock.start().monotonic.side_effect = lambda: self.now
        self.addCleanup(clock.stop)
        sessions = patch.object(server, "sessions", auth.Sessions("test"))
        sessions.start()
        self.addCleanup(sessions.stop)
        api = self.start(server.Api)

        class Viewer(gleisplan.Handler):
            api_port = api.server_port

        self.port = self.start(Viewer).server_port

    def start(self, handler):
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=http.serve_forever, args=(.03,), daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        return http

    def call(self, path, key="", origin=None, **data):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        headers = {"Origin": origin or f"http://127.0.0.1:{self.port}", "X-Rails-Key": key}
        body = None if path == "auth/session" else json.dumps(data)
        conn.request("POST" if body else "GET", "/api/v1/" + path, body, headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        return res.status, json.loads(raw) if raw.startswith(b"{") else {}

    def test_idle(self):
        a,b = [self.call("auth/login", password="test")[1]["key"] for _ in range(2)]
        self.assertNotEqual(a,b)
        self.now += 1799
        with patch.object(server, "issue", return_value=(202, "ok")):
            self.assertEqual(self.call("drive", a, mode="keep")[1]["remaining"], 1)
            self.assertEqual(self.call("drive", b, mode="gear")[1]["remaining"], 1800)
        self.assertEqual(self.call("auth/session", a)[1]["remaining"], 1)
        self.now += 1
        self.assertEqual(self.call("drive", a, mode="stop")[0], 401)
        self.assertEqual(self.call("auth/session", b)[0], 200)
        server.sessions = auth.Sessions("test")
        self.assertEqual(self.call("auth/session", b)[0], 401)

    def test_denied(self):
        for route in ["drive", "switches", "shuttle"]:
            self.assertEqual(self.call(route)[0], 401)
        self.assertEqual(self.call("auth/login", origin="http://invalid", password="test")[0], 403)
        for _ in range(5):
            self.assertEqual(self.call("auth/login", password="wrong")[0], 401)
        self.assertEqual(self.call("auth/login", password="test")[0], 429)
        self.assertEqual(auth.Sessions().login("local", "")[0], 403)

    def test_public(self):
        sw = dict(worldId=1, control=True)
        frame = live_stream.packet((time.monotonic(), [], sw), lambda _: [], lambda: [])
        self.assertNotIn("key", json.loads(frame)["sw"])


if __name__ == "__main__":
    unittest.main()
