import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from xai_docs_watch import extract as E  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


class Quantities(unittest.TestCase):
    def test_money_units_and_scale(self):
        q = E.quantities("It costs $2.00 / 1M tokens, 500k context, 1,000,000 tokens, 25 MiB and 50% off.")
        self.assertIn("usd:2 per 1M token", q)
        self.assertIn("500000 count", q)
        self.assertIn("1000000 token", q)
        self.assertIn("25 MiB", q)
        self.assertIn("50 %", q)

    def test_equal_numbers_have_equal_form(self):
        self.assertEqual(E.quantities("$0.050 / sec"), E.quantities("$0.05 / sec"))
        self.assertEqual(E.quantities("500,000 tokens")[0].split()[0], E.quantities("500k tokens")[0].split()[0])

    def test_dates(self):
        self.assertEqual(E.quantities("It ends on May 1, 2027."), ["date:May 1 2027"])

    def test_no_numbers(self):
        self.assertEqual(E.quantities("Nothing here."), [])

    def test_model_ids(self):
        self.assertEqual(E.model_ids("Use `grok-9.1` or grok-voice-latest, not grok-bot or Grok."), ["grok-9.1", "grok-voice-latest"])


class Facts(unittest.TestCase):
    def setUp(self):
        self.md = (FIX / "week1" / "overview.md").read_text()
        self.facts, self.specs = E.extract(self.md, "overview")

    def test_table_cells_become_facts(self):
        cells = [f for f in self.facts if f["kind"] == "table"]
        self.assertEqual(len(cells), 8)
        row = [f for f in cells if f["qualifier"] == "< 200k prompt tokens".lower() and f["attribute"].startswith("input")][0]
        self.assertEqual(row["entity"], "grok-example-1")
        self.assertEqual(row["value"], ["usd:2"])

    def test_prose_with_numbers_only(self):
        prose = [f["text"] for f in self.facts if f["kind"] == "prose"]
        self.assertTrue(any("25 MiB" in t for t in prose))
        self.assertFalse(any("Nothing numeric" in t for t in prose))

    def test_abbreviation_does_not_split_sentence(self):
        self.assertFalse(any(f["text"].strip().endswith("e.g.") for f in self.facts))

    def test_code_blocks_skipped(self):
        f, _ = E.extract((FIX / "week1" / "developers__models.md").read_text(), "developers/models")
        self.assertFalse(any("$99" in x["text"] for x in f))

    def test_tier_cells_split(self):
        f, _ = E.extract((FIX / "week1" / "developers__models.md").read_text(), "developers/models")
        attrs = {x["attribute"] for x in f if x["entity"] == "grok-example-1"}
        self.assertIn("rps [t0]", attrs)
        self.assertIn("tpm [t1]", attrs)

    def test_deterministic(self):
        self.assertEqual(E.extract(self.md, "overview"), E.extract(self.md, "overview"))

    def test_specs_from_table(self):
        got = {(s["attribute"], s["qualifier"], s["value"]) for s in self.specs}
        self.assertIn(("context", "", "500000"), got)
        self.assertIn(("input price", ">=200k", "4"), got)

    def test_specs_from_property_table_and_prose(self):
        _, sp = E.extract((FIX / "week1" / "developers__models.md").read_text(), "developers/models", "grok-example-1")
        self.assertIn(("grok-example-1", "context", "500000"), {(s["entity"], s["attribute"], s["value"]) for s in sp})
        _, sp = E.extract((FIX / "week1" / "developers__release-notes.md").read_text(), "developers/release-notes")
        got = {(s["attribute"], s["qualifier"], s["value"]) for s in sp}
        self.assertIn(("context", "", "500000"), got)
        self.assertIn(("output price", ">=200k", "12"), got)

    def test_multiplier_sentence_is_not_a_spec(self):
        md = "Use `grok-example-1` here. For `grok-example-1` this is $2.20 / $0.55 / $6.60 per 1M tokens (input / cached input / output). The 1.1x multiplier applies."
        self.assertEqual(E.paragraph_specs(md, "p", ""), [])


if __name__ == "__main__":
    unittest.main()
