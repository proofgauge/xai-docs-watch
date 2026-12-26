"""Markdown report, README 'latest' block and CHANGELOG entry."""

from __future__ import annotations

import re
from pathlib import Path

from .diff import _models, _sig

WORDING = (
    "Every item below is a difference between two pieces of public text, found by fixed rules. "
    "None of it says which text is right, or that anything is wrong. Pages can differ on purpose "
    "(different plan, tier, model version, or date). Each item needs a human to check."
)


def _q(s: str) -> str:
    return "`" + s[:240].replace("`", "'") + "`"


def _page_url(snap: dict, page: str) -> str:
    return snap["pages"][page]["url"] if page in snap["pages"] else page


def counts(diff: dict, inc: dict) -> dict:
    return {"added": len(diff["added"]), "removed": len(diff["removed"]), "changed": len(diff["changed"]),
            "reworded": diff["reworded"], "hash_changed": len(diff["page_hash_changed"]),
            "differ": len(inc["differ"]), "compared": inc["compared"], "agree": inc["agree"]}


def render_report(snap: dict, diff: dict, inc: dict, max_items: int = 200) -> str:
    c = counts(diff, inc)
    ok = [p for p, v in snap["pages"].items() if v.get("sha256")]
    bad = [p for p, v in snap["pages"].items() if not v.get("sha256")]
    L = []
    L.append("# xAI docs drift report: %s" % snap["date"])
    L.append("")
    L.append("Fetched: **%s** (%s UTC). Pages reached: %d of %d. Facts extracted: %d." % (
        snap["fetched_at_jst"], snap["fetched_at_utc"].replace("T", " ").rstrip("Z"), len(ok), len(snap["pages"]), len(snap["facts"])))
    L.append("")
    L.append(WORDING)
    L.append("")
    L.append("## Summary")
    L.append("")
    if diff["baseline"]:
        L.append("| Compared with snapshot | Added | Removed | Changed | Reworded (same numbers) | Pages with new hash |")
        L.append("| --- | --- | --- | --- | --- | --- |")
        L.append("| %s | %d | %d | %d | %d | %d |" % (diff["baseline"], c["added"], c["removed"], c["changed"], c["reworded"], c["hash_changed"]))
    else:
        L.append("No earlier snapshot exists, so this run is the **baseline**. Week-over-week differences start with the next run.")
    L.append("")
    L.append("Possible inconsistencies between pages: **%d** (of %d model attributes that two or more pages state; see Diff 2)." % (c["differ"], c["compared"]))
    L.append("")
    L.append("## Pages")
    L.append("")
    L.append("| Page | HTTP | Facts | sha256 of normalised text (first 12) |")
    L.append("| --- | --- | --- | --- |")
    for p, v in sorted(snap["pages"].items()):
        L.append("| [%s](%s) | %s | %d | %s |" % (p, v["url"], v["status"] if v["status"] else "error", v["facts"],
                                                  (v["sha256"] or "n/a: %s" % v["error"])[:12] if v["sha256"] else "n/a (%s)" % v["error"]))
    if bad:
        L.append("")
        L.append("Pages that could not be fetched this week are left out of the comparison. They are not reported as removed.")
    L.append("")
    L.append("## Diff 1: this snapshot against the previous one")
    L.append("")
    if not diff["baseline"]:
        L.append("Nothing to compare yet (baseline run).")
        L.append("")
    else:
        L.append("Both snapshots contain usable text for **%d** pages." % diff["compared_pages"])
        L.append("")
        if diff["skipped_pages"]:
            L.append("Fetch failed in at least one run for %s." % ", ".join(diff["skipped_pages"]))
            L.append("")
        if diff["pages_new"]:
            L.append("Pages new to the watch list: %s." % ", ".join(diff["pages_new"]))
            L.append("")
        if diff["pages_gone"]:
            L.append("The watch list no longer includes %s." % ", ".join(diff["pages_gone"]))
            L.append("")
        if diff["page_hash_changed"]:
            L.append("Pages whose normalised text changed: %s." % ", ".join("[%s](%s)" % (p, _page_url(snap, p)) for p in diff["page_hash_changed"]))
            L.append("")
        elif diff["compared_pages"]:
            L.append("No text changed on the compared pages since %s." % diff["baseline"])
            L.append("")
        else:
            L.append("No pages were comparable. This run cannot establish whether the text changed.")
            L.append("")

        def block(title, items, fmt):
            L.append("### %s (%d)" % (title, len(items)))
            L.append("")
            if not items:
                L.append("None.")
            for it in items[:max_items]:
                L.append(fmt(it))
            if len(items) > max_items:
                L.append("- ... and %d more (see the snapshot files)" % (len(items) - max_items))
            L.append("")

        def changed(item):
            old, new = item["old"], item["new"]
            lines = [
                "- [%s](%s), section %s" % (new["page"], _page_url(snap, new["page"]), _q(new["section"] or "(top)")),
                "  - before: %s" % _q(old["text"]),
                "  - now: %s" % _q(new["text"]),
            ]
            for label, signature in (("values", _sig), ("model IDs", _models)):
                if signature(old) != signature(new):
                    lines.append("  - %s %s -> %s" % (
                        label, _q(", ".join(signature(old)) or "-"), _q(", ".join(signature(new)) or "-")))
            return "\n".join(lines)

        block("Changed facts", diff["changed"], changed)
        block("Added facts", diff["added"], lambda f: "- [%s](%s), section %s: %s" % (f["page"], _page_url(snap, f["page"]), _q(f["section"] or "(top)"), _q(f["text"])))
        block("Removed facts", diff["removed"], lambda f: "- %s, section %s: %s" % (f["page"], _q(f["section"] or "(top)"), _q(f["text"])))
    L.append("## Diff 2: same entity, different values on different pages (possible inconsistency, needs human check)")
    L.append("")
    L.append("Compared: model attributes (context window; input, cached input and output price per tier; image, video and voice cost) that "
             "two or more pages state. Pages checked this run: %d. Attributes stated on two or more pages: %d. "
             "Same number everywhere: %d. Different numbers: %d. Stated on one page only (not comparable): %d." % (
                 len(ok), inc["compared"], inc["agree"], len(inc["differ"]), inc["single_page"]))
    L.append("")
    if not inc["compared"]:
        L.append("No model attributes were comparable across pages.")
        L.append("")
    elif not inc["differ"]:
        L.append("None found among the model attributes compared.")
        L.append("")
    for it in inc["differ"][:max_items]:
        L.append("- **%s**, %s, %s: possible inconsistency, needs human check" % (it["entity"], it["attribute"], it["qualifier"]))
        for pg in it["pages"]:
            for q in pg["quotes"]:
                L.append("  - [%s](%s): %s" % (pg["page"], _page_url(snap, pg["page"]), _q(q)))
    if len(inc["differ"]) > max_items:
        L.append("- ... and %d more (see the snapshot file)" % (len(inc["differ"]) - max_items))
    L.append("")
    L.append("---")
    L.append("Generated by xai-docs-watch. Method and limits: [docs/METHOD.md](../docs/METHOD.md).")
    return "\n".join(L) + "\n"


def readme_latest(snap: dict, diff: dict, inc: dict) -> str:
    c = counts(diff, inc)
    ok = sum(1 for v in snap["pages"].values() if v.get("sha256"))
    s = ["<!-- LATEST:START -->", "## Latest run", "",
         "- Snapshot **%s**, fetched %s." % (snap["date"], snap["fetched_at_jst"]),
         "- %d of %d pages reached, %d facts extracted." % (ok, len(snap["pages"]), len(snap["facts"]))]
    if diff["baseline"] and not diff["compared_pages"]:
        s.append("- No comparable pages with the %s snapshot." % diff["baseline"])
    elif diff["baseline"]:
        s.append("- Since %s: %d added, %d removed, %d changed, %d reworded with the same numbers; %d pages with new text." % (
            diff["baseline"], c["added"], c["removed"], c["changed"], c["reworded"], c["hash_changed"]))
    else:
        s.append("- First run: this is the baseline.")
    s.append("- Possible inconsistencies between pages (need human check): %d of %d comparable model attributes." % (c["differ"], c["compared"]))
    s.append("- Full report: [reports/%s.md](reports/%s.md)." % (snap["date"], snap["date"]))
    s.append("<!-- LATEST:END -->")
    return "\n".join(s)


def update_marked(path: Path, start: str, end: str, block: str, insert_after: str | None = None) -> None:
    text = path.read_text(encoding="utf-8")
    if start in text or end in text:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(end) < text.index(start):
            raise ValueError("Incomplete, duplicated or misplaced README markers")
        text = re.sub(re.escape(start) + r".*?" + re.escape(end), lambda m: block, text, flags=re.S)
    elif insert_after and insert_after in text:
        text = text.replace(insert_after, insert_after + "\n\n" + block, 1)
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    path.write_text(text, encoding="utf-8")


def changelog_entry(snap: dict, diff: dict, inc: dict) -> str:
    c = counts(diff, inc)
    if diff["baseline"] and not diff["compared_pages"]:
        line = "no comparable pages with %s" % diff["baseline"]
    elif diff["baseline"]:
        line = "+%d added, -%d removed, ~%d changed, %d reworded; %d pages with new text" % (
            c["added"], c["removed"], c["changed"], c["reworded"], c["hash_changed"])
    else:
        line = "baseline run"
    return "- %s: %d facts from %d pages; %s; possible inconsistencies: %d of %d. [report](reports/%s.md)" % (
        snap["date"], len(snap["facts"]), sum(1 for v in snap["pages"].values() if v.get("sha256")), line, c["differ"], c["compared"], snap["date"])


def update_changelog(path: Path, snap: dict, diff: dict, inc: dict) -> None:
    header = "# Changelog\n\nOne line per weekly run, newest first. Same-day re-runs replace the line for that day.\n\n"
    lines = []
    if path.exists():
        body = path.read_text(encoding="utf-8")
        lines = [l for l in body.splitlines() if l.startswith("- ")]
    entry = changelog_entry(snap, diff, inc)
    lines = [l for l in lines if not l.startswith("- %s:" % snap["date"])]
    lines.append(entry)
    lines.sort(reverse=True)
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
