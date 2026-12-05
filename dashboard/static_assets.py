"""Static-asset delivery: content-hashed URLs, CSS minification, cache policy.

Why this exists
---------------
The old setup had three problems:

1. ``Cache-Control: public, max-age=31536000, immutable`` was sent for
   ``/static/*`` URLs that are *not* versioned, so a browser could keep a
   stale ``site.css`` for a year after a deploy. Only URLs that embed a
   content hash may be cached forever.
2. HTML pages (which contain a per-user top bar and a CSRF token) were
   sent as ``public`` cacheable. Shared caches must never store those.
3. The stylesheet was preloaded as ``/static/site.css`` but linked as
   ``/static/site.css?v=fh8`` — different cache keys, so browsers
   downloaded it twice. Every asset URL now goes through :func:`static_url`,
   so preload and stylesheet always agree.

How it works
------------
* :func:`static_url` returns ``/static/<name>.<hash>.<ext>`` where
  ``<hash>`` is the first 12 hex chars of the SHA-256 of the bytes that
  will actually be served (minified for ``.css``). Because the hash
  changes whenever the content changes, the URL is safe to cache forever,
  at the browser *and* at a CDN.
* If the ``STATIC_CDN_URL`` env var is set (e.g.
  ``https://cdn.example.com``), :func:`static_url` returns an absolute URL
  on that origin instead. The CDN should be configured as a *pull*
  (origin) CDN pointed at the dashboard, serving ``/static/*`` from this
  app and honouring its ``Cache-Control`` headers. No CDN configured?
  Assets are served from the app itself with the same headers — the code
  path is identical, only the host differs.
* CSS is minified in memory at first use (comments and redundant
  whitespace removed; string literals, ``calc()`` spacing and the spaces
  around ``/`` in modern ``hsl()/rgb()`` syntax are preserved, so the
  output renders identically). Source files on disk stay readable.
* :func:`cache_control_for` is the single source of truth for cache
  headers: fingerprinted assets → 1 year immutable; other static files →
  1 hour, must revalidate; everything else (dynamic HTML/JSON) →
  ``private, no-store``.

This module is stdlib-only on purpose, so it can be unit-tested without
the web stack.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"

# /static/site.<12 hex>.css  — the hash is the content hash from asset_hash().
_FINGERPRINT_RE = re.compile(
    r"^(?P<base>.+)\.(?P<hash>[0-9a-f]{12})(?P<ext>\.[A-Za-z0-9]+)$"
)
_STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"\s*([{}:;,])\s*")

_cache: dict[tuple[str, int, int], bytes] = {}


def cdn_base() -> str:
    """Origin that serves ``/static/*`` when a CDN is configured, else ``""``."""
    return os.getenv("STATIC_CDN_URL", "").strip().rstrip("/")


def minify_css(css: str) -> str:
    """Small, safe CSS minifier.

    String literals are parked before any whitespace/comment surgery, so
    data-URIs, ``content:`` strings and quoted font names survive
    untouched. Spaces around ``/`` (required by modern ``hsl()/rgb()``
    syntax) and inside ``calc()`` are preserved; only spaces around
    ``{}:;,`` are stripped, and a trailing ``;`` before ``}`` is dropped.
    """
    strings: list[str] = []

    def _park(match: re.Match[str]) -> str:
        strings.append(match.group(0))
        return f"\x00{len(strings) - 1}\x00"

    tmp = _STRING_RE.sub(_park, css)
    tmp = _COMMENT_RE.sub("", tmp)
    tmp = _WS_RE.sub(" ", tmp)
    tmp = _PUNCT_RE.sub(r"\1", tmp)
    tmp = tmp.replace(";}", "}").strip()
    return re.sub(
        r"\x00(\d+)\x00", lambda m: strings[int(m.group(1))], tmp
    )


def asset_bytes(name: str) -> bytes | None:
    """Bytes that will be served for a static file (minified for ``.css``)."""
    path = STATIC_DIR / name.lstrip("/")
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (name, stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    raw = path.read_bytes()
    if name.endswith(".css"):
        try:
            data = minify_css(raw.decode("utf-8")).encode("utf-8")
        except UnicodeDecodeError:
            data = raw
    else:
        data = raw
    _cache[key] = data
    return data


def asset_hash(name: str) -> str:
    """12-hex content hash of what :func:`asset_bytes` returns, or ``""``."""
    data = asset_bytes(name)
    if data is None:
        return ""
    return hashlib.sha256(data).hexdigest()[:12]


def fingerprinted(name: str) -> str:
    """``site.css`` → ``site.<hash>.css``; unknown files pass through."""
    digest = asset_hash(name)
    if not digest:
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        return name
    return f"{stem}.{digest}.{ext}"


def static_url(name: str) -> str:
    """Public URL for a static asset, fingerprinted and CDN-aware."""
    path = f"/static/{fingerprinted(name)}"
    base = cdn_base()
    return f"{base}{path}" if base else path


def is_fingerprinted(path: str) -> bool:
    """True for ``/static/site.<12hex>.css``-style URLs."""
    return bool(_FINGERPRINT_RE.match(path.rsplit("/", 1)[-1]))


def strip_fingerprint(path: str) -> str:
    """``/static/site.<hash>.css`` → ``/static/site.css`` (no-op otherwise)."""
    head, sep, tail = path.rpartition("/")
    match = _FINGERPRINT_RE.match(tail)
    if not match:
        return path
    return f"{head}{sep}{match.group('base')}{match.group('ext')}"


def cache_control_for(path: str, content_type: str = "") -> str:
    """Cache policy for a response path.

    Fingerprinted assets are immutable forever; other static files are
    revalidated hourly; everything else (personalised HTML, JSON) must
    not be stored by any cache.
    """
    if is_fingerprinted(path):
        return "public, max-age=31536000, immutable"
    if path.startswith("/static/"):
        return "public, max-age=3600, must-revalidate"
    return "private, no-store"
