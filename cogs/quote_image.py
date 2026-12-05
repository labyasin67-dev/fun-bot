"""Render a black 'Make it a Quote' style PNG (avatar + white text)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 1200, 630
FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT_SANS = FONTS / "DejaVuSans.ttf"
FONT_BOLD = FONTS / "DejaVuSans-Bold.ttf"

WHITE = (255, 255, 255)
NAME_COLOR = (230, 230, 230)
HANDLE_COLOR = (150, 150, 150)
MARK_COLOR = (90, 90, 90)


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size=size)


def _cover_square(im: Image.Image, size: int) -> Image.Image:
    im = im.convert("RGB")
    w, h = im.size
    if w == 0 or h == 0:
        return Image.new("RGB", (size, size), (20, 20, 20))
    scale = max(size / w, size / h)
    nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - size) // 2
    top = (nh - size) // 2
    return ImageOps.grayscale(im.crop((left, top, left + size, top + size))).convert("RGB")


def _chunks(draw: ImageDraw.ImageDraw, word: str, font, max_width: int) -> list[str]:
    if draw.textlength(word, font=font) <= max_width:
        return [word]
    parts: list[str] = []
    buf = ""
    for ch in word:
        trial = buf + ch
        if buf and draw.textlength(trial, font=font) > max_width:
            parts.append(buf)
            buf = ch
        else:
            buf = trial
    if buf:
        parts.append(buf)
    return parts


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for para in (text or "").splitlines() or [""]:
        words: list[str] = []
        for word in para.split():
            words.extend(_chunks(draw, word, font, max_width))
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            trial = f"{cur} {word}"
            if draw.textlength(trial, font=font) <= max_width:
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


def render_quote_image(
    *,
    text: str,
    display_name: str,
    username: str | None = None,
    avatar_bytes: bytes | None = None,
) -> BytesIO:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    if avatar_bytes:
        try:
            av = _cover_square(Image.open(BytesIO(avatar_bytes)), HEIGHT)
            canvas.paste(av, (0, 0))
            fade = Image.new("L", (WIDTH, 1))
            pix = fade.load()
            start, end = 300, 720
            for x in range(WIDTH):
                if x <= start:
                    pix[x, 0] = 0
                elif x >= end:
                    pix[x, 0] = 255
                else:
                    pix[x, 0] = int(255 * ((x - start) / (end - start)))
            mask = fade.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)
            canvas = Image.composite(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)), canvas, mask)
        except Exception:
            canvas = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))

    draw = ImageDraw.Draw(canvas)
    text_left, text_right = 680, 1150
    max_w = text_right - text_left
    body = (text or "").strip() or " "
    font_size = 54
    qfont = _font(FONT_BOLD, font_size)
    spacing = 8
    lines: list[str] = []
    while font_size >= 18:
        qfont = _font(FONT_BOLD, font_size)
        spacing = max(6, font_size // 8)
        lines = _wrap(draw, body, qfont, max_w)
        overflow = any(draw.textlength(ln, font=qfont) > max_w for ln in lines if ln)
        if _block_h(lines, qfont, spacing) <= 390 and not overflow and len(lines) <= 10:
            break
        font_size -= 2
    else:
        qfont = _font(FONT_BOLD, 18)
        spacing = 6
        lines = _wrap(draw, body, qfont, max_w)
        if len(lines) > 10:
            lines = lines[:10]
            lines[-1] = (lines[-1].rstrip() + "…")[: max(1, len(lines[-1]))]

    name_font = _font(FONT_SANS, 22)
    handle_font = _font(FONT_SANS, 16)
    mark_font = _font(FONT_SANS, 14)
    name_line = f"- {(display_name or 'Unknown').strip()}"
    handle = (username or "").strip().lstrip("@")
    handle_line = f"@{handle}" if handle else ""

    quote_h = _block_h(lines, qfont, spacing)
    name_h = _line_h(name_font)
    handle_h = _line_h(handle_font) if handle_line else 0
    gap = 28
    block_h = quote_h + gap + name_h + ((8 + handle_h) if handle_line else 0)
    y = max(40, (HEIGHT - block_h) // 2)
    lh = _line_h(qfont)
    for ln in lines:
        w = draw.textlength(ln, font=qfont)
        draw.text((text_left + (max_w - w) / 2, y), ln, font=qfont, fill=WHITE)
        y += lh + spacing
    y += gap - spacing
    w = draw.textlength(name_line, font=name_font)
    draw.text((text_left + (max_w - w) / 2, y), name_line, font=name_font, fill=NAME_COLOR)
    y += name_h + 8
    if handle_line:
        w = draw.textlength(handle_line, font=handle_font)
        draw.text((text_left + (max_w - w) / 2, y), handle_line, font=handle_font, fill=HANDLE_COLOR)

    mark = "Meowchi"
    mw = draw.textlength(mark, font=mark_font)
    draw.text((WIDTH - 24 - mw, HEIGHT - 28), mark, font=mark_font, fill=MARK_COLOR)

    out = BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out
