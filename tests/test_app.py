import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
import uvicorn

sys.path.insert(0, str(Path(__file__).parent.parent))

import app
import db
from models import JobListing


class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        patcher = patch.object(db, "DB_PATH", Path(tmp.name) / "jobs.db")
        patcher.start()
        cls.addClassCleanup(patcher.stop)

        cls.server = uvicorn.Server(uvicorn.Config(app.app, port=0, log_level="error"))
        thread = threading.Thread(target=cls.server.run, daemon=True)
        thread.start()
        deadline = time.time() + 10
        while not cls.server.started:
            assert time.time() < deadline, "server did not start"
            time.sleep(0.05)
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(setattr, cls.server, "should_exit", True)
        port = cls.server.servers[0].sockets[0].getsockname()[1]
        cls.url = f"http://127.0.0.1:{port}"
        db.save_job(JobListing(id="1", company="X", title="t", location="India", url="u", score=80))

    def test_pages_and_data(self):
        for path in [*app.PAGES, "/static/app.js", "/static/style.css", "/api/sources"]:
            self.assertEqual(requests.get(self.url + path).status_code, 200, path)
        self.assertEqual(requests.get(self.url + "/api/companies").json()["companies"],
                         [{"company": "X", "jobs": 1}])

    def test_idle_server_is_told_to_stop(self):
        server = type("Server", (), {"should_exit": False})()
        app.idle_watchdog(server, idle_minutes=2, tick=0)
        self.assertTrue(server.should_exit)

    def test_other_websites_cannot_change_data(self):
        status = f"{self.url}/api/jobs/x::1/status"
        body = {"status": "applied"}
        ours = {"X-Job-Radar": "1"}
        self.assertEqual(requests.post(f"{self.url}/api/cleanup?days=1").status_code, 403)
        self.assertEqual(requests.post(status, json=body).status_code, 403)
        rebound = requests.get(self.url + "/api/jobs", headers={"Host": "evil.example"})
        self.assertEqual(rebound.status_code, 400)
        self.assertEqual(requests.post(status, json={"status": "bad"}, headers=ours).status_code, 422)
        self.assertEqual(requests.post(status, json=body, headers=ours).status_code, 200)


if __name__ == "__main__":
    unittest.main()
