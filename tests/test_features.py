import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

import db
import main
from adapters import GenericGreenhouseAdapter, GenericLeverAdapter, QualcommAdapter
from matcher import extract_experience, score_job
from models import JobListing
from notifier import Notifier


def job(job_id="1", title="Backend Engineer", location="Bengaluru, India", **extra):
    return JobListing(id=job_id, company="X", title=title, location=location, url="u_v", **extra)


def response(payload=None, status=200):
    r = MagicMock(status_code=status)
    r.json.return_value = payload
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(response=r)
    return r


class TempDb(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(db, "DB_PATH", Path(tmp.name) / "jobs.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        db.init_db()

    def row(self, job_id="1"):
        with db.get_db() as conn:
            return dict(conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone())


@patch.object(QualcommAdapter, "PAUSE", 0)
class EightfoldTest(TempDb):
    def positions(self, start, count):
        return [{"id": i, "name": "Backend Engineer", "locations": ["Pune, India"],
                 "positionUrl": f"/careers/job/{i}"} for i in range(start, min(start + 10, count))]

    def test_reads_pages_and_descriptions_for_unseen_jobs(self):
        db.save_job(JobListing(id="0", company="Qualcomm", title="t", location="India", url="u"))
        detailed = []

        def get(url, params=None, **kwargs):
            if url.endswith("/search"):
                return response({"data": {"count": 12, "positions": self.positions(params["start"], 12)}})
            detailed.append(params["position_id"])
            return response({"data": {"jobDescription": "<p>Java</p>"}})

        with patch("adapters.eightfold.requests.get", get):
            jobs = QualcommAdapter().fetch_jobs()
        self.assertEqual(len(jobs), 12)
        self.assertEqual(jobs[1].full_description, "<p>Java</p>")
        self.assertEqual(jobs[1].url, "https://careers.qualcomm.com/careers/job/1")
        self.assertNotIn("0", detailed)

    def test_first_page_failure_raises_but_later_failure_keeps_results(self):
        with patch("adapters.eightfold.requests.get", return_value=response(status=429)):
            with self.assertRaises(requests.HTTPError):
                QualcommAdapter().fetch_jobs()

        def get(url, params=None, **kwargs):
            if url.endswith("/search") and params["start"] == 0:
                return response({"data": {"count": 30, "positions": self.positions(0, 30)}})
            return response(status=429)

        with patch("adapters.eightfold.requests.get", get):
            self.assertEqual(len(QualcommAdapter().fetch_jobs()), 10)


class DescriptionTest(unittest.TestCase):
    def test_greenhouse_html_is_unescaped(self):
        payload = {"jobs": [{"id": 1, "content": "&lt;p&gt;Java &amp;amp; Kafka&lt;/p&gt;"}]}
        with patch("adapters.greenhouse.requests.get", return_value=response(payload)):
            jobs = GenericGreenhouseAdapter("X", "x").fetch_jobs()
        self.assertEqual(jobs[0].full_description, "<p>Java &amp; Kafka</p>")

    def test_lever_includes_requirement_lists(self):
        payload = [{"id": "1", "descriptionPlain": "About",
                    "lists": [{"text": "Requirements", "content": "<li>Kafka</li>"}],
                    "additionalPlain": "Perks"}]
        with patch("adapters.lever.requests.get", return_value=response(payload)):
            text = GenericLeverAdapter("X", "x").fetch_jobs()[0].full_description
        for part in ("About", "Requirements", "Kafka", "Perks"):
            self.assertIn(part, text)

    def test_broken_board_raises(self):
        with patch("adapters.greenhouse.requests.get", return_value=response(status=404)):
            with self.assertRaises(requests.HTTPError):
                GenericGreenhouseAdapter("X", "x").fetch_jobs()


class ExperienceTest(unittest.TestCase):
    def test_extract(self):
        cases = {
            ("SDE (5-7) YOE", ""): 5,
            ("Software Engineer (3-5)", ""): 3,
            ("Product Engineer (1 to 3)", ""): 1,
            ("Engineer", "5+ years of professional software development experience."): 5,
            ("Engineer", "Experience: 4-6 years."): 4,
            ("Engineer", "3.5 years of experience"): 3,
            ("Engineer", "8+ years experience preferred\n2+ years of Java experience"): 2,
            ("Engineer", "We have built products for 15 years."): None,
            ("SDE 2", ""): None,
        }
        for (title, description), expected in cases.items():
            self.assertEqual(extract_experience(title, description)[0], expected, (title, description))
        self.assertEqual(extract_experience("Engineer (1 to 3)"), (1, 3))
        self.assertEqual(extract_experience("Engineer", "0-2 years of experience"), (0, 2))

    def test_shortfall_lowers_score(self):
        def score(years, candidate=3.0):
            text = f"<ul><li>{years}+ years of experience</li></ul>"
            return score_job(job(full_description=text), ["nomatch"], candidate)[0]

        self.assertEqual(score(2) - score(5), 20)
        self.assertEqual(score(5, candidate=6), score(2, candidate=6))

    def test_junior_roles_rank_lower(self):
        def score(title, text=""):
            return score_job(job(title=title, full_description=text), ["nomatch"], 3.0)[0]

        base = score("Software Engineer")
        self.assertEqual(base - score("Software Engineer", "0-2 years of experience"), 10)
        self.assertEqual(score("Software Engineer", "1-4 years of experience"), base)
        self.assertEqual(base - score("Software Engineer I"), 20)


class RescreenTest(TempDb):
    def test_lists_then_archives_only_new_rejected_jobs(self):
        db.save_job(job("1"))
        db.save_job(job("2", title="Engineering Manager"))
        db.save_job(job("3", title="Staff Engineer"), status="applied")
        self.assertEqual([j["job_id"] for j, _ in main.rescreen()], ["2"])
        self.assertEqual(self.row("2")["status"], "new")
        main.rescreen(apply=True)
        self.assertEqual([self.row(i)["status"] for i in "123"], ["new", "archived", "applied"])


@patch.dict("os.environ", {"TELEGRAM_ENABLED": "true", "TELEGRAM_BOT_TOKEN": "secret-token",
                           "TELEGRAM_CHAT_ID": "1", "DISCORD_ENABLED": "true",
                           "DISCORD_WEBHOOK_URL": "https://hook", "EMAIL_ENABLED": "false"})
@patch("notifier.time.sleep")
class AlertTest(TempDb):
    def test_only_the_failed_channel_is_retried(self, _sleep):
        notifier = Notifier({})
        db.save_job(job(), pending_alerts=notifier.channels())
        sent = []

        def post(url, **kwargs):
            sent.append(url)
            return response(status=500 if "telegram" in url else 200)

        with patch("notifier.requests.post", post), self.assertLogs("notifier") as logs:
            main.send_daily_alerts(notifier)
        self.assertEqual(self.row()["pending_alerts"], "telegram")
        self.assertNotIn("secret-token", "".join(logs.output))

        sent.clear()
        with patch("notifier.requests.post", return_value=response()) as ok:
            main.send_daily_alerts(notifier)
        self.assertEqual(ok.call_count, 1)
        self.assertNotIn("parse_mode", ok.call_args.kwargs["json"])
        self.assertEqual(db.get_pending_alerts(), [])

    def test_failed_channel_is_skipped_for_rest_of_cycle(self, _sleep):
        for i in "12":
            db.save_job(job(i), pending_alerts=["telegram"])
        with patch("notifier.requests.post", return_value=response(status=429)) as post, \
                self.assertLogs("notifier"):
            main.send_daily_alerts(Notifier({}))
        self.assertEqual(post.call_count, 1)
        self.assertEqual(len(db.get_pending_alerts()), 2)

    def test_sends_todays_best_eight_per_day(self, _sleep):
        for i in range(10):
            db.save_job(job(str(i), score=50 + i), pending_alerts=["telegram"])
        db.save_job(job("old", score=99, discovered_at="2020-01-01T00:00:00"), pending_alerts=["telegram"])
        with patch("notifier.requests.post", return_value=response()) as post:
            main.send_daily_alerts(Notifier({}))
            main.send_daily_alerts(Notifier({}))
        self.assertEqual(post.call_count, 8)
        self.assertEqual({r["job_id"] for r in db.get_pending_alerts()}, {"0", "1"})


class RecentOnlyTest(unittest.TestCase):
    def test_every_source_date_format(self):
        now = datetime(2026, 11, 29, 20, 0).astimezone()
        ago = now - timedelta(hours=23)
        recent = [ago.isoformat(), str(int(ago.timestamp() * 1000)), "2026-11-28",
                  "2026-11-28T00:00:00.000+0000", "November 28, 2026"]
        old = [(now - timedelta(hours=25)).isoformat(), "2026-11-27",
               "2026-11-27T00:00:00.000+0000", "November  7, 2026", "", None, "Posted Today"]
        for value in recent:
            self.assertTrue(main.posted_within(value, 24, now), value)
        for value in old:
            self.assertFalse(main.posted_within(value, 24, now), value)


class PresenceTest(TempDb):
    def setUp(self):
        super().setUp()
        db.save_job(job("1"))
        db.save_job(job("2"))
        db.save_job(job("3"), status="applied")

    def test_closes_after_two_misses_and_reopens(self):
        self.assertEqual(db.track_presence("X", ["x::1"], True), 0)
        self.assertEqual(self.row("2")["status"], "new")
        self.assertEqual(db.track_presence("X", ["x::1"], True), 1)
        self.assertEqual([self.row(i)["status"] for i in "123"], ["new", "expired", "applied"])
        db.track_presence("X", ["x::2"], True)
        self.assertEqual(self.row("2")["status"], "new")

    def test_partial_or_empty_results_close_nothing(self):
        for _ in range(3):
            db.track_presence("X", ["x::1"], False)
            db.track_presence("X", [], True)
        self.assertEqual(self.row("2")["status"], "new")

    def test_a_sighting_resets_the_count(self):
        for seen in (["x::1"], ["x::1", "x::2"], ["x::1"]):
            db.track_presence("X", seen, True)
        self.assertEqual(self.row("2")["status"], "new")


class HealthTest(TempDb):
    def test_cycle_records_failures_and_empty_boards(self):
        class Source:
            full_board = True

            def __init__(self, name, result):
                self.company_name, self.result = name, result

            def fetch_jobs(self, **kwargs):
                if isinstance(self.result, Exception):
                    raise self.result
                return self.result

        db.record_health("Empty", fetched=7)
        sources = [Source("Good", [job()]), Source("Empty", []), Source("Down", ValueError("boom [x]"))]
        names = ["AmazonAdapter", "QualcommAdapter", "PhonePeAdapter", "OracleAdapter",
                 "AdobeAdapter", "MicrosoftAdapter"]
        fakes = sources + [Source(f"Good{i}", [job()]) for i in range(3)]
        patches = [patch.object(main, n, lambda s=s: s) for n, s in zip(names, fakes)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        # No channels: .env may hold real credentials, and a test must never send an alert
        with patch.object(main.console, "quiet", True), \
                patch.object(main.Notifier, "channels", return_value=[]):
            main.run_monitoring_cycle({})
        problems = {p["company"]: p for p in db.get_health_problems()}
        self.assertEqual(set(problems), {"Empty", "Down"})
        self.assertEqual(problems["Empty"]["last_count"], 7)
        self.assertEqual(problems["Down"]["error"], "boom [x]")


if __name__ == "__main__":
    unittest.main()
