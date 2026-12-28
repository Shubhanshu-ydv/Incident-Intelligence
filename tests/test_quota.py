import unittest
from unittest.mock import Mock, patch

from app.llm.quota import PRIMARY, ROUTER, latest, seconds, snapshot
from app.api.server import groq_quota, HTTPException


class QuotaTests(unittest.TestCase):
    def test_reset(self):
        self.assertAlmostEqual(seconds("1h2m59.56s"), 3779.56)
        self.assertAlmostEqual(seconds("250ms"), 0.25)
        for bad in [None, "", "2h?", "-2", "nan", "0.1.2s"]:
            self.assertIsNone(seconds(bad))

    @patch("app.llm.quota.time.time", return_value=100)
    def test_windows(self, _):
        data = snapshot(
            ROUTER,
            {
                "x-ratelimit-limit-requests": "100",
                "x-ratelimit-remaining-requests": "80",
                "x-ratelimit-reset-requests": "5h",
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "0",
                "x-ratelimit-reset-tokens": "2.5s",
                "retry-after": "3",
                "authorization": "private",
            },
            429,
        )
        self.assertEqual(data["tokens"], dict(limit=8000, left=0, reset=102.5))
        self.assertEqual(data["requests"], dict(limit=100, left=80, reset=18100))
        self.assertEqual(data["retry"], 103)
        self.assertNotIn("private", str(data))

    def test_invalid(self):
        for bad in ["NaN", "-1", "12", "9" * 100]:
            data = snapshot(
                PRIMARY,
                {"x-ratelimit-limit-tokens": "10", "x-ratelimit-remaining-tokens": bad},
                200,
            )
            self.assertNotIn("tokens", data)

    def test_permissions_and_empty(self):
        db = Mock()
        for role in ("Analyst", "User"):
            with self.assertRaises(HTTPException) as error:
                groq_quota((db, {"role": role}))
            self.assertEqual(error.exception.status_code, 403)
        db.execute.assert_not_called()
        db.execute.return_value.fetchall.return_value = []
        self.assertEqual(latest(db), [{"model": ROUTER}, {"model": PRIMARY}])
