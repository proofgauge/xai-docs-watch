"""Diff 1 (week over week) and Diff 2 (same snapshot, different pages)."""

from __future__ import annotations

from collections import defaultdict

from .extract import model_ids

KEYWORDS = ("context", "window", "price", "cost", "limit", "rate", "maximum", "minimum", "max ", "min ", "per ", "billed", "tier", "capacity")


def _sig(f: dict) -> tuple:
    if f["kind"] == "table":
        return tuple(f.get("value") or [])
    return tuple(f.get("quantities") or [])


def diff_snapshots(old: dict | None, new: dict) -> dict:
    """Week-over-week. Pages that failed to fetch in either snapshot are skipped, never reported as removed."""
    res = {"baseline": None, "skipped_pages": [], "added": [], "removed": [], "changed": [], "reworded": 0,
           "page_hash_changed": [], "pages_new": [], "pages_gone": []}
    if old is None:
        return res
    res["baseline"] = old["date"]
    ok_old = {p for p, v in old["pages"].items() if v.get("sha256")}
    ok_new = {p for p, v in new["pages"].items() if v.get("sha256")}
    comparable = ok_old & ok_new
    res["skipped_pages"] = sorted((set(old["pages"]) | set(new["pages"])) - comparable)
    res["pages_new"] = sorted(set(new["pages"]) - set(old["pages"]))
    res["pages_gone"] = sorted(set(old["pages"]) - set(new["pages"]))
    res["page_hash_changed"] = sorted(p for p in comparable if old["pages"][p]["sha256"] != new["pages"][p]["sha256"])
    o = {f["key"]: f for f in old["facts"] if f["page"] in comparable}
    n = {f["key"]: f for f in new["facts"] if f["page"] in comparable}
    for k in n:
        if k in o and _sig(o[k]) != _sig(n[k]):
            res["changed"].append({"old": o[k], "new": n[k]})
    added = [n[k] for k in n if k not in o]
    removed = [o[k] for k in o if k not in n]
    # A reworded sentence shows up as removed+added. If both carry the same numbers on the same page, count it as reworded.
    pool = defaultdict(list)
    for f in removed:
        pool[(f["page"], _sig(f))].append(f)
    keep_added = []
    for f in added:
        bucket = pool.get((f["page"], _sig(f)))
        if bucket and f["kind"] == "prose" and _sig(f):
            bucket.pop()
            res["reworded"] += 1
        else:
            keep_added.append(f)
    leftover_removed = [f for b in pool.values() for f in b] + [f for f in removed if f["kind"] != "prose"]
    # preserve original order for stable output
    order = {id(f): i for i, f in enumerate(removed)}
    leftover_removed.sort(key=lambda f: order[id(f)])
    res["added"] = keep_added
    res["removed"] = leftover_removed
    return res


def find_inconsistencies(snap: dict) -> dict:
    """Diff 2. Compare model specs (context window, input / cached input / output price, per tier) across pages.

    A group is (model id, attribute, tier). It is *comparable* when two or more pages state it. It is listed under
    'differ' when those pages do not all state the same number. This says only that two pieces of public text
    differ; it does not say which one is right, or that either is wrong. A page that lists two different numbers
    for one group is reported as differing from itself.
    """
    groups = defaultdict(lambda: defaultdict(list))
    for sp in snap.get("specs", []):
        groups[(sp["entity"], sp["attribute"], sp["qualifier"])][sp["page"]].append(sp)
    differ, agree, single = [], 0, 0
    for key in sorted(groups):
        by_page = groups[key]
        if len(by_page) < 2:
            single += 1
            continue
        values = {sp["value"] for sps in by_page.values() for sp in sps}
        if len(values) == 1:
            agree += 1
            continue
        differ.append({"entity": key[0], "attribute": key[1], "qualifier": key[2] or "standard tier",
                       "pages": [{"page": pg, "values": sorted({sp["value"] for sp in sps}),
                                  "quotes": sorted({sp["text"] for sp in sps})} for pg, sps in sorted(by_page.items())]})
    return {"differ": differ, "compared": agree + len(differ), "agree": agree, "single_page": single}
