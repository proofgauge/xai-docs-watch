"""Command line for collecting and replaying documentation snapshots."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from . import fetch, snapshot
from .diff import diff_snapshots, find_inconsistencies
from .publish import publish
from .report import render_report


def _check_history(directory: Path, snap: dict) -> None:
    """Keep the latest summary current and retain successful same-day reads."""
    history = snapshot.dated_files(directory)
    if not history:
        return
    latest = history[-1]
    if latest.stem > snap["date"]:
        raise ValueError(f"Newer snapshot {latest.stem} already exists. Check the clock.")
    if latest.stem != snap["date"]:
        return
    saved = snapshot.load(latest)
    if saved["date"] != latest.stem:
        raise ValueError(f"Snapshot date does not match {latest.name}")
    lost = sorted(
        page for page, record in saved["pages"].items()
        if record.get("sha256") and not snap["pages"].get(page, {}).get("sha256")
    )
    if lost:
        raise ValueError("Same-day rerun would lose usable pages: " + ", ".join(lost))


def run(root: Path, offline: Path | None = None, now: dt.datetime | None = None,
        write: bool = True, min_pages: int = 1) -> dict:
    """Collect a result. Insufficient coverage and dry runs never change files."""
    if min_pages < 1:
        raise ValueError("--min-pages must be at least 1")
    cfg = fetch.load_sources(root / "sources.json")
    fetched = fetch.read_dir(cfg, offline) if offline else fetch.fetch_all(cfg)
    snap = snapshot.build_snapshot(fetched, now, cfg.get("entities"))
    ok = sum(1 for v in snap["pages"].values() if v.get("sha256"))
    old = snapshot.previous(root / "snapshots", snap["date"])
    d = diff_snapshots(old, snap)
    inc = find_inconsistencies(snap)
    accepted = ok >= min_pages
    if write and accepted:
        _check_history(root / "snapshots", snap)
        publish(root, snap, d, inc)
    return {"snapshot": snap, "diff": d, "inconsistencies": inc, "reached": ok,
            "accepted": accepted, "written": write and accepted}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="xai-docs-watch")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch pages, write snapshot, report, README block and changelog")
    r.add_argument("--root", default=".", help="repository root (default: current directory)")
    r.add_argument("--offline", help="read pages from this directory instead of the network")
    r.add_argument("--min-pages", type=int, default=1, help="require this many usable pages before writing")
    r.add_argument("--dry-run", action="store_true", help="print the Markdown report without writing files")
    c = sub.add_parser("compare", help="print a report for two stored snapshots without fetching or writing")
    c.add_argument("older", type=Path)
    c.add_argument("newer", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "compare":
            old, new = snapshot.load(a.older), snapshot.load(a.newer)
            if old["date"] >= new["date"]:
                raise ValueError("Specify two snapshots in increasing date order")
            print(render_report(new, diff_snapshots(old, new), find_inconsistencies(new)), end="")
            return 0

        res = run(Path(a.root).resolve(), Path(a.offline) if a.offline else None,
                  write=not a.dry_run, min_pages=a.min_pages)
        snap = res["snapshot"]
        if not res["accepted"]:
            print("Only %d of %d pages usable. Required %d. No files changed." % (
                res["reached"], len(snap["pages"]), a.min_pages), file=sys.stderr)
            for page, item in snap["pages"].items():
                if not item.get("sha256"):
                    print("  %s (%s)" % (page, item.get("error")), file=sys.stderr)
            return 2
        if a.dry_run:
            print(render_report(snap, res["diff"], res["inconsistencies"]), end="")
        else:
            print("snapshot %s: %d/%d pages, %d facts; added %d removed %d changed %d; possible inconsistencies %d" % (
                snap["date"], res["reached"], len(snap["pages"]), len(snap["facts"]),
                len(res["diff"]["added"]), len(res["diff"]["removed"]), len(res["diff"]["changed"]),
                len(res["inconsistencies"]["differ"])))
        return 0
    except (OSError, ValueError) as exc:
        print("xai-docs-watch: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
