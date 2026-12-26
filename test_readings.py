"""Check the reading log against the saved replies."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import readings as log


class ReadingsTest(unittest.TestCase):
    def setUp(self):
        self.cart = log.get("example/changes.json") + [log.get("example/latest.json")]
        self.votes = log.get("evidence/trace.json")["records"][:21]
        self.key = log.get("tests/labels.json")
        self.audit = log.get("evidence/audit.json")["cart"]

    def compare(self):
        return log.comparison(self.cart, self.votes, self.key, self.audit)

    def test_frozen_counts(self):
        for (_, _, rows), expected in zip(log.read_tables(), [(20, 13, 21, 16), (24, 12, 24, 15)], strict=True):
            counts = tuple(value for field in ("spark", "literal") for value in (
                sum(r[field] != "UNREAD" for r in rows),
                sum(r[field] == r["expected"] for r in rows)))
            self.assertEqual(counts, expected)

    def test_gap_and_reply(self):
        rows = {r["key"]: r for r in self.compare()}
        self.assertEqual((rows["N16"]["spark"], rows["N16"]["literal"]), ("UNREAD", "OAK"))
        self.assertEqual(rows["N03"]["spark"], "ASK")
        self.assertEqual(sum(r["spark"] == "UNREAD" for r in rows.values()), 1)

    def test_extra_note(self):
        self.cart.append(deepcopy(self.cart[0]))
        with self.assertRaisesRegex(RuntimeError, "Note count"):
            self.compare()

    def test_duplicate(self):
        self.cart[0]["key"] = self.cart[1]["key"]
        with self.assertRaisesRegex(RuntimeError, "Note count"):
            self.compare()

    def test_reordered(self):
        self.votes.reverse()
        with self.assertRaisesRegex(RuntimeError, "order"):
            self.compare()

    def test_changed_message(self):
        self.cart[0]["text"] += "!"
        with self.assertRaisesRegex(RuntimeError, "Note changed"):
            self.compare()

    def test_invalid_response(self):
        self.votes[0]["action"] = "MOVE"
        with self.assertRaisesRegex(RuntimeError, "Invalid label"):
            self.compare()

    def test_false_gap(self):
        self.votes[0]["action"] = "UNREAD"
        with self.assertRaisesRegex(RuntimeError, "has a reply"):
            self.compare()

    def test_no_reply_tokens(self):
        self.votes[0]["output"] = 0
        with self.assertRaisesRegex(RuntimeError, "token counts"):
            self.compare()

    def test_incomplete_journal(self):
        original = log.ROOT
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "evidence").mkdir()
            with patch.object(log, "ROOT", root), patch.object(
                log, "get", side_effect=lambda file: json.loads((original / file).read_bytes())
            ):
                with self.assertRaises(FileNotFoundError):
                    log.read_tables()
                (root / "evidence/votes.jsonl").write_text(json.dumps(self.votes[0]) + "\n")
                with self.assertRaisesRegex(RuntimeError, "Incomplete journal"):
                    log.read_tables()

    def test_audit_drift(self):
        self.audit["literal"] += 1
        with self.assertRaisesRegex(RuntimeError, "scores changed"):
            self.compare()

    def test_quote_escaping(self):
        row = self.compare()[0]
        row["text"] = "<q>Oak</q>"
        self.assertIn("&lt;q&gt;Oak&lt;/q&gt;", log.detail(row))


if __name__ == "__main__":
    unittest.main()
