"""Command line: `python -m xai_docs_watch run`."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from . import fetch, snapshot
from .diff import diff_snapshots, find_inconsistencies
from .report import render_report, readme_latest, update_changelog, update_marked


def run(root: Path, offline: Path | None = None, now: dt.datetime | None = None, write: bool = True) -> dict:
    cfg = fetch.load_sources(root / "sources.json")
    fetched = fetch.read_dir(cfg, offline) if offline else fetch.fetch_all(cfg)
    snap = snapshot.build_snapshot(fetched, now, cfg.get("entities"))
    snaps_dir = root / "snapshots"
    old = snapshot.previous(snaps_dir, snap["date"])
    d = diff_snapshots(old, snap)
    inc = find_inconsistencies(snap)
    if write:
        snapshot.save(snap, snaps_dir)
        snapshot.prune(snaps_dir)
        (root / "reports").mkdir(exist_ok=True)
        (root / "reports" / ("%s.md" % snap["date"])).write_text(render_report(snap, d, inc), encoding="utf-8")
        readme = root / "README.md"
        if readme.exists():
            update_marked(readme, "<!-- LATEST:START -->", "<!-- LATEST:END -->", readme_latest(snap, d, inc))
        update_changelog(root / "CHANGELOG.md", snap, d, inc)
    return {"snapshot": snap, "diff": d, "inconsistencies": inc}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="xai-docs-watch")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch pages, write snapshot, report, README block and changelog")
    r.add_argument("--root", default=".", help="repository root (default: current directory)")
    r.add_argument("--offline", help="read pages from this directory instead of the network (tests)")
    r.add_argument("--min-pages", type=int, default=1, help="exit 2 if fewer pages than this were fetched")
    a = ap.parse_args(argv)
    res = run(Path(a.root).resolve(), Path(a.offline) if a.offline else None)
    snap = res["snapshot"]
    ok = sum(1 for v in snap["pages"].values() if v.get("sha256"))
    print("snapshot %s: %d/%d pages, %d facts; added %d removed %d changed %d; possible inconsistencies %d" % (
        snap["date"], ok, len(snap["pages"]), len(snap["facts"]), len(res["diff"]["added"]), len(res["diff"]["removed"]),
        len(res["diff"]["changed"]), len(res["inconsistencies"]["differ"])))
    return 2 if ok < a.min_pages else 0


if __name__ == "__main__":
    sys.exit(main())
