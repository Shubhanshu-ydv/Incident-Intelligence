import unittest
from collections import Counter

import numpy as np

from evaluation.benchmark import distinct, hybrid, measure, questions, ROOT
from evaluation.checks import scenarios
from evaluation.encoders import documents


class BenchmarkTests(unittest.TestCase):
    def test_ranks_are_distinct_events_and_metrics_have_different_denominators(self):
        rows = [{"event": k} for k in ["X", "A", "A", "B", "C", "D", "E"]]
        ids = list(distinct(range(len(rows)), rows))
        self.assertEqual(ids, [0, 1, 3, 4, 5, 6])
        scores = measure(ids, rows, {"A", "E"})
        self.assertEqual(scores["recall5"], 0.5)
        self.assertEqual(scores["mrr5"], 0.5)
        self.assertEqual(scores["hit5"], 1.0)
        self.assertEqual(measure([], rows, {"A"})["ndcg5"], 0.0)

    def test_no_keyword_matches_does_not_assign_keyword_credit(self):
        dense = np.linspace(0.0, 1.0, 100)
        result = hybrid(dense, np.zeros(100))
        self.assertEqual(result.tolist(), list(range(99, 19, -1)))

    def test_fixture_integrity(self):
        cases = questions()
        self.assertEqual(len({q["question"].casefold() for q in cases}), 160)
        self.assertEqual(
            Counter(q["group"] for q in cases),
            {"english": 60, "hinglish": 60, "typo": 40},
        )
        history = documents()
        self.assertEqual(len(history), 2130)
        self.assertEqual({q["service"] for q in cases}, {r["service"] for r in history})
        for q in cases:
            self.assertNotRegex(q["question"], r"(?i)(LIVE|HIST)-?\d+")
        self.assertEqual(len(list(scenarios())), 20)
        for group, n in [("uncertain", 40), ("unsupported", 30)]:
            lines = (ROOT / f"{group}.txt").read_text(encoding="utf8").splitlines()
            self.assertEqual(len(set(lines)), n)
