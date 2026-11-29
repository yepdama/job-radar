import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import db
import verifier
from adapters import GenericAshbyAdapter, PhonePeAdapter
from matcher import is_target_location, score_job
from models import JobListing


def job(title="Backend Engineer", job_id="1", **extra):
    return JobListing(id=job_id, company="X", title=title, location="Bengaluru, India", url="u", **extra)


class MatcherTest(unittest.TestCase):
    def test_location(self):
        for ok in ["IN, KA, Bengaluru", "Gurugram", "India", "Remote", "Remote - US", "Spain; Remote",
                   "EMEA; Remote", "Remote, India"]:
            self.assertTrue(is_target_location(ok), ok)
        for bad in ["Indianapolis, IN", "Indiana, USA", "London, UK"]:
            self.assertFalse(is_target_location(bad), bad)

    def test_other_role_types_are_skipped(self):
        for title in ["Linux Software Engineer", "Senior Solutions Engineer", "ML Engineer"]:
            self.assertEqual(score_job(job(title))[0], 0, title)
        for title in ["Security Backend Engineer", "Software Engineer (Security Cloud)"]:
            self.assertGreater(score_job(job(title))[0], 0, title)

    def test_other_language_ranks_lower(self):
        def score(title="Software Engineer", text="Kafka"):
            return score_job(job(title, full_description=text), ["kafka"])[0]

        self.assertEqual(score() - score(text="Kafka and C++"), 30)
        self.assertEqual(score() - score("Software Engineer - Golang"), 30)
        self.assertEqual(score(), score(text="Kafka, C++ or Java"))
        self.assertEqual(score(), score(text="Kafka. Trust our go to market team"))

    def test_senior_titles_rejected(self):
        for title in ["Engineering Manager, Backend", "Staff Software Engineer", "Principal Engineer",
                      "Principal Member of Technical Staff"]:
            self.assertEqual(score_job(job(title))[0], 0, title)
        for title in ["Member of Technical Staff", "Senior Software Engineer"]:
            self.assertGreater(score_job(job(title))[0], 0, title)

    def test_title_bonus_needs_whole_words(self):
        def score(title):
            return score_job(job(title), ["nomatch"])[0]

        self.assertGreater(score("Software Engineer II"), score("Software Engineer III"))
        self.assertGreater(score("SDE II"), score("SDE III"))
        self.assertEqual(score("SRX Engineer"), score("QRS Engineer"))
        self.assertEqual(score("JavaScript Engineer"), score("Ruby Engineer"))


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(db, "DB_PATH", Path(tmp.name) / "jobs.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        db.init_db()

    def test_cleanup_rejects_days_below_one(self):
        db.save_job(job())
        for days in (0, -1):
            with self.assertRaises(ValueError):
                db.cleanup_old_jobs(days)
        self.assertEqual(db.get_jobs_filtered(min_score=0)[1], 1)

    def test_audit_rotates_through_all_jobs(self):
        old = datetime.utcnow() - timedelta(days=5)
        for i in range(5):
            db.save_job(job(job_id=str(i), discovered_at=(old + timedelta(hours=i)).isoformat()))
        seen = []

        def check(candidate):
            seen.append(candidate["job_id"])
            return True

        with patch.object(verifier, "check_single_job_active", check):
            for _ in range(3):
                verifier.verify_active_jobs(limit=2, max_workers=1)
        self.assertEqual(seen, ["0", "1", "2", "3", "4", "0"])


class PhonePeTest(unittest.TestCase):
    def test_reads_every_page_without_search_term(self):
        calls = []

        def fake_get(url, params=None, **kwargs):
            response = MagicMock()
            if params is None:  # detail request
                response.json.return_value = {"jobAd": {"sections": {"jobDescription": {"text": "Java"}}}}
            else:
                calls.append(params)
                ids = range(params["offset"], min(params["offset"] + 100, 150))
                response.json.return_value = {"totalFound": 150, "content": [{"id": i} for i in ids]}
            return response

        with patch("adapters.phonepe.requests.get", fake_get), \
                patch("adapters.phonepe.is_job_seen", return_value=False):
            jobs = PhonePeAdapter().fetch_jobs(query="Java")
        self.assertEqual([j.id for j in jobs], [str(i) for i in range(150)])
        self.assertEqual([c["offset"] for c in calls], [0, 100])
        self.assertFalse(any("q" in c for c in calls))
        self.assertIn("Java", jobs[-1].full_description)


class AshbyTest(unittest.TestCase):
    def test_parsing(self):
        payload = {"jobs": [
            {"id": "a", "title": "Backend Engineer", "location": "Toronto", "workplaceType": "Remote",
             "secondaryLocations": [{"location": "Bengaluru"}], "jobUrl": "https://x/a", "team": "Core"},
            {"id": "b", "title": "Hidden", "isListed": False},
            {"id": "c", "title": "Hybrid", "location": "London", "workplaceType": "Hybrid", "isRemote": True},
        ]}
        with patch("adapters.ashby.requests.get") as get:
            get.return_value.json.return_value = payload
            jobs = GenericAshbyAdapter("X", "x").fetch_jobs()
        self.assertEqual([j.id for j in jobs], ["a", "c"])
        self.assertEqual(jobs[0].location, "Toronto; Bengaluru; Remote")
        self.assertEqual(jobs[1].location, "London")


if __name__ == "__main__":
    unittest.main()
