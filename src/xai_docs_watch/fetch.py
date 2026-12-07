"""Fetch the configured pages. Standard library only. One polite request per page."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "xai-docs-watch/0.1 (weekly drift monitor; +https://github.com/proofgauge/xai-docs-watch)"


def load_sources(path: Path) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    base = cfg["base"].rstrip("/")
    cfg["urls"] = {p: "%s/%s.md" % (base, p) for p in cfg["pages"]}
    return cfg


def fetch_one(url: str, timeout: int = 30, retries: int = 2) -> dict:
    """-> {'status': int|None, 'content_type': str, 'text': str|None, 'error': str|None}"""
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/markdown"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                ctype = r.headers.get("Content-Type", "")
                status = r.status
            text = body.decode("utf-8", errors="replace")
            ok = status == 200 and "markdown" in ctype.lower()
            return {"status": status, "content_type": ctype, "text": text if ok else None,
                    "error": None if ok else "unexpected content type %r" % ctype}
        except urllib.error.HTTPError as e:
            last = {"status": e.code, "content_type": "", "text": None, "error": "HTTP %d" % e.code}
            if e.code < 500:
                return last
        except Exception as e:  # network errors, timeouts
            last = {"status": None, "content_type": "", "text": None, "error": "%s: %s" % (type(e).__name__, e)}
        time.sleep(1.5 * (attempt + 1))
    return last


def fetch_all(cfg: dict, delay: float = 0.4) -> dict:
    out = {}
    for page, url in cfg["urls"].items():
        out[page] = dict(fetch_one(url), url=url)
        time.sleep(delay)
    return out


def read_dir(cfg: dict, directory: Path) -> dict:
    """Offline mode for tests: pages are read from <dir>/<page with / replaced by __>.md"""
    out = {}
    for page, url in cfg["urls"].items():
        f = Path(directory) / (page.replace("/", "__") + ".md")
        if f.exists():
            out[page] = {"status": 200, "content_type": "text/markdown", "text": f.read_text(encoding="utf-8"), "error": None, "url": url}
        else:
            out[page] = {"status": 404, "content_type": "", "text": None, "error": "missing fixture", "url": url}
    return out
