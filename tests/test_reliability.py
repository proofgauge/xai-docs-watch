"""Offline regression checks for the weekly job and snapshot replay."""

import contextlib
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from xai_docs_watch import cli, fetch, report, snapshot
from xai_docs_watch.diff import diff_snapshots, find_inconsistencies

FIX = Path(__file__).parent / "fixtures"
START = dt.datetime(2027, 1, 4, tzinfo=dt.timezone.utc)
WEEK = dt.timedelta(weeks=1)
URL = "https://docs.example.org/models.md"
TABLE = "| Model | Cost |\n| --- | --- |\n| grok-example-1 | $3 |"


def make_snap(text, page="models", when=START):
    response = {"status": 200, "text": text, "url": URL, "error": None}
    return snapshot.build_snapshot({page: response}, when)


def inventory(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


class Fetch(unittest.TestCase):
    def test_reject_bad_response_before_comparison(self):
        for status, mime, content, length in [
            (206, "text/markdown", b"half", None),
            (200, "text/html; charset=markdown", b"# Wrong type", None),
            (200, "text/markdown", b"", None),
            (200, "text/markdown", b"  \r\n ", None),
            (200, "text/markdown", b"<html>unavailable", None),
            (200, "text/markdown", b"<!DOCTYPE html>blocked", None),
            (200, "text/markdown", b"wrong\xff", None),
            (200, "text/markdown", b"bad\0data", None),
            (200, "text/markdown", b"partial", "500"),
            (200, "text/markdown", b"partial", "oops"),
            (200, "text/markdown", b"*", str(fetch.MAX_BYTES + 1)),
        ]:
            with self.subTest(status=status, content=content, mime=mime, length=length):
                response = io.BytesIO(content)
                response.status = status
                response.headers = {"Content-Type": mime, "Content-Length": length}
                with patch("urllib.request.urlopen", return_value=response):
                    result = fetch.fetch_one(URL)
                self.assertIsNone(result["text"])
                self.assertTrue(result["error"])
                snap = snapshot.build_snapshot({"models": dict(result, url=URL)}, START + WEEK)
                diff = diff_snapshots(make_snap(TABLE), snap)
                self.assertEqual(diff["skipped_pages"], ["models"])
                self.assertEqual(diff["removed"], [])

    def test_body_cap_even_without_content_length(self):
        with patch.object(fetch, "MAX_BYTES", 5):
            stream = io.BytesIO(b"0123456789")
            result = fetch._read_page(stream, 200, "text/markdown")
            self.assertEqual(stream.tell(), 6)
            self.assertIsNone(result["text"])

    def test_transient_retry_then_utf8(self):
        response = io.BytesIO(b"\xef\xbb\xbf# Model")
        response.status = 200
        response.headers = {"Content-Type": "Text/Markdown; charset=UTF-8"}
        with patch("time.sleep") as sleep, patch(
            "urllib.request.urlopen", side_effect=[TimeoutError("test"), response]
        ) as get:
            result = fetch.fetch_one(URL)
        self.assertEqual(result["text"], "# Model")
        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once()
        self.assertTrue(response.closed)

    def test_no_retry_on_429_or_after_last_attempt(self):
        err = urllib.error.HTTPError(URL, 429, "too many requests", {}, None)
        with patch("time.sleep") as sleep, patch("urllib.request.urlopen", side_effect=err) as get:
            result = fetch.fetch_one(URL)
            self.assertEqual(result["error"], "HTTP 429")
            get.assert_called_once()
            sleep.assert_not_called()
        with patch("time.sleep") as sleep, patch(
            "urllib.request.urlopen", side_effect=TimeoutError("internal detail")
        ):
            failure = fetch.fetch_one(URL, retries=0)
            self.assertNotIn("internal detail", failure["error"])
            sleep.assert_not_called()

    def test_http_error_body_is_closed_before_retry(self):
        body = io.BytesIO(b"unavailable")
        errors = iter([
            urllib.error.HTTPError(URL, 503, "unavailable", {}, body),
            urllib.error.HTTPError(URL, 404, "not found", {}, None),
        ])
        with patch("time.sleep") as sleep, patch("urllib.request.urlopen", side_effect=errors):
            sleep.side_effect = lambda _: self.assertTrue(body.closed)
            result = fetch.fetch_one(URL)
        self.assertEqual(result["error"], "HTTP 404")
        sleep.assert_called_once()

    def test_close_failure_preserves_rate_limit_and_skips_retry(self):
        class BrokenBody(io.BytesIO):
            def close(self):
                super().close()
                raise OSError("local transport detail")

        body = BrokenBody(b"slow down")
        err = urllib.error.HTTPError(URL, 429, "rate limited", {}, body)
        with patch("time.sleep") as sleep, patch("urllib.request.urlopen", side_effect=err) as get:
            result = fetch.fetch_one(URL)
        self.assertTrue(body.closed)
        self.assertEqual(result["error"], "HTTP 429")
        get.assert_called_once()
        sleep.assert_not_called()

    def test_server_error_retries_without_last_sleep(self):
        with patch("time.sleep") as sleep, patch(
            "urllib.request.urlopen",
            side_effect=[urllib.error.HTTPError(URL, 503, "unavailable", {}, None) for _ in range(3)],
        ) as get:
            result = fetch.fetch_one(URL)
        self.assertEqual(result["error"], "HTTP 503")
        self.assertEqual(get.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_bad_fixture_does_not_abort_other_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "overview.md").write_bytes(b"\xff")
            (directory / "developers__models.md").write_text(TABLE)
            cfg = fetch.load_sources(FIX / "sources.json")
            pages = fetch.read_dir(cfg, directory)
            self.assertEqual(pages["overview"]["error"], "invalid UTF-8")
            self.assertEqual(pages["developers/models"]["text"], TABLE)


class Comparisons(unittest.TestCase):
    def test_each_removed_cell_is_reported_once(self):
        old = make_snap(TABLE + "\n| grok-example-2 | $3 |")
        diff = diff_snapshots(old, make_snap("# Pricing"))
        self.assertEqual(diff["removed"], old["facts"])
        self.assertEqual(diff["reworded"], 0)

    def test_prose_cannot_consume_a_table_cell_with_same_price(self):
        old = make_snap(TABLE)
        new = make_snap("The grok-example-1 model now costs $3.")
        diff = diff_snapshots(old, new)
        self.assertEqual(diff["reworded"], 0)
        self.assertEqual(diff["removed"], old["facts"])
        self.assertEqual(diff["added"], new["facts"])

    def test_match_rewording_once_and_keep_unmatched_order(self):
        old = make_snap("First limit is 10 tokens. Second limit is 10 tokens.\n\n" + TABLE)
        new = make_snap("Use up to 10 tokens.")
        diff = diff_snapshots(old, new)
        self.assertEqual(diff["reworded"], 1)
        self.assertEqual(diff["removed"], [old["facts"][0], old["facts"][-1]])

    def test_model_substitution_is_visible_with_unchanged_numbers(self):
        old = make_snap("Use grok-example-1 for $3.")
        new = make_snap("Use grok-example-2 for $3.")
        diff = diff_snapshots(old, new)
        self.assertEqual(len(diff["changed"]), 1)
        text = report.render_report(new, diff, find_inconsistencies(new))
        self.assertIn("model IDs `grok-example-1` -> `grok-example-2`", text)
        other = make_snap("The price of grok-example-2 is $3.")
        self.assertEqual(diff_snapshots(old, other)["reworded"], 0)

    def test_long_table_excerpt_is_capped_and_legacy_value_still_matches(self):
        cell = "alpha " * 70 + "end"
        content = TABLE.replace("$3", cell)
        current = make_snap(content)
        legacy = make_snap(content)
        legacy["facts"][0].update(text="grok-example-1 | Cost = " + cell, value=[cell])
        self.assertNotIn(cell, snapshot.dumps(current))
        self.assertEqual(len(current["facts"][0]["text"]), 240)
        self.assertEqual(diff_snapshots(legacy, current)["changed"], [])
        later = make_snap(content.replace(cell, cell + " changed"))
        self.assertEqual(len(diff_snapshots(current, later)["changed"]), 1)

    def test_distinguish_list_change_from_failed_fetch(self):
        old = make_snap(TABLE, "gone")
        new = make_snap(TABLE, "new", START + WEEK)
        diff = diff_snapshots(old, new)
        self.assertEqual(diff["skipped_pages"], [])
        self.assertEqual(diff["pages_new"], ["new"])
        self.assertEqual(diff["pages_gone"], ["gone"])
        self.assertEqual(diff["compared_pages"], 0)
        inc = find_inconsistencies(new)
        text = report.render_report(new, diff, inc)
        self.assertIn("No pages were comparable", text)
        self.assertIn("No model attributes were comparable", text)
        self.assertIn("gone", text)
        self.assertNotIn("No page text changed", text)
        self.assertIn("No comparable pages", report.readme_latest(new, diff, inc))


class WeeklyRun(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        shutil.copy(FIX / "sources.json", self.root)
        (self.root / "README.md").write_text("# Project\n")
        self.args = ["run", "--root", folder.name, "--offline", str(FIX / "week1")]

    def command(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_minimum_precedes_all_writes_and_retention(self):
        before = inventory(self.root)
        code, stdout, stderr = self.command(self.args + ["--min-pages", "4"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("3 of 4", stderr)
        self.assertIn("developers/missing", stderr)
        self.assertEqual(inventory(self.root), before)
        for i in range(8):
            cli.run(self.root, FIX / "week1", START + i * WEEK)
        before = inventory(self.root)
        for i in (7, 8):
            result = cli.run(self.root, FIX / "week2", START + i * WEEK, min_pages=4)
            self.assertFalse(result["written"])
            self.assertEqual(inventory(self.root), before)

    def test_dry_run_and_replay_need_no_writes(self):
        before = inventory(self.root)
        with patch("urllib.request.urlopen") as get:
            code, preview, _ = self.command(self.args + ["--dry-run", "--min-pages", "3"])
            get.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn("Pages reached: 3 of 4", preview)
        self.assertEqual(inventory(self.root), before)
        for i in (1, 2):
            cli.run(self.root, FIX / ("week%d" % i), START + (i - 1) * WEEK)
        files = sorted((self.root / "snapshots").glob("*.json"))
        before = inventory(self.root)
        with patch("urllib.request.urlopen") as get:
            code, report_text, _ = self.command(["compare", *map(str, files)])
            get.assert_not_called()
        self.assertEqual(code, 0)
        expected = (self.root / "reports" / "2027-01-11.md").read_text()
        self.assertEqual(report_text, expected)
        self.assertEqual(self.command(["compare", *map(str, reversed(files))])[0], 2)
        self.assertEqual(inventory(self.root), before)

    def test_incomplete_history_never_replaces_a_good_report(self):
        cli.run(self.root, FIX / "week1", START)
        baseline = self.root / "snapshots" / "2027-01-04.json"
        baseline.write_text('{"schema": 999}')
        before = inventory(self.root)
        with self.assertRaisesRegex(ValueError, "unsupported snapshot"):
            cli.run(self.root, FIX / "week2", START + WEEK)
        self.assertEqual(inventory(self.root), before)

    def test_count_mismatch_cannot_silently_become_the_baseline(self):
        cli.run(self.root, FIX / "week1", START)
        path = self.root / "snapshots" / "2027-01-04.json"
        data = json.loads(path.read_text())
        data["facts"].pop()
        path.write_text(json.dumps(data))
        before = inventory(self.root)
        with self.assertRaisesRegex(ValueError, "Invalid or unsupported snapshot"):
            cli.run(self.root, FIX / "week2", START + WEEK)
        self.assertEqual(inventory(self.root), before)

    def test_degraded_same_day_rerun_never_loses_a_page(self):
        cli.run(self.root, FIX / "week1", START)
        partial = self.root / "partial"
        shutil.copytree(FIX / "week2", partial)
        (partial / "overview.md").unlink()
        # Even the same total count can hide a lost page.
        (partial / "developers__missing.md").write_text("Available now", encoding="utf-8")
        before = inventory(self.root)
        preview = cli.run(self.root, partial, START, write=False)
        self.assertEqual(preview["reached"], 3)
        with self.assertRaisesRegex(ValueError, "would lose usable pages: overview"):
            cli.run(self.root, partial, START)
        self.assertEqual(inventory(self.root), before)
        self.assertTrue(cli.run(self.root, FIX / "week2", START)["written"])

    def test_backdated_run_cannot_roll_back_the_latest_summary(self):
        cli.run(self.root, FIX / "week2", START + WEEK)
        before = inventory(self.root)
        with self.assertRaisesRegex(ValueError, "Newer snapshot"):
            cli.run(self.root, FIX / "week1", START)
        self.assertEqual(before, inventory(self.root))
        self.assertFalse(cli.run(self.root, FIX / "week1", START, write=False)["written"])

    def test_new_date_still_allows_threshold_policy(self):
        cli.run(self.root, FIX / "week1", START)
        partial = self.root / "partial"
        shutil.copytree(FIX / "week2", partial)
        (partial / "overview.md").unlink()
        self.assertTrue(cli.run(self.root, partial, START + WEEK, min_pages=2)["written"])

    def test_stage_failure_leaves_no_partial_first_run(self):
        (self.root / "README.md").write_text("# Example\n<!-- LATEST:START -->\n")
        before = inventory(self.root)
        code, _, stderr = self.command(self.args)
        self.assertEqual(code, 2)
        self.assertIn("markers", stderr)
        self.assertEqual(inventory(self.root), before)

    def test_retention_error_rolls_back_new_output(self):
        for i in range(8):
            cli.run(self.root, FIX / "week1", START + i * WEEK)
        oldest = self.root / "snapshots" / "2027-01-04.json"
        before = inventory(self.root)
        unlink = Path.unlink

        def fail(path, *args, **kwargs):
            if path == oldest:
                raise PermissionError("retention denied")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fail), self.assertRaises(PermissionError):
            cli.run(self.root, FIX / "week2", START + 8 * WEEK)
        self.assertEqual(inventory(self.root), before)

    def test_write_error_rolls_back_same_day_and_new_day(self):
        cli.run(self.root, FIX / "week1", START)
        before = inventory(self.root)
        original = Path.replace

        def fail(path, dest):
            if dest == self.root / "README.md":
                raise PermissionError("simulated replacement failure")
            return original(path, dest)

        for date in (START, START + WEEK):
            with patch.object(Path, "replace", fail), self.assertRaises(PermissionError):
                cli.run(self.root, FIX / "week2", date)
            self.assertEqual(inventory(self.root), before)

    def test_retention_runs_only_on_success_and_skips_unrelated_names(self):
        snapshots = self.root / "snapshots"
        snapshots.mkdir()
        sentinel = snapshots / "9999-99-99.json"
        sentinel.write_text("unrelated")
        for i in range(9):
            cli.run(self.root, FIX / "week1", START + i * WEEK)
        self.assertEqual(len(snapshot.dated_files(snapshots)), 8)
        self.assertFalse((snapshots / "2027-01-04.json").exists())
        self.assertEqual(sentinel.read_text(), "unrelated")

    def test_invalid_source_list_and_threshold_never_fetch(self):
        cfg_file = self.root / "sources.json"
        cfg = json.loads(cfg_file.read_text())
        with patch("urllib.request.urlopen") as get:
            args = ["run", "--root", str(self.root)]
            self.assertEqual(self.command(args + ["--min-pages", "0"])[0], 2)
            for pages in ([], ["same", "same"], ["a/b", "a__b"], ["../outside"]):
                cfg["pages"] = pages
                cfg_file.write_text(json.dumps(cfg))
                self.assertEqual(self.command(args)[0], 2)
            get.assert_not_called()
