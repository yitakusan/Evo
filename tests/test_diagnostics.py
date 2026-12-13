"""崩溃日志轮转、窗口日志转发、本机面板异常和脚本上报。"""

import faulthandler
import json
import logging
import pickle
import queue
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask, abort, render_template_string

import _bootstrap

_bootstrap.ensure_path(_bootstrap.CODE)
import evo_logging
import panel_errors


class Diagnostics(unittest.TestCase):
    def test_rollover(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "evo.log"
            handler = evo_logging.FaultLogHandler(path, maxBytes=80, backupCount=1, encoding="utf-8")
            try:
                handler.enable_faults()
                self.assertTrue(faulthandler.is_enabled())
                with patch.object(faulthandler, "enable", wraps=faulthandler.enable) as enable:
                    handler.doRollover()
                    enable.assert_called_once_with(file=handler.stream, all_threads=True)
                self.assertTrue(faulthandler.is_enabled())
                self.assertTrue(path.with_suffix(".log.1").exists())
            finally:
                handler.close()
            self.assertFalse(faulthandler.is_enabled())

    def test_forward(self):
        messages = queue.Queue()
        with evo_logging.forward_logs(messages, "window-log"):
            try:
                raise ValueError("render failed")
            except ValueError:
                logging.getLogger("evo").exception("窗口异常")
        kind, record = pickle.loads(pickle.dumps(messages.get_nowait()))
        self.assertEqual(kind, "window-log")
        self.assertIn("ValueError: render failed", record.msg)
        self.assertTrue(messages.empty())

    def setUp(self):
        app = Flask(__name__)
        app.config["TOKEN"] = "local_token"
        panel_errors.register(app)

        @app.get("/fail")
        def fail():
            raise RuntimeError("render failed")

        @app.get("/denied")
        def denied():
            abort(403)

        self.client = app.test_client()

    def test_flask(self):
        with self.assertLogs("evo", level="ERROR") as logs, patch.object(self.client.application, "log_exception"):
            response = self.client.get("/fail?token=private")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn(b"render failed", response.data)
            self.assertEqual(self.client.get("/denied").status_code, 403)
            self.assertEqual(self.client.get("/missing").status_code, 404)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("RuntimeError: render failed", logs.output[0])
        self.assertNotIn("private", logs.output[0])

    @unittest.skipUnless(shutil.which("node"), "需要 Node.js")
    def test_template_reports(self):
        base = (_bootstrap.ROOT / "panel/templates/base.html").read_text(encoding="utf-8")
        head = base.split("<script>", 1)[1].split("</script>", 1)[0]
        with self.client.application.test_request_context("/denied?private"):
            script = render_template_string(head, token="local_token")
        js = r"""
const posts = [];
const window = {addEventListener(name, fn) { this[name] = fn; }};
function fetch(url, options) {
  posts.push([url, Object.fromEntries(options.body)]);
  return Promise.reject(new Error("offline"));
}
""" + script + r"""
window.onerror("TypeError: broken", "http://localhost/a.js?token=private", 12, 3);
window.unhandledrejection({reason: new Error("async failure")});
for (let i = 0; i < 20; i++) window.onerror('{"password":"private"}');
console.log(JSON.stringify(posts));
"""
        result = subprocess.run(["node", "-"], input=js, text=True, capture_output=True, check=True, timeout=10)
        posts = json.loads(result.stdout)
        self.assertEqual(len(posts), 10)
        with self.assertLogs("evo", level="ERROR") as logs:
            for url, body in posts:
                self.assertEqual(body["token"], "local_token")
                self.assertEqual(self.client.post(url, data=body).status_code, 204)
        self.assertIn("denied onerror TypeError: broken a.js:12:3", logs.output[0])
        self.assertIn("unhandledrejection async failure", logs.output[1])
        self.assertNotIn("private", str(logs.output))

    def test_browser(self):
        body = {"page": "home", "kind": "onerror", "message": "failure\nlocal_token", "location": "x.js?t=private"}
        with self.assertLogs("evo", level="ERROR") as logs:
            for _ in range(panel_errors.MAX_REPORTS):
                self.assertEqual(self.client.post("/page-error", data=body).status_code, 204)
            self.assertEqual(self.client.post("/page-error", data=body).status_code, 429)
        self.assertIn("home onerror failure *** x.js", logs.output[0])
        self.assertNotIn("private", logs.output[0])
        self.assertNotIn("\n", logs.output[0])


def main():
    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Diagnostics)).wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
