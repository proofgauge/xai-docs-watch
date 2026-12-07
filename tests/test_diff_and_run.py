import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from xai_docs_watch import cli, fetch, snapshot  # noqa: E402
from xai_docs_watch.diff import diff_snapshots, find_inconsistencies  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
T1 = dt.datetime(2027, 1, 4, 0, 0, tzinfo=dt.timezone.utc)
T2 = dt.datetime(2027, 1, 11, 0, 0, tzinfo=dt.timezone.utc)


def snap(week, when):
    cfg = fetch.load_sources(FIX / "sources.json")
    return snapshot.build_snapshot(fetch.read_dir(cfg, FIX / week), when, cfg["entities"])


class Diff1(unittest.TestCase):
    def setUp(self):
        self.s1, self.s2 = snap("week1", T1), snap("week2", T2)
        self.d = diff_snapshots(self.s1, self.s2)

    def test_changed_price(self):
        texts = [(c["old"]["text"], c["new"]["text"]) for c in self.d["changed"]]
        self.assertTrue(any("$2.00" in o and "$2.50" in n for o, n in texts), texts)

    def test_changed_tier_limit(self):
        self.assertTrue(any("T1" in c["new"]["text"] and "25" in c["new"]["text"] for c in self.d["changed"]))

    def test_added_sentence(self):
        self.assertTrue(any("24 hours" in f["text"] for f in self.d["added"]))

    def test_reworded_with_same_numbers_is_not_added_or_removed(self):
        self.assertEqual(self.d["reworded"], 1)
        self.assertFalse(any("25 MiB" in f["text"] for f in self.d["added"] + self.d["removed"]))

    def test_unfetched_page_is_skipped_not_removed(self):
        self.assertIn("developers/missing", self.d["skipped_pages"])
        self.assertEqual(self.d["removed"], [])

    def test_no_baseline(self):
        self.assertIsNone(diff_snapshots(None, self.s1)["baseline"])

    def test_identical_snapshots_show_no_changes(self):
        d = diff_snapshots(self.s1, snap("week1", T2))
        self.assertEqual((d["added"], d["removed"], d["changed"], d["page_hash_changed"]), ([], [], [], []))

    def test_failed_fetch_this_week_does_not_remove_facts(self):
        cfg = fetch.load_sources(FIX / "sources.json")
        fetched = fetch.read_dir(cfg, FIX / "week1")
        fetched["overview"].update(status=503, text=None, error="HTTP 503")
        d = diff_snapshots(self.s1, snapshot.build_snapshot(fetched, T2, cfg["entities"]))
        self.assertEqual(d["removed"], [])
        self.assertIn("overview", d["skipped_pages"])


class Diff2(unittest.TestCase):
    def test_week1_agrees(self):
        inc = find_inconsistencies(snap("week1", T1))
        self.assertEqual(inc["differ"], [])
        self.assertGreater(inc["agree"], 0)

    def test_week2_flags_same_model_with_different_values(self):
        inc = find_inconsistencies(snap("week2", T2))
        keys = {(d["entity"], d["attribute"], d["qualifier"]) for d in inc["differ"]}
        self.assertIn(("grok-example-1", "context", "standard tier"), keys)
        self.assertIn(("grok-example-1", "input price", "standard tier"), keys)
        ctx = [d for d in inc["differ"] if d["attribute"] == "context"][0]
        quotes = " ".join(q for p in ctx["pages"] for q in p["quotes"])
        self.assertIn("256,000 tokens", quotes)
        self.assertIn("500k", quotes)

    def test_wording_is_modest(self):
        from xai_docs_watch.report import render_report
        s = snap("week2", T2)
        text = render_report(s, diff_snapshots(snap("week1", T1), s), find_inconsistencies(s))
        self.assertIn("possible inconsistency, needs human check", text)
        self.assertNotIn("is wrong", text.replace("anything is wrong", ""))
        self.assertNotIn("error in", text.lower())


class EndToEnd(unittest.TestCase):
    def test_two_runs_write_everything(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copy(FIX / "sources.json", root / "sources.json")
            (root / "README.md").write_text("# x\n\n<!-- LATEST:START -->\n<!-- LATEST:END -->\n")
            cli.run(root, FIX / "week1", T1)
            res = cli.run(root, FIX / "week2", T2)
            self.assertTrue((root / "snapshots" / "2027-01-04.json").exists())
            self.assertTrue((root / "snapshots" / "2027-01-11.json").exists())
            rep = (root / "reports" / "2027-01-11.md").read_text()
            self.assertIn("Fetched:", rep)
            self.assertIn("JST", rep)
            self.assertIn("2027-01-04", rep)
            self.assertIn("Latest run", (root / "README.md").read_text())
            lines = [l for l in (root / "CHANGELOG.md").read_text().splitlines() if l.startswith("- ")]
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].startswith("- 2027-01-11"))
            json.loads((root / "snapshots" / "2027-01-11.json").read_text())
            self.assertGreater(len(res["diff"]["changed"]), 0)

    def test_rerun_same_day_replaces_changelog_line_and_keeps_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copy(FIX / "sources.json", root / "sources.json")
            cli.run(root, FIX / "week1", T1)
            cli.run(root, FIX / "week2", T2)
            res = cli.run(root, FIX / "week2", T2)
            self.assertEqual(res["diff"]["baseline"], "2027-01-04")
            lines = [l for l in (root / "CHANGELOG.md").read_text().splitlines() if l.startswith("- ")]
            self.assertEqual(len(lines), 2)

    def test_snapshot_has_no_full_page_text(self):
        s = snap("week1", T1)
        blob = json.dumps(s)
        page = (FIX / "week1" / "developers__release-notes.md").read_text()
        self.assertNotIn(page.strip(), blob)
        self.assertTrue(all(len(f["text"]) <= 240 for f in s["facts"]))

    def test_old_snapshots_are_pruned(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for i in range(1, 13):
                (p / ("2027-01-%02d.json" % i)).write_text("{}")
            gone = snapshot.prune(p, keep=8)
            self.assertEqual(len(gone), 4)
            self.assertEqual(len(list(p.glob("*.json"))), 8)


if __name__ == "__main__":
    unittest.main()
