"""Run the seed loader locally against a strict in-memory database stub."""

import contextlib
import io
from unittest import TestCase
from unittest.mock import Mock

from scripts.campus_seed import TABLES, seed, load, OUT


class SeedTests(TestCase):
    def test_all_seed_tables_are_loaded(self):
        db = Mock()
        tables = []

        def execute(query, args=None):
            if isinstance(query, str) and "information_schema.columns" in query:
                (name,) = args
                tables.append(name)
                return [(k,) for k in load(OUT, TABLES[name][0])[0]]
            return Mock(rowcount=1)

        db.execute.side_effect = execute
        with contextlib.redirect_stdout(io.StringIO()):
            seed(db)
        self.assertEqual(tables, list(TABLES))
