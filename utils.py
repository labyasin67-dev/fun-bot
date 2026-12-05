"""Shared helpers for Components V2 cards, leveling math, and time formatting."""

from __future__ import annotations

import logging
import re
import types

log = logging.getLogger("socialize.utils")

import discord

COLOR = 0x7B5CFA
SUCCESS = 0x3BA55D
DANGER = 0xED4245
WARNING = 0xFEE75C

def tighten_v2_text(text) -> str:
    """Collapse V2 text to only needed linebreaks: no blank lines, no extra spaces."""
    import re as _re
    if text is None:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for raw in s.split("\n"):
        line = _re.sub(r"[ \t]{2,}", " ", raw.strip())
        if not line:
            continue
        out.append(line)
    return "\n".join(out)




class _Field:
    def __init__(self, name, value, inline=False):
        self.name = name
        self.value = value
        self.inline = inline


class _Footer:
    def __init__(self, text=None, icon_url=None):
        self.text = text
        self.icon_url = icon_url


class _Media:
    def __init__(self, url=None):
        self.url = url


class V2Card:
    """Drop-in replacement for discord.Embed that renders as Components V2.

    Keeps the old mutation API (set_footer, set_thumbnail, set_image,
    set_author, add_field, set_field_at, remove_field, copy) so existing
    call sites keep working. Render with .to_layout() -> LayoutView.
    """

    def __init__(self, title=None, description=None, *, color=COLOR, footer=None, url=None):
        self.title = title
        self.description = description
        self.color = color
        self.url = url
        self.fields: list[_Field] = []
        self.footer = _Footer(text=footer) if footer else _Footer()
        self.thumbnail = _Media()
        self.image = _Media()
        self.author_name = None
        self.author_icon_url = None
        self.author_url = None

    def set_footer(self, *, text=None, icon_url=None):
        self.footer = _Footer(text=text, icon_url=icon_url)
        return self

    def set_thumbnail(self, *, url=None):
        self.thumbnail = _Media(url=url)
        return self

    def set_image(self, *, url=None):
        self.image = _Media(url=url)
        return self

    def set_author(self, *, name=None, icon_url=None, url=None):
        self.author_name = name
        self.author_icon_url = icon_url
        self.author_url = url
        return self

    def add_field(self, *, name, value, inline=False):
        self.fields.append(_Field(name, value, inline))
        return self

    def set_field_at(self, index, *, name, value, inline=False):
        if 0 <= index < len(self.fields):
            self.fields[index] = _Field(name, value, inline)
        return self

    def remove_field(self, index):
        if 0 <= index < len(self.fields):
            del self.fields[index]
        return self

    def copy(self):
        c = V2Card(title=self.title, description=self.description, color=self.color, url=self.url)
        c.fields = [_Field(f.name, f.value, f.inline) for f in self.fields]
        c.footer = _Footer(text=self.footer.text, icon_url=self.footer.icon_url)
        c.thumbnail = _Media(url=self.thumbnail.url)
        c.image = _Media(url=self.image.url)
        c.author_name = self.author_name
        c.author_icon_url = self.author_icon_url
        c.author_url = self.author_url
        return c

    def to_embed(self):
        """V1: convert this card to a real discord.Embed with the same content.

        Used only by the commands that went back to V1 (flag, landmark,
        celebrity, fun). Everything else keeps rendering via to_layout().
        """
        colour = self.color
        if colour is not None and not isinstance(colour, discord.Colour):
            try:
                colour = discord.Colour(colour)
            except Exception:
                colour = None
        e = discord.Embed(
            title=self.title,
            description=self.description,
            colour=colour,
            url=self.url,
        )
        if self.author_name or self.author_icon_url or self.author_url:
            e.set_author(name=self.author_name, icon_url=self.author_icon_url, url=self.author_url)
        if self.thumbnail.url:
            e.set_thumbnail(url=self.thumbnail.url)
        if self.image.url:
            e.set_image(url=self.image.url)
        for f in self.fields:
            e.add_field(name=f.name, value=f.value, inline=f.inline)
        if self.footer.text or self.footer.icon_url:
            e.set_footer(text=self.footer.text, icon_url=self.footer.icon_url)
        return e

    def _text(self):
        parts = []
        if self.author_name:
            parts.append(f"**{self.author_name}**")
        if self.title:
            parts.append(f"## {self.title}" if self.title else "")
        if self.description:
            parts.append(self.description)
        for f in self.fields:
            if f.name:
                parts.append(f"**{f.name}**\n{f.value}")
            else:
                parts.append(f.value)
        if self.footer.text:
            parts.append(f"-# {self.footer.text}")
        # Tight V2: single linebreaks only, no blank lines, no extra spaces.
        cleaned = [tighten_v2_text(p) for p in parts if p]
        cleaned = [c for c in cleaned if c]
        return "\n".join(cleaned)

    def to_layout(self):
        """Render as a LayoutView: Container(TextDisplay, [Thumbnail/Section], [MediaGallery])."""
        TextDisplay = getattr(discord.ui, "TextDisplay", None)
        Container = getattr(discord.ui, "Container", None)
        Section = getattr(discord.ui, "Section", None)
        Thumbnail = getattr(discord.ui, "Thumbnail", None)
        MediaGallery = getattr(discord.ui, "MediaGallery", None)
        MediaGalleryItem = getattr(discord.ui, "MediaGalleryItem", None)
        Separator = getattr(discord.ui, "Separator", None)
        LayoutView = getattr(discord.ui, "LayoutView", None)
        if LayoutView is None or TextDisplay is None or Container is None:
            # Fallback for old discord.py / tests: return a stub LayoutView-like object
            class _Stub:
                def __init__(self, card):
                    self.card = card
                    self.children = []
                def add_item(self, item):
                    self.children.append(item)
            v = _Stub(self)
            return v
        container_children = []
        text = self._text()
        # If thumbnail, use Section with TextDisplay + Thumbnail; else plain TextDisplay
        if self.thumbnail.url and Thumbnail is not None and Section is not None:
            try:
                thumb = Thumbnail(self.thumbnail.url)
                container_children.append(Section(TextDisplay(text), accessory=thumb))
            except Exception:
                container_children.append(TextDisplay(text))
        else:
            if text:
                container_children.append(TextDisplay(text))
        if self.image.url and MediaGallery is not None and MediaGalleryItem is not None:
            try:
                container_children.append(MediaGallery(MediaGalleryItem(self.image.url)))
            except Exception:
                pass
        # Accent colour: Container(accent_colour=...)
        try:
            container = Container(*container_children, accent_colour=discord.Colour(self.color))
        except Exception:
            try:
                container = Container(*container_children)
            except Exception:
                container = Container(TextDisplay(text))
        view = LayoutView(timeout=None)
        try:
            view.add_item(container)
        except Exception:
            pass
        return view

    # Allow len / bool checks
    def __bool__(self):
        return True

    @property
    def author(self):
        """Compatibility: old discord.Embed.author.name / .icon_url."""
        if self.author_name is None and self.author_icon_url is None and self.author_url is None:
            return None
        return types.SimpleNamespace(name=self.author_name, icon_url=self.author_icon_url, url=self.author_url)

    @property
    def colour(self):
        return self.color

    @colour.setter
    def colour(self, value):
        self.color = value


def embed(title=None, description=None, *, color=COLOR, footer=None) -> V2Card:
    """Build a V2Card (old name kept for compatibility)."""
    return V2Card(title=title, description=description, color=color, footer=footer)


def text_layout(text: str):
    """Build a LayoutView containing only a TextDisplay (for plain replies)."""
    TextDisplay = getattr(discord.ui, "TextDisplay", None)
    Container = getattr(discord.ui, "Container", None)
    LayoutView = getattr(discord.ui, "LayoutView", None)
    if LayoutView is None or TextDisplay is None or Container is None:
        class _Stub:
            def __init__(self, t):
                self.text = t
                self.children = []
            def add_item(self, item):
                self.children.append(item)
        return _Stub(text)
    view = LayoutView(timeout=None)
    try:
        view.add_item(Container(TextDisplay(tighten_v2_text(text) or "")))
    except Exception:
        log.debug("text_layout: failed to build V2 view", exc_info=True)
    return view


def layout(*args, **kwargs):
    return text_layout("")


def level_from_xp(xp: int) -> int:
    level = 0
    remaining = xp
    while remaining >= xp_to_next(level):
        remaining -= xp_to_next(level)
        level += 1
    return level


def xp_to_next(level: int) -> int:
    return 5 * level * level + 50 * level + 100


def xp_for_level(level: int) -> int:
    total = 0
    for n in range(level):
        total += xp_to_next(n)
    return total


def level_progress(xp: int) -> tuple[int, int, int, int]:
    level = level_from_xp(xp)
    into = xp - xp_for_level(level)
    needed = xp_to_next(level)
    return level, into, needed, xp


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts: list[str] = []
    if h:
        parts.append(f"{h}h")
    if m or h:
        parts.append(f"{m}m")
    parts.append(f"{s}s")
    if h >= 24:
        d, h2 = divmod(h, 24)
        return f"{d}d {h2}h {m}m"
    return " ".join(parts)


def progress_bar(current: int, maximum: int, size: int = 10) -> str:
    if maximum <= 0:
        filled = size
    else:
        filled = max(0, min(size, round(size * current / maximum)))
    return "█" * filled + "░" * (size - filled)


SAFE_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)
NO_MENTIONS = discord.AllowedMentions.none()


USER_ID_RE = re.compile(r"^(?:<@!?(\d{15,20})>|(\d{15,20}))$")


def parse_user_id(raw: str) -> int | None:
    text = (raw or "").strip()
    match = USER_ID_RE.fullmatch(text)
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def resolve_member(guild: discord.Guild, raw: str) -> discord.Member | None:
    text = (raw or "").strip()
    if not text:
        return None
    user_id = parse_user_id(text)
    if user_id is not None:
        return guild.get_member(user_id)
    needle = text.lstrip("@").lower()
    exact: list[discord.Member] = []
    partial: list[discord.Member] = []
    for member in guild.members:
        names = {member.name.lower(), member.display_name.lower(), str(member).lower()}
        global_name = getattr(member, "global_name", None)
        if global_name:
            names.add(str(global_name).lower())
        if needle in names:
            exact.append(member)
        elif any(name.startswith(needle) for name in names):
            partial.append(member)
    if len(exact) == 1:
        return exact[0]
    if not exact and len(partial) == 1:
        return partial[0]
    return None
