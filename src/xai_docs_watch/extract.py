"""Deterministic fact extraction from markdown text.

No model, no network. The same text always gives the same facts, in the same order.
A *fact* is either a table cell (row label + column header + value) or a prose sentence that
contains a number-like quantity or a model id.
"""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal, InvalidOperation

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
UNIT_WORDS = (
    "tokens?|requests?|images?|videos?|seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|"
    "MiB|GiB|KiB|MB|GB|KB|TB|characters?|chars?|sessions?|pixels?|frames?|fps|RPS|RPM|TPM|CST|"
    "queries|calls?|steps?|turns?|agents?|files?|collections?|results?|sources?|bots?|users?|seats?|"
    "words?|pages?|connections?|retries|attempts?"
)
SUFFIX = r"(?:[kKMB]\b|\s(?:million|billion|thousand)\b)"

RE_DATE = re.compile(r"\b(%s)\s+(\d{1,2})(?:,\s*(\d{4}))?\b" % MONTHS)
RE_MONEY = re.compile(r"\$\s?(%s)(%s)?(?:\s?/\s?(1M\s+)?(%s|hr|min|sec))?" % (NUM, SUFFIX, UNIT_WORDS), re.I)
RE_PERCENT = re.compile(r"(?<![\w.])(%s)\s?%%" % NUM)
RE_UNIT = re.compile(r"(?<![\w.$])(%s)(%s)?\s?(%s)\b" % (NUM, SUFFIX, UNIT_WORDS), re.I)
RE_BARE = re.compile(r"(?<![\w.$])(%s)([kKMB])\b" % NUM)
RE_MODEL = re.compile(r"(?<![\w.-])(grok-(?:[a-z0-9]+[.-])*[a-z0-9]+)(?![\w-])", re.I)
RE_TIER = re.compile(r",\s*(?=T\d+:)")

ABBREV = {"e.g.": "e\u2024g\u2024", "i.e.": "i\u2024e\u2024", "vs.": "vs\u2024", "etc.": "etc\u2024", "approx.": "approx\u2024"}
SCALE = {"k": Decimal(1000), "m": Decimal(10) ** 6, "b": Decimal(10) ** 9,
         "thousand": Decimal(1000), "million": Decimal(10) ** 6, "billion": Decimal(10) ** 9}
UNIT_CANON = {
    "token": "token", "request": "request", "image": "image", "video": "video", "second": "sec", "sec": "sec",
    "minute": "min", "min": "min", "hour": "hr", "hr": "hr", "day": "day", "week": "week", "month": "month",
    "mib": "MiB", "gib": "GiB", "kib": "KiB", "mb": "MB", "gb": "GB", "kb": "KB", "tb": "TB",
    "character": "char", "char": "char", "session": "session", "pixel": "pixel", "frame": "frame", "fps": "fps",
    "rps": "rps", "rpm": "rpm", "tpm": "tpm", "cst": "cst", "queries": "query", "query": "query", "call": "call",
    "step": "step", "turn": "turn", "agent": "agent", "file": "file", "collection": "collection", "result": "result",
    "source": "source", "bot": "bot", "user": "user", "seat": "seat", "word": "word", "page": "page",
    "connection": "connection", "retries": "retry", "retry": "retry", "attempt": "attempt",
}


def _num(s: str, suffix: str | None) -> str:
    try:
        d = Decimal(s.replace(",", ""))
    except InvalidOperation:  # pragma: no cover
        return s
    if suffix:
        d = d * SCALE[suffix.strip().lower()]
    return format(d.normalize(), "f") if d != 0 else "0"


def _unit(u: str) -> str:
    k = u.lower()
    if k in UNIT_CANON:
        return UNIT_CANON[k]
    if k.endswith("s") and k[:-1] in UNIT_CANON:
        return UNIT_CANON[k[:-1]]
    return k


def _fmt_money(s: str) -> str:
    d = Decimal(s.replace(",", ""))
    return format(d.normalize(), "f") if d != 0 else "0"


def quantities(text: str) -> list[str]:
    """Return canonical quantity strings found in text, in order of appearance, without duplicates
    from overlapping patterns. Examples: 'usd:2.00', '500000 token', 'date:November 19 2026', '50 %'."""
    spans: list[tuple[int, int, str]] = []

    def taken(a: int, b: int) -> bool:
        return any(a < e and s < b for s, e, _ in spans)

    for m in RE_DATE.finditer(text):
        spans.append((m.start(), m.end(), "date:%s %s%s" % (m.group(1), int(m.group(2)), (" " + m.group(3)) if m.group(3) else "")))
    for m in RE_MONEY.finditer(text):
        if taken(m.start(), m.end()):
            continue
        base = _fmt_money(m.group(1))
        if m.group(2):
            base = _num(m.group(1), m.group(2))
        per = (" per %s%s" % ("1M " if m.group(3) else "", _unit(m.group(4)))) if m.group(4) else ""
        spans.append((m.start(), m.end(), "usd:%s%s" % (base, per)))
    for m in RE_UNIT.finditer(text):
        if taken(m.start(), m.end()):
            continue
        spans.append((m.start(), m.end(), "%s %s" % (_num(m.group(1), m.group(2)), _unit(m.group(3)))))
    for m in RE_PERCENT.finditer(text):
        if taken(m.start(), m.end()):
            continue
        spans.append((m.start(), m.end(), "%s %%" % _num(m.group(1), None)))
    for m in RE_BARE.finditer(text):
        if taken(m.start(), m.end()):
            continue
        spans.append((m.start(), m.end(), "%s count" % _num(m.group(1), m.group(2))))
    spans.sort()
    return [q for _, _, q in spans]


def model_ids(text: str) -> list[str]:
    seen, out = set(), []
    for m in RE_MODEL.finditer(text):
        mid = m.group(1).lower()
        if not (re.search(r"\d", mid) or mid.endswith("-latest") or mid.startswith("grok-imagine-")):
            continue
        if mid not in seen:
            seen.add(mid)
            out.append(mid)
    return out


# ---------------------------------------------------------------- text normalisation

def clean_inline(s: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"<br\s*/?>", "; ", s, flags=re.I)
    s = re.sub(r"</?[A-Za-z][^>]*>", "", s)
    s = s.replace("\\&", "&").replace("\\_", "_").replace("\\*", "*")
    s = re.sub(r"(\*\*|__)(.*?)\1", r"\2", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.*?)(?<!\s)\*(?![\w*])", r"\1", s)
    s = s.replace("`", "")
    s = s.replace("\u00a0", " ").replace("\u2011", "-")
    return re.sub(r"\s+", " ", s).strip()


def normalize_text(md: str) -> str:
    """Whole-page normalisation used for the page hash (whitespace and line endings only)."""
    return re.sub(r"[ \t]+", " ", md.replace("\r\n", "\n").replace("\r", "\n")).strip() + "\n"


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def split_sentences(text: str) -> list[str]:
    for k, v in ABBREV.items():
        text = text.replace(k, v)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z$\d\[(])", text)
    return [p.replace("\u2024", ".").strip() for p in parts if p.strip()]


def template(sentence: str) -> str:
    """Sentence with every digit run replaced by '#', used to match 'the same sentence' across weeks."""
    return re.sub(r"\d[\d,]*(?:\.\d+)?", "#", sentence.lower())[:160]



# ---------------------------------------------------------------- specs (Diff 2 inputs)
# A "spec" is one model attribute that several pages state: context window, or an input / cached input / output
# price, optionally for the long-context tier. Only narrow, fixed patterns produce specs (see docs/METHOD.md).

RE_QUAL_LOW = re.compile(r"<\s*200k|below 200k", re.I)
RE_QUAL_HIGH = re.compile(r"(?:\u2265|>=|>)\s*200k|above\b|from 200k", re.I)
RE_CTX_PROSE = re.compile(r"(?:(%s)(%s)?|(%s)(%s)?)\s+(?:token\s+)?context(?:\s+(?:window|length))?\b|context\s+(?:window|length)\s+of\s+(%s)(%s)?" % (NUM, SUFFIX, NUM, SUFFIX, NUM, SUFFIX), re.I)
RE_TRIPLE = re.compile(r"\$(%s)\s*/\s*\$(%s)\s*/\s*\$(%s)\s+per\s+1M\s+tokens\s*\(input\s*/\s*cached input\s*/\s*output\)" % (NUM, NUM, NUM), re.I)
RE_TRIPLE_ABOVE = re.compile(r"\$(%s)\s*/\s*\$(%s)\s*/\s*\$(%s)\s+(?:above|from 200k)" % (NUM, NUM, NUM), re.I)
RE_IN_OUT = re.compile(r"\$(%s)\s*/\s*1M\s+input\s+tokens\s+and\s+\$(%s)\s*/\s*1M\s+output\s+tokens" % (NUM, NUM), re.I)
PROP_ATTR = {"context window": "context", "input price": "input price", "output price": "output price",
             "cached input price": "cached input price"}


def _plain(num: str, suffix: str | None = None) -> str:
    return _num(num, suffix)


RE_MULT = re.compile(r"\b\d+(?:\.\d+)?x\b|regional|priority|batch|discount", re.I)


def spec_value(attr: str, cell: str) -> str | None:
    """Plain number for a spec cell: token count for 'context', dollar amount for prices. None if absent."""
    qs = quantities(cell)
    if attr == "context":
        for q in qs:
            if not q.startswith(("usd:", "date:")):
                return q.split(" ")[0]
        return None
    if attr == "cost":  # image / video rows: keep the unit, e.g. '0.02 per image'
        for q in qs:
            if q.startswith("usd:"):
                return q.split(":", 1)[1]
        return None
    for q in qs:
        if q.startswith("usd:"):
            return q.split(":")[1].split(" ")[0]
    return None


def _header_attr(header: str) -> str | None:
    h = header.lower()
    if h == "cost":
        return "cost"
    if "context" in h:
        return "context"
    if "cached input" in h:
        return "cached input price"
    if h.startswith("input"):
        return "input price"
    if h.startswith("output"):
        return "output price"
    return None


def _table_qual(q: str) -> str:
    if RE_QUAL_HIGH.search(q):
        return ">=200k"
    return ""


def _spec(page, section, entity, attr, qual, value, text, source):
    return {"page": page, "section": section, "entity": entity, "attribute": attr, "qualifier": qual,
            "value": value, "source": source, "text": text[:240]}


def paragraph_specs(text: str, page: str, section: str) -> list[dict]:
    """Specs from one prose paragraph. The model is the single model id named in the paragraph's first sentence."""
    sents = split_sentences(text)
    if not sents:
        return []
    ids = model_ids(sents[0])
    if len(ids) != 1:
        return []
    ent, out = ids[0], []
    skip_price = RE_MULT.search(section or "") is not None
    for idx, sent in enumerate(sents):
        nxt = sents[idx + 1] if idx + 1 < len(sents) else ""
        price_ok = not skip_price and not RE_MULT.search(sent) and not RE_MULT.search(nxt)
        m = RE_CTX_PROSE.search(sent)
        if m:
            g = m.groups()
            val = _plain(g[0], g[1]) if g[0] else _plain(g[2], g[3]) if g[2] else _plain(g[4], g[5])
            out.append(_spec(page, section, ent, "context", "", val, sent, "prose"))
        t = RE_TRIPLE.search(sent)
        if t and price_ok:
            a = RE_TRIPLE_ABOVE.search(sent)
            for attr, v in zip(("input price", "cached input price", "output price"), t.groups()):
                out.append(_spec(page, section, ent, attr, "", _plain(v), sent, "prose"))
            if a:
                for attr, v in zip(("input price", "cached input price", "output price"), a.groups()):
                    out.append(_spec(page, section, ent, attr, ">=200k", _plain(v), sent, "prose"))
        io = RE_IN_OUT.search(sent)
        if io and price_ok:
            out.append(_spec(page, section, ent, "input price", "", _plain(io.group(1)), sent, "prose"))
            out.append(_spec(page, section, ent, "output price", "", _plain(io.group(2)), sent, "prose"))
    return out


# ---------------------------------------------------------------- markdown walk

def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [clean_inline(c) for c in re.split(r"(?<!\\)\|", line)]


def _is_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", line))


def split_row_label(label: str) -> tuple[str | None, str, str]:
    """-> (entity, qualifier, normalised label). The entity is the first model id if there is one."""
    ids = model_ids(label)
    qual = ""
    m = re.search(r"\(([^)]*)\)", label)
    if m:
        qual = m.group(1).strip()
    if ids:
        return ids[0], qual, label
    base = re.sub(r"\s*\([^)]*\)", "", label).strip().lower()
    return (base or None), qual, label


def table_value(value: str) -> str:
    """Retain an exact comparison token without copying a long free-text cell."""
    return value if len(value) <= 240 else "sha256:" + sha256_text(value)


def extract_facts(md: str, page: str) -> list[dict]:
    return extract(md, page)[0]


def extract(md: str, page: str, default_entity: str | None = None) -> tuple[list[dict], list[dict]]:
    """Extract (facts, specs) from one markdown page. Deterministic. Code blocks are skipped."""
    lines = md.replace("\r\n", "\n").split("\n")
    facts: list[dict] = []
    specs: list[dict] = []
    section = ""
    in_code = False
    para: list[str] = []
    seen_keys: dict[str, int] = {}

    def add(f: dict) -> None:
        n = seen_keys.get(f["key"], 0)
        seen_keys[f["key"]] = n + 1
        if n:
            f["key"] = "%s#%d" % (f["key"], n + 1)
        f["id"] = hashlib.sha1(f["key"].encode()).hexdigest()[:12]
        facts.append(f)

    def flush_para() -> None:
        if not para:
            return
        text = clean_inline(" ".join(para))
        para.clear()
        specs.extend(paragraph_specs(text, page, section))
        for sent in split_sentences(text):
            qs = quantities(sent)
            ms = model_ids(sent)
            if not qs and not ms:
                continue
            add({"page": page, "section": section, "kind": "prose", "key": "%s|%s|p|%s" % (page, section, template(sent)),
                 "entity": ms[0] if len(ms) == 1 else None, "attribute": None, "qualifier": "",
                 "text": sent[:240], "quantities": qs, "models": ms})

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush_para()
            in_code = not in_code
            i += 1
            continue
        if in_code:
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush_para()
            section = clean_inline(m.group(2))
            i += 1
            continue
        if line.strip().startswith("|") and i + 1 < len(lines) and _is_sep(lines[i + 1]):
            flush_para()
            headers = _cells(line)
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = _cells(lines[i])
                i += 1
                if not cells:
                    continue
                entity, qual, label = split_row_label(cells[0])
                prop_table = [h.lower() for h in headers[:2]] == ["property", "value"]
                if prop_table and default_entity and cells[0].lower() in PROP_ATTR and len(cells) > 1:
                    a = PROP_ATTR[cells[0].lower()]
                    v = spec_value(a, cells[1])
                    if v is not None:
                        specs.append(_spec(page, section, default_entity, a, "", v, "%s | %s" % (cells[0], cells[1]), "table"))
                if entity and model_ids(entity) == [entity]:
                    for col, cell in list(zip(headers, cells))[1:]:
                        a = _header_attr(col)
                        v = spec_value(a, cell) if a else None
                        if v is not None:
                            specs.append(_spec(page, section, entity, a, _table_qual(qual), v, "%s | %s = %s" % (label, col, cell), "table"))
                for col, cell in list(zip(headers, cells))[1:]:
                    if not cell or cell in ("-", "\u2014", "\u2013"):
                        continue
                    subs = RE_TIER.split(cell) if re.search(r"\bT\d+:", cell) else [cell]
                    for sub in subs:
                        attr = col
                        val = sub
                        mt = re.match(r"^(T\d+):\s*(.*)$", sub)
                        if mt:
                            attr, val = "%s [%s]" % (col, mt.group(1)), mt.group(2)
                        qs = quantities(val)
                        sig = qs if qs else [table_value(re.sub(r"\s+", " ", val.lower()))]
                        add({"page": page, "section": section, "kind": "table", "key": "%s|%s|t|%s|%s" % (page, section, label.lower(), attr.lower()),
                             "entity": entity, "attribute": attr.lower(), "qualifier": qual.lower(),
                             "text": ("%s | %s = %s" % (label, attr, val))[:240], "quantities": qs, "value": sig, "models": model_ids(label + " " + val)})
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith(("<", ">")) and not stripped.startswith("> "):
            flush_para()
            i += 1
            continue
        if re.match(r"^(>\s*)?(\*|-|\d+\.)\s+", stripped):
            flush_para()
            stripped = re.sub(r"^(>\s*)?(\*|-|\d+\.)\s+", "", stripped)
        elif stripped.startswith(">"):
            stripped = stripped.lstrip("> ").strip()
            if stripped.startswith("[!"):
                i += 1
                continue
        para.append(stripped)
        i += 1
        # bullets are separate units: flush right away unless the next line continues a paragraph
        if i < len(lines) and re.match(r"^\s*(\*|-|\d+\.)\s+", lines[i]) or i >= len(lines):
            flush_para()
    flush_para()
    return facts, specs
