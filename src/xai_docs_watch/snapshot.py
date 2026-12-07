"""Snapshots: facts and hashes only. Full page text is never written to disk by this tool."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .extract import extract, normalize_text, sha256_text

JST = dt.timezone(dt.timedelta(hours=9), "JST")
SCHEMA = 1


def build_snapshot(fetched: dict, now: dt.datetime | None = None, entities: dict | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    pages, facts, specs = {}, [], []
    entities = entities or {}
    for page, r in fetched.items():
        if r["text"] is None:
            pages[page] = {"url": r["url"], "status": r["status"], "error": r["error"], "sha256": None, "facts": 0}
            continue
        norm = normalize_text(r["text"])
        fs, sp = extract(r["text"], page, entities.get(page))
        fs = [{k: v for k, v in f.items() if k not in ("id", "models")} for f in fs]
        facts.extend(fs)
        specs.extend(sp)
        pages[page] = {"url": r["url"], "status": r["status"], "error": None, "sha256": sha256_text(norm),
                       "bytes": len(norm.encode("utf-8")), "facts": len(fs)}
    return {
        "schema": SCHEMA,
        "date": now.astimezone(JST).strftime("%Y-%m-%d"),
        "fetched_at_utc": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fetched_at_jst": now.astimezone(JST).strftime("%Y-%m-%d %H:%M:%S JST"),
        "pages": pages,
        "specs": specs,
        "facts": facts,
    }


def dumps(snap: dict) -> str:
    """One fact per line so that git diffs stay readable."""
    head = {k: v for k, v in snap.items() if k not in ("facts", "specs")}
    lines = ["{"]
    for k, v in head.items():
        lines.append("  %s: %s," % (json.dumps(k), json.dumps(v, ensure_ascii=False, sort_keys=True)))
    lines.append('  "specs": [')
    n = len(snap.get("specs", []))
    for i, f in enumerate(snap.get("specs", [])):
        lines.append("    " + json.dumps(f, ensure_ascii=False, sort_keys=True) + ("," if i < n - 1 else ""))
    lines.append("  ],")
    lines.append('  "facts": [')
    n = len(snap["facts"])
    for i, f in enumerate(snap["facts"]):
        lines.append("    " + json.dumps(f, ensure_ascii=False, sort_keys=True) + ("," if i < n - 1 else ""))
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def save(snap: dict, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / ("%s.json" % snap["date"])
    p.write_text(dumps(snap), encoding="utf-8")
    return p


def prune(directory: Path, keep: int = 8) -> list[str]:
    """Keep the newest `keep` dated snapshot files in the working tree. Older ones stay in git history."""
    files = sorted(directory.glob("????-??-??.json"))
    gone = files[:-keep] if keep and len(files) > keep else []
    for f in gone:
        f.unlink()
    return [f.name for f in gone]


def previous(directory: Path, before_date: str) -> dict | None:
    """Most recent snapshot strictly older than before_date, or None."""
    files = sorted(f for f in directory.glob("????-??-??.json") if f.stem < before_date)
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8"))
