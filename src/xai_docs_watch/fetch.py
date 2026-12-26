"""Fetch the configured public Markdown pages using the standard library."""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

USER_AGENT = "xai-docs-watch/0.1 (weekly drift monitor; +https://github.com/proofgauge/xai-docs-watch)"
MAX_BYTES = 4 * 1024 * 1024
MARKDOWN_TYPES = {"text/markdown", "text/x-markdown", "application/markdown"}


def load_sources(path: Path) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(cfg, dict) or not isinstance(cfg.get("base"), str):
        raise ValueError("Expected a base URL in sources.json")
    base = cfg["base"].rstrip("/")
    parts = urlsplit(base)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.query or parts.fragment):
        raise ValueError("Expected a public HTTPS base URL without credentials or query parameters")
    pages = cfg.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError("Expected a nonempty list of pages")
    filenames = set()
    for page in pages:
        if (not isinstance(page, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", page)
                or any(part in ("", ".", "..") for part in page.split("/"))):
            raise ValueError("Expected relative page paths in sources.json")
        name = page.replace("/", "__")
        if name in filenames:
            raise ValueError("Duplicate page or ambiguous offline filename: %s" % page)
        filenames.add(name)
    entities = cfg.get("entities", {})
    if not isinstance(entities, dict) or not all(isinstance(v, str) for v in entities.values()):
        raise ValueError("Expected a mapping from pages to model names")
    cfg["urls"] = {p: "%s/%s.md" % (base, p) for p in pages}
    return cfg


def _failed(status, reason, ctype="") -> dict:
    return {"status": status, "content_type": ctype, "text": None, "error": reason}


def _read_page(stream, status: int, ctype: str, length: str | None = None) -> dict:
    """Validate the entire response before allowing it into the comparison."""
    if status != 200:
        return _failed(status, "HTTP %s" % status, ctype)
    if ctype.partition(";")[0].strip().lower() not in MARKDOWN_TYPES:
        return _failed(status, "expected Markdown content type", ctype)
    if length is not None and not re.fullmatch(r"[0-9]{1,20}", length):
        return _failed(status, "invalid Content-Length", ctype)
    if length is not None and int(length) > MAX_BYTES:
        return _failed(status, "page exceeds size limit", ctype)
    body = stream.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        return _failed(status, "page exceeds size limit", ctype)
    if length is not None and int(length) != len(body):
        return _failed(status, "incomplete response", ctype)
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _failed(status, "invalid UTF-8", ctype)
    if not text.strip() or "\x00" in text:
        return _failed(status, "empty or binary response", ctype)
    if re.match(r"\s*(?:<!doctype\s+html\b|<html\b)", text, re.I):
        return _failed(status, "HTML in Markdown response", ctype)
    return {"status": status, "content_type": ctype, "text": text, "error": None}


def fetch_one(url: str, timeout: int = 30, retries: int = 2) -> dict:
    """Retry transport and 5xx failures only. Never publish a raw exception message."""
    if retries < 0:
        raise ValueError("retries must be nonnegative")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/markdown"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return _read_page(r, r.status, r.headers.get("Content-Type", ""),
                                  r.headers.get("Content-Length"))
        except urllib.error.HTTPError as e:
            # On older Python versions a bodyless HTTPError has no initialized
            # response wrapper. Cleanup must not hide the HTTP status or cause
            # a rate-limited request to be retried.
            if e.fp is not None:
                with suppress(OSError, http.client.HTTPException):
                    e.close()
            last = _failed(e.code, "HTTP %d" % e.code)
            if e.code < 500:
                return last
        except (OSError, http.client.HTTPException) as e:
            last = _failed(None, "request failed (%s)" % type(e).__name__)
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    return last


def fetch_all(cfg: dict, delay: float = 0.4) -> dict:
    out = {}
    for page, url in cfg["urls"].items():
        if out:
            time.sleep(delay)
        out[page] = dict(fetch_one(url), url=url)
    return out


def read_dir(cfg: dict, directory: Path) -> dict:
    """Offline mode uses the same page checks as network responses."""
    out = {}
    for page, url in cfg["urls"].items():
        f = Path(directory) / (page.replace("/", "__") + ".md")
        try:
            with f.open("rb") as stream:
                response = _read_page(stream, 200, "text/markdown")
        except FileNotFoundError:
            response = _failed(404, "missing fixture")
        except OSError:
            response = _failed(None, "unreadable fixture")
        out[page] = dict(response, url=url)
    return out
