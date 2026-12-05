"""Render a black quote card PNG (grayscale avatar + white text).

Layout matches the reference card (1147x550): the author\'s profile
picture on the left in grayscale, eased to black, with the quote,
author, handle and a ``Meowchi #<number>`` watermark on the right.

Speed budget: under a second even for a 2000-char quote. The three
things that used to blow the budget are gone:

* fonts are cached (``functools.lru_cache``) instead of re-reading the
  .ttf file for every candidate size;
* the quote font size is found by binary search (<= 6 wraps) instead of
  stepping 54 -> 18 two points at a time (19 wraps);
* wrapping measures with ``font.getlength`` (C) and a per-word cache,
  and long words are split by binary search instead of one
  ``textlength`` call per character;
* PNG is saved with ``optimize=False`` (``optimize=True`` re-runs the
  compressor and costs ~30-40% for no visible gain at this size).

Only Pillow is used -- it is already in ``requirements.txt`` and works
on Railway with no extra system packages or network access at runtime.
"""

from __future__ import annotations

import logging
import math
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

log = logging.getLogger("socialize.quote_image")

# Reference card is 1147x550 (aspect 2.085). 1200x576 keeps that aspect.
WIDTH, HEIGHT = 1200, 576

# Avatar panel: 45% of the width, exactly like the reference
# (520/1147). The old code used a 630px square, which squeezed the
# text column to 470px and pushed the fade too far right.
AVATAR_W = 540
# Fade: fully visible left of FADE_START, fully black right of FADE_END.
# Measured from the reference: bright at x~200/1147, mid at ~300,
# black by ~400. Scaled to 1200 wide: 170 -> 430.
FADE_START, FADE_END = 170, 430

# Text column: centred on ~877, the reference text centre (840/1147).
TEXT_LEFT, TEXT_RIGHT = 600, 1155
MAX_TEXT_W = TEXT_RIGHT - TEXT_LEFT

# Quote body: regular weight, like the reference -- the old code used
# Bold, which reads much heavier at the same size.
FONT_SANS = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "DejaVuSans.ttf"
FONT_BOLD = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "DejaVuSans-Bold.ttf"

WHITE = (255, 255, 255)
NAME_COLOR = (235, 235, 235)
HANDLE_COLOR = (145, 145, 145)
MARK_COLOR = (140, 140, 140)

MAX_TEXT_CHARS = 2000
MAX_BODY_LINES = 7
MAX_BODY_H = 380
BODY_MAX_SIZE = 56
BODY_MIN_SIZE = 20

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(text: str | None, *, allow_newlines: bool) -> str:
    """Strip control characters; keep the text itself untouched."""
    s = _CONTROL_RE.sub("", text or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if not allow_newlines:
        s = " ".join(s.split())
    return s


@lru_cache(maxsize=64)
def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    # Cached: a .ttf file is parsed once per (file, size), not once per
    # candidate size per render. This was the single biggest cost.
    return ImageFont.truetype(str(path), size=size)


@lru_cache(maxsize=1)
def _fade_mask() -> Image.Image:
    """Horizontal smoothstep fade: avatar on the left, black on the right.

    smoothstep (3t^2 - 2t^3) eases in and out, which is what the
    reference fade does -- a linear ramp looks like a hard diagonal
    by comparison. Built once (1200 values) and reused every render.
    """
    row = bytearray(WIDTH)
    span = FADE_END - FADE_START
    for x in range(WIDTH):
        if x <= FADE_START:
            row[x] = 0
        elif x >= FADE_END:
            row[x] = 255
        else:
            t = (x - FADE_START) / span
            row[x] = int(255 * (3 * t * t - 2 * t * t * t))
    one_px = Image.frombytes("L", (WIDTH, 1), bytes(row))
    # Nearest keeps the row exact; the row itself is already smooth.
    return one_px.resize((WIDTH, HEIGHT), Image.Resampling.NEAREST)


@lru_cache(maxsize=1)
def _bottom_vignette() -> Image.Image:
    """Subtle bottom darkening, like the reference (its lower-left
    corner is darker than the bright sky at the top). Max ~70/255 so
    the avatar stays readable; the text area is already black."""
    row = bytearray(HEIGHT)
    start = int(HEIGHT * 0.62)
    span = max(1, HEIGHT - start)
    for y in range(HEIGHT):
        if y <= start:
            row[y] = 0
        else:
            t = (y - start) / span
            row[y] = int(70 * t * t)
    one_px = Image.frombytes("L", (1, HEIGHT), bytes(row))
    return one_px.resize((WIDTH, HEIGHT), Image.Resampling.NEAREST)


def _cover_square(im: Image.Image, size: int) -> Image.Image:
    """Backwards-compatible square crop (kept: old name, same shape)."""
    return _cover_panel(im, size, size)


def _cover_panel(im: Image.Image, width: int, height: int) -> Image.Image:
    """Cover-crop to (width, height), then grayscale + gentle punch.

    The avatar is a square Discord pfp; the panel is 540x576, so this
    crops the sides, never stretches. Grayscale is done on the crop,
    and contrast/brightness are nudged so a washed-out pfp still reads
    as crisp black-and-white like the reference.
    """
    if im.mode in ("RGBA", "LA", "PA"):
        background = Image.new("RGB", im.size, (0, 0, 0))
        background.paste(im, mask=im.split()[-1])
        im = background
    else:
        im = im.convert("RGB")
    w, h = im.size
    if w == 0 or h == 0:
        return Image.new("RGB", (width, height), (20, 20, 20))
    # Shrink huge avatars once before the LANCZOS cover resize.
    if max(w, h) > 1024:
        im.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        w, h = im.size
    scale = max(width / w, height / h)
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - width) // 2
    top = (nh - height) // 2
    cropped = im.crop((left, top, left + width, top + height))
    gray = ImageOps.grayscale(cropped).convert("RGB")
    gray = ImageEnhance.Contrast(gray).enhance(1.06)
    gray = ImageEnhance.Brightness(gray).enhance(1.03)
    return gray


def _split_long_word(word: str, font: ImageFont.FreeTypeFont, max_width: int,
                     cache: dict[str, float]) -> list[str]:
    """Split one over-wide word by binary search, not per-character.

    The old per-character loop called ``textlength`` once per char.
    Binary search needs O(log n) ``getlength`` calls per chunk.
    """
    parts: list[str] = []
    rest = word
    while rest:
        if _length(rest, font, cache) <= max_width:
            parts.append(rest)
            break
        lo, hi = 1, len(rest)
        # Largest prefix that still fits.
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _length(rest[:mid], font, cache) <= max_width:
                lo = mid
            else:
                hi = mid - 1
        cut = max(1, lo)
        parts.append(rest[:cut])
        rest = rest[cut:]
    return parts


def _length(text: str, font: ImageFont.FreeTypeFont, cache: dict[str, float]) -> float:
    got = cache.get(text)
    if got is None:
        got = font.getlength(text)
        cache[text] = got
    return got


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Greedy word wrap. One pass; word lengths are cached."""
    cache: dict[str, float] = {}
    lines: list[str] = []
    for para in (text or "").splitlines() or [""]:
        words: list[str] = []
        for word in para.split():
            if _length(word, font, cache) <= max_width:
                words.append(word)
            else:
                words.extend(_split_long_word(word, font, max_width, cache))
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            trial = f"{cur} {word}"
            if _length(trial, font, cache) <= max_width:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def _line_h(font: ImageFont.FreeTypeFont) -> int:
    a, d = font.getmetrics()
    return a + d


def _block_h(lines: list[str], font: ImageFont.FreeTypeFont, spacing: int) -> int:
    if not lines:
        return 0
    return _line_h(font) * len(lines) + spacing * max(0, len(lines) - 1)


def _fits(text: str, size: int, max_width: int) -> tuple[bool, list[str]]:
    """Does `text` fit at this size within the body budget?"""
    font = _font(FONT_SANS, size)
    spacing = max(6, int(size * 0.25))
    lines = _wrap(text, font, max_width)
    return (
        len(lines) <= MAX_BODY_LINES
        and _block_h(lines, font, spacing) <= MAX_BODY_H
        and all(font.getlength(ln) <= max_width for ln in lines if ln),
        lines,
    )


def _fit_body(text: str, max_width: int) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Binary-search the largest body size that fits (regular weight).

    Sizes are searched largest-first; 56 -> 20 needs at most 6 wraps
    instead of 19. If nothing fits, fall back to the minimum size and
    truncate to the line budget with an ellipsis.
    """
    lo, hi = BODY_MIN_SIZE, BODY_MAX_SIZE
    best: tuple[int, list[str]] | None = None
    while lo <= hi:
        mid = (lo + hi) // 2
        ok, lines = _fits(text, mid, max_width)
        if ok:
            best = (mid, lines)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is not None:
        size, lines = best
        font = _font(FONT_SANS, size)
        return font, lines, max(6, int(size * 0.25))
    font = _font(FONT_SANS, BODY_MIN_SIZE)
    spacing = max(6, int(BODY_MIN_SIZE * 0.25))
    lines = _wrap(text, font, max_width)[:MAX_BODY_LINES]
    if lines:
        # Truncate the last line so it fits, with a real ellipsis.
        last = lines[-1]
        while last and font.getlength(last + "\u2026") > max_width:
            last = last[:-1]
        lines[-1] = last + "\u2026"
    return font, lines, spacing


def _avatar_canvas(avatar_bytes: bytes | None) -> Image.Image:
    """Black canvas with the grayscale avatar panel faded in."""
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    if not avatar_bytes:
        return canvas
    try:
        with Image.open(BytesIO(avatar_bytes)) as src:
            # Animated pfp (gif/webp): render the first frame only.
            if getattr(src, "n_frames", 1) > 1:
                src.seek(0)
            panel = _cover_panel(src.copy(), AVATAR_W, HEIGHT)
    except Exception:
        # Avatar is optional decoration: a broken download must never
        # kill the quote. Log at debug so a bad URL is still visible.
        log.debug("quote image: could not decode avatar, using black panel", exc_info=True)
        return canvas
    canvas.paste(panel, (0, 0))
    canvas = Image.composite(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)), canvas, _fade_mask())
    canvas = Image.composite(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)), canvas, _bottom_vignette())
    return canvas


def render_quote_image(
    *,
    text: str,
    display_name: str,
    username: str | None = None,
    avatar_bytes: bytes | None = None,
    quote_number: int | None = None,
) -> BytesIO:
    """Render the quote card. `quote_number` drives the watermark.

    With a number: ``Meowchi #6660`` bottom-right. Without one (legacy
    callers): plain ``Meowchi``.
    """
    body = _clean(text, allow_newlines=True)[:MAX_TEXT_CHARS].strip() or "\u2026"
    name = _clean(display_name, allow_newlines=False).strip() or "Unknown"
    handle = _clean(username, allow_newlines=False).strip().lstrip("@")
    number: int | None = None
    if quote_number is not None:
        try:
            number = int(quote_number)
        except (TypeError, ValueError):
            number = None
        if number is not None and not 1 <= number <= 1_000_000:
            number = None

    canvas = _avatar_canvas(avatar_bytes)
    draw = ImageDraw.Draw(canvas)

    qfont, lines, spacing = _fit_body(body, MAX_TEXT_W)

    name_font = _font(FONT_SANS, 26)
    handle_font = _font(FONT_SANS, 18)
    mark_font = _font(FONT_SANS, 15)

    name_line = f"- {name}"
    handle_line = f"@{handle}" if handle else ""

    quote_h = _block_h(lines, qfont, spacing)
    name_h = _line_h(name_font)
    handle_h = _line_h(handle_font) if handle_line else 0
    gap = 30
    block_h = quote_h + gap + name_h + ((8 + handle_h) if handle_line else 0)
    y = max(40, (HEIGHT - block_h) // 2)

    # Quote body, each line centred in the text column.
    lh = _line_h(qfont)
    for ln in lines:
        if ln:
            w = qfont.getlength(ln)
            draw.text((TEXT_LEFT + (MAX_TEXT_W - w) / 2, y), ln, font=qfont, fill=WHITE)
        y += lh + spacing
    y += gap - spacing
    w = name_font.getlength(name_line)
    draw.text((TEXT_LEFT + (MAX_TEXT_W - w) / 2, y), name_line, font=name_font, fill=NAME_COLOR)
    y += name_h + 8
    if handle_line:
        w = handle_font.getlength(handle_line)
        draw.text(
            (TEXT_LEFT + (MAX_TEXT_W - w) / 2, y),
            handle_line,
            font=handle_font,
            fill=HANDLE_COLOR,
        )

    # Bottom-right watermark. The number is the per-server quote number
    # (e.g. Meowchi #6660), not a global id -- it matches the
    # "Quote #<n>" the bot posts alongside the image.
    mark = f"Meowchi #{number}" if number is not None else "Meowchi"
    mw = mark_font.getlength(mark)
    draw.text((WIDTH - 28 - mw, HEIGHT - 26), mark, font=mark_font, fill=MARK_COLOR)

    out = BytesIO()
    # optimize=False: the old optimize=True cost ~30-40% of render time
    # for no visible difference at this size. compress_level 6 is the
    # Pillow default and is fast.
    canvas.save(out, format="PNG", optimize=False, compress_level=6)
    out.seek(0)
    return out
