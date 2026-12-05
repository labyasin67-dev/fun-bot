"""Creator Integration: upload alerts per server for YouTube, TikTok,
Dailymotion, Spotify and Google News.

Admins paste a channel link, @handle or channel ID (or a Google query / Spotify
link), pick a Discord channel and an optional ping. The bot polls each platform
and posts new uploads. Works from both the dashboard (Creator Integration page)
and the `.creator` commands, e.g. `.creator add <link> #channel`.

Twitch live alerts are handled separately by cogs.twitch_alerts (members link
their own channel). Legacy creator_alerts rows with platform='twitch' are kept
but are no longer offered or polled.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from cogs.creator_platforms import (
    PLATFORMS,
    PlatformError,
    fetch_platform,
    normalize_platform,
    parse_creator_input,
    platform_label,
    source_url,
)
from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed, text_layout

if TYPE_CHECKING:
    from main import SocializeBot

log = logging.getLogger("socialize.creator")

RETIRED_PLATFORMS = frozenset({"twitch"})
TWITCH_MOVED = (
    "Twitch live alerts now use Creator Integration → Twitch alerts, or `/twitch link`. "
    "This form no longer adds Twitch channels."
)

POLL_MINUTES = 5
MAX_ALERTS_PER_GUILD = 25
MAX_POSTS_PER_POLL = 3
MAX_BODY = 3_000_000
DEFAULT_MESSAGE = "{ping} **{channel}** just posted a new video: **{title}**\n{url}"
PING_TYPES = ("none", "everyone", "here", "role")
PLACEHOLDERS = "{title} {url} {channel} {ping}"
FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
PAGE_HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"}

CHANNEL_ID_RE = re.compile(r"UC[0-9A-Za-z_-]{22}")
HANDLE_RE = re.compile(r"[A-Za-z0-9._-]{3,30}")
PAGE_ID_PATTERNS = (
    re.compile(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[0-9A-Za-z_-]{22})"'),
    re.compile(r'"externalId":"(UC[0-9A-Za-z_-]{22})"'),
    re.compile(r'<meta itemprop="(?:identifier|channelId)" content="(UC[0-9A-Za-z_-]{22})"'),
)
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS creator_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    num INTEGER NOT NULL,
    platform TEXT NOT NULL DEFAULT 'youtube',
    yt_channel_id TEXT NOT NULL,
    yt_name TEXT NOT NULL DEFAULT '',
    discord_channel_id INTEGER NOT NULL,
    ping_type TEXT NOT NULL DEFAULT 'none',
    ping_role_id INTEGER,
    message TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    UNIQUE (guild_id, num),
    UNIQUE (guild_id, platform, yt_channel_id)
);
CREATE TABLE IF NOT EXISTS creator_seen (
    alert_id INTEGER NOT NULL,
    video_id TEXT NOT NULL,
    PRIMARY KEY (alert_id, video_id)
);
"""


class CreatorError(Exception):
    """A message that is safe to show to the person who ran the command or form."""


@dataclass
class Video:
    video_id: str
    title: str
    url: str
    published: str


@dataclass
class Feed:
    channel_name: str
    videos: list[Video]  # newest first, as YouTube lists them


def _alert_platform(alert: Any) -> str:
    try:
        return (alert["platform"] or "youtube") if alert["platform"] else "youtube"
    except Exception:
        return "youtube"


def _detect_platform_from_link(link: str) -> str:
    low = (link or "").lower()
    if "twitch.tv" in low or low.startswith("twitch:"):
        return "twitch"
    if "tiktok.com" in low or low.startswith("tiktok:"):
        return "tiktok"
    if "dailymotion.com" in low:
        return "dailymotion"
    if "spotify.com" in low or low.startswith("spotify:"):
        return "spotify"
    return "youtube"


def _split_platform_target(target: str) -> tuple[str | None, str | None]:
    """Split 'twitch #1' / 'twitch: #1' / 'twitch' into (platform, rest).

    Returns (None, target) when no platform prefix is present, and
    (platform, None) when the target is just a platform name.
    """
    text = (target or "").strip()
    if not text:
        return None, None
    parts = re.split(r"[\s:]+", text, maxsplit=1)
    plat = normalize_platform(parts[0]) if parts else None
    if plat is None:
        return None, text
    if len(parts) == 1:
        return plat, None
    return plat, parts[1].strip() or None


# ---------------------------------------------------------------- pure helpers

def parse_channel_input(text: str) -> tuple[str | None, str | None]:
    """Return (channel_id, page_url). Exactly one is set, or both None if unusable."""
    raw = (text or "").strip().strip("<>").strip()
    if not raw:
        return None, None
    if CHANNEL_ID_RE.fullmatch(raw):
        return raw, None
    if raw.startswith("@"):
        handle = raw[1:]
        return (None, f"https://www.youtube.com/@{handle}") if HANDLE_RE.fullmatch(handle) else (None, None)
    if "." not in raw and "/" not in raw and HANDLE_RE.fullmatch(raw):
        return None, f"https://www.youtube.com/@{raw}"
    candidate = raw if "://" in raw else "https://" + raw
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return None, None
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        return None, None
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return None, None
    first = parts[0]
    if first == "channel" and len(parts) > 1:
        return (parts[1], None) if CHANNEL_ID_RE.fullmatch(parts[1]) else (None, None)
    if first.startswith("@") and HANDLE_RE.fullmatch(first[1:]):
        return None, f"https://www.youtube.com/{first}"
    if first in {"c", "user"} and len(parts) > 1 and HANDLE_RE.fullmatch(parts[1]):
        return None, f"https://www.youtube.com/{first}/{parts[1]}"
    return None, None


def extract_channel_id_from_page(html: str) -> str | None:
    for pattern in PAGE_ID_PATTERNS:
        m = pattern.search(html)
        if m:
            return m.group(1)
    return None


def parse_feed(xml_text: str) -> Feed:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as err:
        raise CreatorError("YouTube sent back a feed I couldn't read.") from err
    title_el = root.find("a:title", NS)
    name = (title_el.text or "").strip() if title_el is not None else ""
    videos: list[Video] = []
    for entry in root.findall("a:entry", NS):
        vid_el = entry.find("yt:videoId", NS)
        if vid_el is None or not (vid_el.text or "").strip():
            continue
        vid = vid_el.text.strip()
        t = entry.find("a:title", NS)
        link = entry.find("a:link[@rel='alternate']", NS)
        pub = entry.find("a:published", NS)
        videos.append(
            Video(
                video_id=vid,
                title=((t.text or "").strip() if t is not None else "") or "New video",
                url=(link.get("href") if link is not None and link.get("href") else f"https://www.youtube.com/watch?v={vid}"),
                published=(pub.text or "").strip() if pub is not None else "",
            )
        )
    return Feed(channel_name=name, videos=videos)


def unseen_videos(videos: list[Video], seen: set[str]) -> list[Video]:
    """Videos not seen before, oldest first, de-duplicated by video id."""
    out: list[Video] = []
    ids: set[str] = set()
    for v in reversed(videos):
        if v.video_id in seen or v.video_id in ids:
            continue
        ids.add(v.video_id)
        out.append(v)
    return out


def ping_text(ping_type: str, role_id: int | None) -> str:
    if ping_type == "everyone":
        return "@everyone"
    if ping_type == "here":
        return "@here"
    if ping_type == "role" and role_id:
        return f"<@&{int(role_id)}>"
    return ""


def format_message(template: str | None, *, title: str, url: str, channel: str, ping_type: str, role_id: int | None) -> str:
    """Fill in the placeholders. The ping and link are always included once."""
    text = (template or "").strip() or DEFAULT_MESSAGE
    ping = ping_text(ping_type, role_id)
    has_ping = "{ping}" in text
    has_url = "{url}" in text
    text = text.replace("{title}", title).replace("{channel}", channel).replace("{url}", url).replace("{ping}", ping)
    if ping and not has_ping:
        text = f"{ping} {text}"
    if not has_url:
        text = f"{text}\n{url}"
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    text = re.sub(r"^[ \t]+", "", text)
    if len(text) > 2000:
        # Keep the link: trim the wording before it.
        keep = 2000 - len(url) - 1
        if keep <= 0:
            # The URL alone does not fit: a truncated URL is better than
            # a >2000-char message Discord would reject with 400.
            return url[:2000]
        text = text[:keep].rstrip() + "\n" + url
    return text


def allowed_mentions_for(ping_type: str, role_id: int | None) -> discord.AllowedMentions:
    if ping_type in {"everyone", "here"}:
        return discord.AllowedMentions(everyone=True, users=False, roles=False, replied_user=False)
    if ping_type == "role" and role_id:
        return discord.AllowedMentions(everyone=False, users=False, roles=[discord.Object(id=int(role_id))], replied_user=False)
    return discord.AllowedMentions.none()


def permission_warnings(guild: discord.Guild, channel: Any, ping_type: str, role: discord.Role | None) -> list[str]:
    """Plain-English problems that would stop an alert from posting or pinging."""
    if channel is None:
        return ["That Discord channel no longer exists. Pick a new one."]
    me = guild.me
    if me is None:
        return []
    perms = channel.permissions_for(me)
    out: list[str] = []
    if not perms.view_channel or not perms.send_messages:
        out.append(f"I can't send messages in #{channel.name}. Give me View Channel and Send Messages there.")
    elif not perms.embed_links:
        out.append(f"I'm missing Embed Links in #{channel.name}, so the video preview won't show.")
    if ping_type in {"everyone", "here"} and not perms.mention_everyone:
        out.append(f"I need the Mention Everyone permission in #{channel.name} for @{'everyone' if ping_type == 'everyone' else 'here'} to ping.")
    if ping_type == "role":
        if role is None:
            out.append("The role to ping no longer exists.")
        elif not role.mentionable and not perms.mention_everyone:
            out.append(f"@{role.name} isn't mentionable. Make it mentionable or give me Mention Everyone in #{channel.name}.")
    return out


# ------------------------------------------------------------------------- cog

class CreatorAlerts(commands.Cog):
    """YouTube upload alerts (Creator Integration)."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot
        self._session: aiohttp.ClientSession | None = None

    # -- lifecycle
    async def cog_load(self) -> None:
        await self.bot.db.db.executescript(SCHEMA)
        # Migration for servers that already have YouTube-only alerts.
        cur = await self.bot.db.db.execute("PRAGMA table_info(creator_alerts)")
        cols = {r[1] for r in await cur.fetchall()}
        if "platform" not in cols:
            await self.bot.db.db.execute("ALTER TABLE creator_alerts ADD COLUMN platform TEXT NOT NULL DEFAULT 'youtube'")
        await self.bot.db.db.commit()
        cur = await self.bot.db.db.execute(
            "SELECT COUNT(*) FROM creator_alerts WHERE platform = 'twitch'"
        )
        n = int((await cur.fetchone())[0])
        if n:
            log.info(
                "Creator alerts: leaving %s legacy Twitch row(s) in place; they are no longer offered or polled",
                n,
            )
        self.poll.start()

    async def cog_unload(self) -> None:
        self.poll.cancel()
        if self._session is not None and not self._session.closed:
            await self._session.close()

    def _http(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        return self._session

    # -- network
    async def _get_text(self, url: str, *, headers: dict[str, str] | None = None) -> str:
        try:
            async with self._http().get(url, headers=headers) as resp:
                if resp.status == 404:
                    raise CreatorError("I couldn't find that YouTube channel.")
                if resp.status != 200:
                    raise CreatorError(f"YouTube answered with an error ({resp.status}). Try again in a moment.")
                data = await resp.content.read(MAX_BODY)
                return data.decode("utf-8", errors="replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CreatorError("I couldn't reach YouTube right now. Try again in a moment.") from err

    async def resolve_channel(self, text: str) -> str:
        cid, page = parse_channel_input(text)
        if cid:
            return cid
        if not page:
            raise CreatorError("I couldn't read that. Paste a YouTube channel link, an @handle, or a channel ID (starts with UC).")
        html = await self._get_text(page, headers=PAGE_HEADERS)
        found = extract_channel_id_from_page(html)
        if not found:
            raise CreatorError("I couldn't find a channel at that link. Check the spelling, or paste the channel ID.")
        return found

    async def fetch_feed(self, channel_id: str) -> Feed:
        xml_text = await self._get_text(FEED_URL.format(cid=channel_id))
        return parse_feed(xml_text)

    async def resolve_for_platform(self, platform: str, text: str) -> str:
        plat = normalize_platform(platform) or "youtube"
        if plat == "youtube":
            return await self.resolve_channel(text)
        key, err = parse_creator_input(plat, text)
        if err or not key:
            raise CreatorError(err or "I could not read that.")
        return key

    async def fetch_feed_for_platform(self, platform: str, key: str) -> Feed:
        plat = normalize_platform(platform) or "youtube"
        if plat == "youtube":
            return await self.fetch_feed(key)
        try:
            pfeed = await fetch_platform(self._http(), plat, key)
        except PlatformError as err:
            raise CreatorError(str(err)) from err
        except Exception as err:
            raise CreatorError("I could not reach that platform right now. Try again in a moment.") from err
        return Feed(channel_name=pfeed.channel_name, videos=[Video(video_id=i.item_id, title=i.title, url=i.url, published=i.published) for i in pfeed.items])

    # -- storage
    async def list_alerts(self, guild_id: int) -> list[Any]:
        cur = await self.bot.db.db.execute("SELECT * FROM creator_alerts WHERE guild_id = ? ORDER BY num", (guild_id,))
        return await cur.fetchall()

    async def get_alert(self, guild_id: int, num: int) -> Any | None:
        cur = await self.bot.db.db.execute("SELECT * FROM creator_alerts WHERE guild_id = ? AND num = ?", (guild_id, num))
        return await cur.fetchone()

    async def _seen(self, alert_id: int) -> set[str]:
        cur = await self.bot.db.db.execute("SELECT video_id FROM creator_seen WHERE alert_id = ?", (alert_id,))
        return {r[0] for r in await cur.fetchall()}

    async def _mark_seen(self, alert_id: int, ids: list[str]) -> None:
        if ids:
            await self.bot.db.db.executemany(
                "INSERT OR IGNORE INTO creator_seen (alert_id, video_id) VALUES (?, ?)", [(alert_id, i) for i in ids]
            )
            await self.bot.db.db.commit()

    async def add_alert(
        self,
        guild: discord.Guild,
        link: str,
        channel: discord.TextChannel,
        ping_type: str = "none",
        role_id: int | None = None,
        message: str | None = None,
        platform: str = "youtube",
    ) -> tuple[Any, list[str]]:
        plat = normalize_platform(platform) or "youtube"
        if plat in RETIRED_PLATFORMS:
            raise CreatorError(TWITCH_MOVED)
        # Defence in depth (dashboard + command paths already scope the
        # channel picker to this guild): never post into another guild.
        try:
            channel_guild = getattr(channel, "guild", None)
        except Exception:
            channel_guild = None
        if channel_guild is not None and int(getattr(channel_guild, "id", guild.id)) != int(guild.id):
            raise CreatorError("That channel is not in this server.")
        ping_type = self._check_ping(guild, ping_type, role_id)
        existing = await self.list_alerts(guild.id)
        if len(existing) >= MAX_ALERTS_PER_GUILD:
            raise CreatorError(f"This server already has {MAX_ALERTS_PER_GUILD} alerts. Remove one first.")
        cid = await self.resolve_for_platform(plat, link)
        if any(_alert_platform(r) == plat and r["yt_channel_id"] == cid for r in existing):
            raise CreatorError(f"That {platform_label(plat)} channel already has an alert here. Edit or remove it instead.")
        feed = await self.fetch_feed_for_platform(plat, cid)
        message = self._clean_message(message)
        num = max([int(r["num"]) for r in existing], default=0) + 1
        db = self.bot.db.db
        try:
            cur = await db.execute(
                """INSERT INTO creator_alerts
                   (guild_id, num, platform, yt_channel_id, yt_name, discord_channel_id, ping_type, ping_role_id, message, enabled, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (guild.id, num, plat, cid, feed.channel_name or cid, channel.id, ping_type, role_id if ping_type == "role" else None, message, time.time()),
            )
            await db.commit()
        except sqlite3.IntegrityError as err:
            # Two concurrent adds (or a dashboard + command race) passed
            # the in-memory duplicate/limit checks: the UNIQUE constraints
            # are the real guard. Report it instead of a raw DB error.
            raise CreatorError(f"That {platform_label(plat)} channel already has an alert here. Edit or remove it instead.") from err
        # Record what already exists so old videos are never posted.
        await self._mark_seen(int(cur.lastrowid), [v.video_id for v in feed.videos])
        alert = await self.get_alert(guild.id, num)
        return alert, self.warnings_for(guild, alert)

    def _check_ping(self, guild: discord.Guild, ping_type: str, role_id: int | None) -> str:
        ping_type = (ping_type or "none").lower()
        if ping_type not in PING_TYPES:
            raise CreatorError("Ping must be none, everyone, here or a role.")
        if ping_type == "role":
            if not role_id or guild.get_role(int(role_id)) is None:
                raise CreatorError("I couldn't find that role.")
        return ping_type

    @staticmethod
    def _clean_message(message: str | None) -> str | None:
        text = (message or "").strip()
        if not text or text == DEFAULT_MESSAGE:
            return None
        if len(text) > 1500:
            raise CreatorError("That message is too long (max 1500 characters).")
        return text

    async def update_alert(self, guild: discord.Guild, num: int, **fields: Any) -> Any:
        alert = await self.get_alert(guild.id, num)
        if alert is None:
            raise CreatorError("I couldn't find that alert.")
        allowed = {"discord_channel_id", "ping_type", "ping_role_id", "message", "enabled"}
        if set(fields) - allowed:
            raise ValueError("bad fields")
        if "ping_type" in fields:
            role_id = fields.get("ping_role_id", alert["ping_role_id"])
            fields["ping_type"] = self._check_ping(guild, fields["ping_type"], role_id)
            if fields["ping_type"] != "role":
                fields["ping_role_id"] = None
        if "message" in fields:
            fields["message"] = self._clean_message(fields["message"])
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            await self.bot.db.db.execute(
                f"UPDATE creator_alerts SET {sets} WHERE id = ?", (*fields.values(), alert["id"])
            )
            await self.bot.db.db.commit()
        return await self.get_alert(guild.id, num)

    async def remove_alert(self, guild_id: int, num: int) -> bool:
        alert = await self.get_alert(guild_id, num)
        if alert is None:
            return False
        await self.bot.db.db.execute("DELETE FROM creator_seen WHERE alert_id = ?", (alert["id"],))
        await self.bot.db.db.execute("DELETE FROM creator_alerts WHERE id = ?", (alert["id"],))
        await self.bot.db.db.commit()
        return True

    async def find_alert(self, guild_id: int, target: str, platform: str | None = None) -> Any:
        """Look an alert up by its number (3 or #3) or by the channel link it was made from.

        `target` may carry a platform prefix ('twitch #1', 'twitch: <link>');
        `platform` pins the lookup to one platform.
        """
        t = (target or "").strip()
        plat_arg, rest = _split_platform_target(t)
        plat = normalize_platform(platform) or plat_arg
        lookup = rest if rest is not None else t
        # A bare platform name with no target is not a lookup.
        if plat is not None and rest is None and normalize_platform(t) is not None:
            raise CreatorError("Say which alert: a number like #1, or the channel link.")
        num_text = (lookup or "").lstrip("#")
        if num_text.isdigit():
            alert = await self.get_alert(guild_id, int(num_text))
            if alert is None:
                raise CreatorError(f"There's no alert #{num_text}. Use `.creator list` to see them.")
            if plat is not None and _alert_platform(alert) != plat:
                raise CreatorError(f"Alert #{num_text} is not a {platform_label(plat)} alert.")
            return alert
        rows = await self.list_alerts(guild_id)
        if plat is not None:
            cid = await self.resolve_for_platform(plat, lookup)
            for r in rows:
                if _alert_platform(r) == plat and r["yt_channel_id"] == cid:
                    return r
            raise CreatorError(f"This server has no {platform_label(plat)} alert for that channel. Use `.creator list` to see them.")
        # No platform given: try YouTube first, then the other platforms' parsers (no network).
        try:
            cid = await self.resolve_channel(lookup)
        except CreatorError:
            cid = None
        if cid is not None:
            for r in rows:
                if r["yt_channel_id"] == cid:
                    return r
        for other in PLATFORMS:
            if other == "youtube":
                continue
            key, _err = parse_creator_input(other, lookup)
            if key:
                for r in rows:
                    if _alert_platform(r) == other and r["yt_channel_id"] == key:
                        return r
        raise CreatorError("This server has no alert for that channel. Use `.creator list` to see them.")

    # -- display / posting helpers
    def warnings_for(self, guild: discord.Guild, alert: Any) -> list[str]:
        channel = guild.get_channel(int(alert["discord_channel_id"]))
        role = guild.get_role(int(alert["ping_role_id"])) if alert["ping_role_id"] else None
        return permission_warnings(guild, channel, alert["ping_type"], role)

    def render(self, alert: Any, video: Video, channel_name: str | None = None) -> str:
        return format_message(
            alert["message"],
            title=video.title,
            url=video.url,
            channel=channel_name or alert["yt_name"] or "this channel",
            ping_type=alert["ping_type"],
            role_id=alert["ping_role_id"],
        )

    async def _post(self, guild: discord.Guild, alert: Any, video: Video, *, test: bool = False) -> None:
        channel = guild.get_channel(int(alert["discord_channel_id"]))
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise CreatorError("The Discord channel for this alert is missing.")
        if test:
            text = "**Test alert** (no ping was sent)\n" + format_message(
                alert["message"], title=video.title, url=video.url, channel=alert["yt_name"] or "this channel",
                ping_type="none", role_id=None,
            ).replace("@everyone", "everyone").replace("@here", "here")
            mentions = discord.AllowedMentions.none()
        else:
            text = self.render(alert, video)
            mentions = allowed_mentions_for(alert["ping_type"], alert["ping_role_id"])
        try:
            await channel.send(view=text_layout(text[:2000]), allowed_mentions=mentions)
        except discord.Forbidden as err:
            raise CreatorError(f"I'm not allowed to send messages in #{channel.name}.") from err
        except discord.HTTPException as err:
            raise CreatorError("Discord rejected the message. Try again in a moment.") from err

    async def send_test(self, guild: discord.Guild, alert: Any) -> Video:
        if _alert_platform(alert) in RETIRED_PLATFORMS:
            raise CreatorError(TWITCH_MOVED)
        feed = await self.fetch_feed_for_platform(_alert_platform(alert), alert["yt_channel_id"])
        if not feed.videos:
            raise CreatorError("That channel has no public videos yet.")
        video = feed.videos[0]
        await self._post(guild, alert, video, test=True)
        return video

    # -- polling
    @tasks.loop(minutes=POLL_MINUTES)
    async def poll(self) -> None:
        try:
            cur = await self.bot.db.db.execute("SELECT * FROM creator_alerts WHERE enabled = 1")
            rows = await cur.fetchall()
        except Exception:
            log.exception("Creator alerts: could not read alerts")
            return
        by_channel: dict[tuple[str, str], list[Any]] = {}
        for r in rows:
            if _alert_platform(r) in RETIRED_PLATFORMS:
                continue
            by_channel.setdefault((_alert_platform(r), r["yt_channel_id"]), []).append(r)
        for (plat, cid), alerts in by_channel.items():
            try:
                feed = await self.fetch_feed_for_platform(plat, cid)
            except CreatorError as err:
                log.info("Creator alerts: feed %s:%s skipped (%s)", plat, cid, err)
                continue
            except Exception:
                log.exception("Creator alerts: feed %s:%s failed", plat, cid)
                continue
            for alert in alerts:
                try:
                    await self._process(alert, feed)
                except Exception:
                    log.exception("Creator alerts: alert %s failed", alert["id"])

    @poll.before_loop
    async def _before_poll(self) -> None:
        await self.bot.wait_until_ready()

    async def _process(self, alert: Any, feed: Feed) -> None:
        seen = await self._seen(int(alert["id"]))
        fresh = unseen_videos(feed.videos, seen)
        if not fresh:
            return
        # Mark only the slice that will actually be posted, oldest first,
        # before posting so a crash can never cause a repeat post. Marking
        # *all* fresh videos (and then posting fresh[-3:], the newest 3)
        # silently dropped the oldest unseen videos forever.
        to_post = fresh[:MAX_POSTS_PER_POLL]
        await self._mark_seen(int(alert["id"]), [v.video_id for v in to_post])
        guild = self.bot.get_guild(int(alert["guild_id"]))
        if guild is None:
            return
        for video in to_post:
            try:
                await self._post(guild, alert, video)
            except CreatorError as err:
                log.info("Creator alerts: could not post for alert %s: %s", alert["id"], err)
                break

    # -- commands
    @staticmethod
    def _parse_ping(guild: discord.Guild, raw: str | None) -> tuple[str, int | None]:
        text = (raw or "none").strip()
        low = text.lower().lstrip("@")
        if low in {"none", "off", "no", ""}:
            return "none", None
        if low == "everyone":
            return "everyone", None
        if low == "here":
            return "here", None
        m = re.fullmatch(r"<@&(\d{15,20})>|(\d{15,20})", text)
        role = guild.get_role(int(m.group(1) or m.group(2))) if m else None
        if role is None:
            role = discord.utils.find(lambda r: r.name.lower() == text.lstrip("@").lower(), guild.roles)
        if role is None or role.is_default():
            raise CreatorError("Ping must be `none`, `everyone`, `here`, or a role like @Subscribers.")
        return "role", role.id

    def _describe(self, guild: discord.Guild, a: Any) -> str:
        channel = guild.get_channel(int(a["discord_channel_id"]))
        where = channel.mention if channel else "*(missing channel)*"
        if a["ping_type"] == "role":
            role = guild.get_role(int(a["ping_role_id"] or 0))
            ping = f"@{role.name}" if role else "a deleted role"
        else:
            ping = {"none": "no ping", "everyone": "@everyone", "here": "@here"}.get(a["ping_type"], "no ping")
        state = "on" if a["enabled"] else "**off**"
        plat = _alert_platform(a)
        label = f"[{platform_label(plat)}] " if plat != "youtube" else ""
        return f"`#{a['num']}` {label}**{a['yt_name'] or a['yt_channel_id']}** → {where} · {ping} · {state}"

    async def _fail(self, ctx: commands.Context, err: CreatorError) -> None:
        await ctx.send(view=(make_embed("Creator Integration", str(err), color=DANGER)).to_layout(), ephemeral=True)

    async def _add_for_platform(self, ctx: commands.Context, platform: str, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        assert ctx.guild
        async with ctx.typing():
            try:
                ping_type, role_id = self._parse_ping(ctx.guild, ping)
                alert, warns = await self.add_alert(ctx.guild, link, channel, ping_type, role_id, platform=platform)
            except CreatorError as err:
                await self._fail(ctx, err)
                return
        text = self._describe(ctx.guild, alert) + "\nOld videos won't be posted. New uploads will appear within about 5 minutes."
        if warns:
            text += "\n\n⚠️ " + "\n⚠️ ".join(warns)
        await ctx.send(view=(make_embed("Alert added", text, color=WARNING if warns else SUCCESS)).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    async def _list_for_platform(self, ctx: commands.Context, platform: str | None) -> None:
        assert ctx.guild
        rows = await self.list_alerts(ctx.guild.id)
        retired = [r for r in rows if _alert_platform(r) in RETIRED_PLATFORMS]
        if platform is not None:
            rows = [r for r in rows if _alert_platform(r) == (normalize_platform(platform) or "youtube")]
        else:
            rows = [r for r in rows if _alert_platform(r) not in RETIRED_PLATFORMS]
        if not rows:
            label = f"No {platform_label(platform)} alerts yet." if platform else "No alerts yet."
            hint = f"Add one with `.creator {platform} add <link> #channel`." if platform else "Add one with `.creator add <link> #channel`."
            if platform is None and retired:
                hint += f" {len(retired)} retired Twitch alert(s) are no longer posted. Live alerts now use Creator Integration → Twitch alerts, or `/twitch link`."
            await ctx.send(view=(make_embed("Creator Integration", f"{label} {hint}", color=COLOR)).to_layout(), ephemeral=True)
            return
        lines = [self._describe(ctx.guild, r) for r in rows]
        if platform is None and retired:
            lines.append(f"_{len(retired)} retired Twitch alert(s) are no longer posted. Live alerts now use Creator Integration → Twitch alerts._")
        for r in rows:
            for w in self.warnings_for(ctx.guild, r):
                lines.append(f"⚠️ `#{r['num']}` {w}")
        title = f"{platform_label(platform)} alerts" if platform else "Creator alerts"
        await ctx.send(view=(make_embed(title, "\n".join(lines)[:4000], color=COLOR)).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    async def _remove_for_platform(self, ctx: commands.Context, platform: str | None, target: str) -> None:
        assert ctx.guild
        try:
            alert = await self.find_alert(ctx.guild.id, target, platform=platform)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await self.remove_alert(ctx.guild.id, int(alert["num"]))
        await ctx.send(view=(make_embed("Alert removed", f"Stopped alerts for **{alert['yt_name']}**.", color=SUCCESS)).to_layout())

    async def _test_for_platform(self, ctx: commands.Context, platform: str | None, target: str) -> None:
        assert ctx.guild
        async with ctx.typing():
            try:
                alert = await self.find_alert(ctx.guild.id, target, platform=platform)
                video = await self.send_test(ctx.guild, alert)
            except CreatorError as err:
                await self._fail(ctx, err)
                return
        await ctx.send(view=(make_embed("Test sent", f"Posted **{video.title}** in <#{alert['discord_channel_id']}> (no ping).", color=SUCCESS)).to_layout(), ephemeral=True)

    @commands.hybrid_group(
        name="creator",
        description="Creator upload alerts for this server (Creator Integration).",
        invoke_without_command=True,
    )
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "Creator Integration",
                "Post new uploads in a channel, with an optional @everyone, @here or role ping. Platforms: **YouTube, TikTok, Dailymotion, Spotify, Google News**.\n\n"
                "• `.creator <platform> add <link or @handle or query> #channel [everyone|here|@role|none]` — e.g. `.creator tiktok add tiktok.com/@name #posts`\n"
                "• `.creator <platform> list` / `.creator <platform> remove <#number>` / `.creator <platform> test <#number>`\n"
                "• `.creator add <link> #channel` — YouTube (or auto-detected from the link)\n"
                "• `.creator list` — all platforms\n"
                "• `.creator remove <link or #number>` / `.creator test <link or #number>`\n"
                "• `.creator message <platform> <#number> <text>` — placeholders: " + PLACEHOLDERS + "\n"
                "• `.creator ping <platform> <#number> <everyone|here|@role|none>`\n"
                "• `.creator toggle <platform> <#number> on|off`\n\n"
                "Google uses a search query instead of a link (`.creator google add cats #news`). Spotify takes an artist / show / playlist / album link and works best with API credentials set on the bot.\n"
                "Twitch live alerts are on the dashboard under **Creator Integration → Twitch alerts**, or `/twitch link`.\n\n"
                "You can also manage alerts on the dashboard under **Creator Integration**.",
            )).to_layout(), ephemeral=True)

    @creator.command(name="add", description="Post new uploads in a Discord channel (platform auto-detected from the link).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="Channel link, @handle, Spotify link or Google query", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, _detect_platform_from_link(link), link, channel, ping)

    @creator.command(name="remove", description="Remove an alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number (optionally 'platform #number')")
    async def creator_remove(self, ctx: commands.Context, target: str, extra: str | None = None) -> None:
        if extra is not None and _split_platform_target(target)[1] is None:
            target = extra
        await self._remove_for_platform(ctx, None, target)

    @creator.command(name="list", description="Show this server's creator alerts (all platforms).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, None)

    @creator.command(name="message", description="Set the alert message. Use {title} {url} {channel} {ping}.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number (optionally 'platform #number')", text="Message. Placeholders: {title} {url} {channel} {ping}")
    async def creator_message(self, ctx: commands.Context, target: str, *, text: str) -> None:
        assert ctx.guild
        plat, rest = _split_platform_target(target)
        if plat is not None and rest is None:
            parts = (text or "").strip().split(None, 1)
            if not parts:
                await self._fail(ctx, CreatorError("Say which alert: `.creator message twitch #1 <text>`.")); return
            target = parts[0]; text = parts[1] if len(parts) > 1 else ""
        try:
            alert = await self.find_alert(ctx.guild.id, target, platform=plat)
            new = (text or "").strip()
            if new.lower() in {"default", "reset"}:
                new = ""
            await self.update_alert(ctx.guild, int(alert["num"]), message=new)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await ctx.send(view=(make_embed("Message updated", f"Alert `#{alert['num']}` will use your message. Say `.creator message {alert['num']} default` to reset it.", color=SUCCESS)).to_layout())

    @creator.command(name="ping", description="Choose who gets pinged: none, everyone, here or a role.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number (optionally 'platform #number')", option="none, everyone, here or a role")
    async def creator_ping(self, ctx: commands.Context, target: str, option: str, extra: str | None = None) -> None:
        assert ctx.guild
        plat, rest = _split_platform_target(target)
        if plat is not None and rest is None and extra is not None:
            target, option = option, extra
        try:
            alert = await self.find_alert(ctx.guild.id, target, platform=plat)
            ping_type, role_id = self._parse_ping(ctx.guild, option)
            alert = await self.update_alert(ctx.guild, int(alert["num"]), ping_type=ping_type, ping_role_id=role_id)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        warns = self.warnings_for(ctx.guild, alert)
        text = self._describe(ctx.guild, alert)
        if warns:
            text += "\n\n⚠️ " + "\n⚠️ ".join(warns)
        await ctx.send(view=(make_embed("Ping updated", text, color=WARNING if warns else SUCCESS)).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @creator.command(name="toggle", description="Turn an alert on or off.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number (optionally 'platform #number')", state="on or off")
    async def creator_toggle(self, ctx: commands.Context, target: str, state: str, extra: str | None = None) -> None:
        assert ctx.guild
        plat, rest = _split_platform_target(target)
        if plat is not None and rest is None and extra is not None:
            target, state = state, extra
        if state.lower() not in {"on", "off"}:
            await self._fail(ctx, CreatorError("Say `on` or `off`."))
            return
        try:
            alert = await self.find_alert(ctx.guild.id, target, platform=plat)
            alert = await self.update_alert(ctx.guild, int(alert["num"]), enabled=1 if state.lower() == "on" else 0)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await ctx.send(view=(make_embed("Alert updated", self._describe(ctx.guild, alert), color=SUCCESS)).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @creator.command(name="test", description="Post the channel's latest video now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number (optionally 'platform #number')")
    async def creator_test(self, ctx: commands.Context, target: str, extra: str | None = None) -> None:
        if extra is not None and _split_platform_target(target)[1] is None:
            target = extra
        await self._test_for_platform(ctx, None, target)

    @creator.group(name="youtube", description="YouTube alerts.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_youtube(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "YouTube alerts",
                "• `.creator youtube add <link or @handle> #channel [everyone|here|@role|none]`\n"
                "• `.creator youtube list`\n"
                "• `.creator youtube remove <link or #number>`\n"
                "• `.creator youtube test <link or #number>` — posts the latest item now, without a ping",
            )).to_layout(), ephemeral=True)

    @creator_youtube.command(name="add", description="Post new YouTube uploads in a Discord channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="YouTube channel link, @handle or channel ID", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_youtube_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, "youtube", link, channel, ping)

    @creator_youtube.command(name="list", description="Show this server's YouTube alerts.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_youtube_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, "youtube")

    @creator_youtube.command(name="remove", description="Remove a YouTube alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number")
    async def creator_youtube_remove(self, ctx: commands.Context, target: str) -> None:
        await self._remove_for_platform(ctx, "youtube", target)

    @creator_youtube.command(name="test", description="Post the latest YouTube item now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number")
    async def creator_youtube_test(self, ctx: commands.Context, target: str) -> None:
        await self._test_for_platform(ctx, "youtube", target)

    @creator.group(name="tiktok", description="TikTok alerts.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_tiktok(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "TikTok alerts",
                "• `.creator tiktok add <link or @handle> #channel [everyone|here|@role|none]`\n"
                "• `.creator tiktok list`\n"
                "• `.creator tiktok remove <link or #number>`\n"
                "• `.creator tiktok test <link or #number>` — posts the latest item now, without a ping",
            )).to_layout(), ephemeral=True)

    @creator_tiktok.command(name="add", description="Post new TikTok uploads in a Discord channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="TikTok link or @handle", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_tiktok_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, "tiktok", link, channel, ping)

    @creator_tiktok.command(name="list", description="Show this server's TikTok alerts.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_tiktok_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, "tiktok")

    @creator_tiktok.command(name="remove", description="Remove a TikTok alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number")
    async def creator_tiktok_remove(self, ctx: commands.Context, target: str) -> None:
        await self._remove_for_platform(ctx, "tiktok", target)

    @creator_tiktok.command(name="test", description="Post the latest TikTok item now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number")
    async def creator_tiktok_test(self, ctx: commands.Context, target: str) -> None:
        await self._test_for_platform(ctx, "tiktok", target)

    @creator.group(name="dailymotion", description="Dailymotion alerts.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_dailymotion(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "Dailymotion alerts",
                "• `.creator dailymotion add <link or @handle> #channel [everyone|here|@role|none]`\n"
                "• `.creator dailymotion list`\n"
                "• `.creator dailymotion remove <link or #number>`\n"
                "• `.creator dailymotion test <link or #number>` — posts the latest item now, without a ping",
            )).to_layout(), ephemeral=True)

    @creator_dailymotion.command(name="add", description="Post new Dailymotion uploads in a Discord channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="Dailymotion link or username", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_dailymotion_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, "dailymotion", link, channel, ping)

    @creator_dailymotion.command(name="list", description="Show this server's Dailymotion alerts.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_dailymotion_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, "dailymotion")

    @creator_dailymotion.command(name="remove", description="Remove a Dailymotion alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number")
    async def creator_dailymotion_remove(self, ctx: commands.Context, target: str) -> None:
        await self._remove_for_platform(ctx, "dailymotion", target)

    @creator_dailymotion.command(name="test", description="Post the latest Dailymotion item now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number")
    async def creator_dailymotion_test(self, ctx: commands.Context, target: str) -> None:
        await self._test_for_platform(ctx, "dailymotion", target)

    @creator.group(name="spotify", description="Spotify alerts.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_spotify(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "Spotify alerts",
                "• `.creator spotify add <link or @handle> #channel [everyone|here|@role|none]`\n"
                "• `.creator spotify list`\n"
                "• `.creator spotify remove <link or #number>`\n"
                "• `.creator spotify test <link or #number>` — posts the latest item now, without a ping",
            )).to_layout(), ephemeral=True)

    @creator_spotify.command(name="add", description="Post new Spotify uploads in a Discord channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="Spotify artist / show / playlist / album link", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_spotify_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, "spotify", link, channel, ping)

    @creator_spotify.command(name="list", description="Show this server's Spotify alerts.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_spotify_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, "spotify")

    @creator_spotify.command(name="remove", description="Remove a Spotify alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number")
    async def creator_spotify_remove(self, ctx: commands.Context, target: str) -> None:
        await self._remove_for_platform(ctx, "spotify", target)

    @creator_spotify.command(name="test", description="Post the latest Spotify item now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number")
    async def creator_spotify_test(self, ctx: commands.Context, target: str) -> None:
        await self._test_for_platform(ctx, "spotify", target)

    @creator.group(name="google", description="Google News alerts.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_google(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "Google News alerts",
                "• `.creator google add <link or @handle> #channel [everyone|here|@role|none]`\n"
                "• `.creator google list`\n"
                "• `.creator google remove <link or #number>`\n"
                "• `.creator google test <link or #number>` — posts the latest item now, without a ping",
            )).to_layout(), ephemeral=True)

    @creator_google.command(name="add", description="Post new Google News uploads in a Discord channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(link="Google News search query, e.g. cats", channel="Where to post", ping="none, everyone, here or a role")
    async def creator_google_add(self, ctx: commands.Context, link: str, channel: discord.TextChannel, ping: str = "none") -> None:
        await self._add_for_platform(ctx, "google", link, channel, ping)

    @creator_google.command(name="list", description="Show this server's Google News alerts.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def creator_google_list(self, ctx: commands.Context) -> None:
        await self._list_for_platform(ctx, "google")

    @creator_google.command(name="remove", description="Remove a Google News alert.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link, @handle, or the alert number")
    async def creator_google_remove(self, ctx: commands.Context, target: str) -> None:
        await self._remove_for_platform(ctx, "google", target)

    @creator_google.command(name="test", description="Post the latest Google News item now, as a test (no ping).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="Channel link or alert number")
    async def creator_google_test(self, ctx: commands.Context, target: str) -> None:
        await self._test_for_platform(ctx, "google", target)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(CreatorAlerts(bot))
