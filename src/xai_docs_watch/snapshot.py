"""Snapshots: facts and hashes only. Full page text is never written to disk by this tool."""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from pathlib import Path

from .extract import extract, normalize_text, sha256_text

JST = dt.timezone(dt.timedelta(hours=9), "JST")
SCHEMA = 1
KEEP = 8


def build_snapshot(fetched: dict, now: dt.datetime | None = None, entities: dict | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    pages, facts, specs = {}, [], []
    entities = entities or {}
    for page, r in fetched.items():
        if r["status"] != 200 or not (r["text"] or "").strip() or r.get("error"):
            pages[page] = {"url": r["url"], "status": r["status"],
                           "error": r.get("error") or "missing usable Markdown", "sha256": None, "facts": 0}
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


def dated_files(directory: Path) -> list[Path]:
    """Keep unrelated files and directories out of history selection and pruning."""
    files = []
    for f in directory.glob("????-??-??.json"):
        if f.is_symlink() or not f.is_file():
            continue
        try:
            date = dt.date.fromisoformat(f.stem)
        except ValueError:
            continue
        if date.isoformat() == f.stem:
            files.append(f)
    return sorted(files)


def prune(directory: Path, keep: int = KEEP) -> list[str]:
    """Keep the newest dated snapshots. Older ones stay in git history."""
    files = dated_files(directory)
    gone = files[:-keep] if keep > 0 else []
    for f in gone:
        f.unlink()
    return [f.name for f in gone]


def load(path: Path) -> dict:
    """Reject incompatible history instead of silently comparing missing data."""
    snap = json.loads(path.read_text(encoding="utf-8"))
    try:
        if snap["schema"] != SCHEMA or dt.date.fromisoformat(snap["date"]).isoformat() != snap["date"]:
            raise ValueError
        pages = snap["pages"]
        facts = snap["facts"]
        if (not isinstance(pages, dict) or not isinstance(facts, list)
                or not isinstance(snap["specs"], list)):
            raise ValueError
        if not all(isinstance(snap.get(k), str) for k in ("fetched_at_jst", "fetched_at_utc")):
            raise ValueError
        counts = Counter(f["page"] for f in facts)
        for page, item in pages.items():
            if (not isinstance(item, dict) or not {"url", "status", "sha256", "facts", "error"} <= item.keys()
                    or item["facts"] != counts[page]
                    or (item["sha256"] is not None and not isinstance(item["sha256"], str))):
                raise ValueError
        keys = set()
        for fact in facts:
            if (fact["page"] not in pages or not pages[fact["page"]]["sha256"]
                    or fact["kind"] not in ("prose", "table") or fact["key"] in keys
                    or not all(isinstance(fact[k], str) for k in ("key", "text", "section"))):
                raise ValueError
            values = fact["value"] if fact["kind"] == "table" else fact["quantities"]
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError
            keys.add(fact["key"])
        for spec in snap["specs"]:
            if (spec["page"] not in pages or not pages[spec["page"]]["sha256"]
                    or not all(isinstance(spec[k], str)
                               for k in ("attribute", "entity", "qualifier", "value", "text"))):
                raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("Invalid or unsupported snapshot %s" % path.name) from exc
    return snap


def previous(directory: Path, before_date: str) -> dict | None:
    """Most recent snapshot strictly older than before_date, or None."""
    files = [f for f in dated_files(directory) if f.stem < before_date]
    if not files:
        return None
    snap = load(files[-1])
    if snap["date"] != files[-1].stem:
        raise ValueError("Snapshot date does not match %s" % files[-1].name)
    return snap
