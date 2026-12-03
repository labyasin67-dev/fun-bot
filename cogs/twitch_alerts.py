"""Creator Integration: Twitch live alerts.

Any member links their own Twitch channel (username or twitch.tv link) from the
dashboard or with `/twitch link`. Admins pick the alert channel (default: the
server's "creator integration" channel) and the mention (@everyone / @here / a
role / none). The bot polls the Twitch Helix API with an app access token
(client credentials), posts one embed per stream, and, unless the member turned
it off, updates that post when the stream ends.

Needs TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in the environment.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from cogs.creator_alerts import CreatorError, allowed_mentions_for, permission_warnings, ping_text
from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed

if TYPE_CHECKING:
    from main import SocializeBot

log = logging.getLogger("socialize.twitch")

POLL_SECONDS = 60
MISSES_BEFORE_END = 2          # Twitch can blip offline for a moment; wait for two polls.
MAX_LINKS_PER_GUILD = 200
TWITCH_PURPLE = 0x9146FF
ENDED_GREY = 0x6B6B76
DEFAULT_MESSAGE = "{ping} **{name}** is live on Twitch!"
PLACEHOLDERS = "{name} {title} {game} {url} {ping}"
PING_TYPES = ("none", "everyone", "here", "role")
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
HELIX = "https://api.twitch.tv/helix"

LOGIN_RE = re.compile(r"[A-Za-z0-9_]{3,25}")
TWITCH_HOSTS = {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "go.twitch.tv"}
# First path words on twitch.tv that are pages, not channels.
RESERVED_PATHS = {
    "directory", "videos", "downloads", "jobs", "turbo", "store", "settings", "subscriptions", "wallet",
    "friends", "inventory", "drops", "messages", "p", "popout", "embed", "moderator", "dashboard",
    "login", "signup", "search", "team", "about", "prime", "bits", "products", "broadcast",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS twitch_settings (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER,
    ping_type TEXT NOT NULL DEFAULT 'none',
    ping_role_id INTEGER,
    message TEXT,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS twitch_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    login TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    twitch_id TEXT,
    end_update INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    UNIQUE (guild_id, user_id),
    UNIQUE (guild_id, login)
);
CREATE TABLE IF NOT EXISTS twitch_streams (
    link_id INTEGER NOT NULL,
    stream_id TEXT NOT NULL,
    channel_id INTEGER,
    message_id INTEGER,
    title TEXT NOT NULL DEFAULT '',
    game TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT '',
    ended INTEGER NOT NULL DEFAULT 0,
    missed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (link_id, stream_id)
);
"""


@dataclass
class Stream:
    stream_id: str
    login: str
    name: str
    title: str
    game: str
    viewers: int
    started_at: str
    thumbnail: str


# ---------------------------------------------------------------- pure helpers

def parse_twitch_input(text: str) -> str | None:
    """Return the lower-case Twitch login from a username, @name or twitch.tv link; None if unusable."""
    raw = (text or "").strip().strip("<>").strip()
    if not raw:
        return None
    if raw.startswith("@"):
        raw = raw[1:]
    if "/" not in raw and "." not in raw and ":" not in raw:
        return raw.lower() if LOGIN_RE.fullmatch(raw) else None
    candidate = raw if "://" in raw else "https://" + raw
    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    if host not in TWITCH_HOSTS:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return None
    first = parts[0]
    if first.lower() in RESERVED_PATHS:
        return None
    return first.lower() if LOGIN_RE.fullmatch(first) else None


def twitch_url(login: str) -> str:
    return f"https://www.twitch.tv/{login}"


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def find_creator_channel(guild: Any) -> Any | None:
    """The server's creator integration channel, found by name (#creator-integration, 🎥｜creator integration, ...)."""
    best: tuple[int, Any] | None = None
    for ch in getattr(guild, "text_channels", []) or []:
        n = normalize_name(ch.name)
        if "creatorintegration" in n:
            score = 3
        elif "creator" in n and "integration" in n:
            score = 3
        elif "creatorintegrations" in n:
            score = 3
        elif "creator" in n:
            score = 1
        else:
            continue
        if best is None or score > best[0]:
            best = (score, ch)
    return best[1] if best else None


def format_message(template: str | None, *, name: str, title: str, game: str, url: str, ping_type: str, role_id: int | None) -> str:
    text = (template or "").strip() or DEFAULT_MESSAGE
    ping = ping_text(ping_type, role_id)
    has_ping = "{ping}" in text
    text = (
        text.replace("{name}", name).replace("{title}", title).replace("{game}", game or "Just Chatting")
        .replace("{url}", url).replace("{ping}", ping)
    )
    if ping and not has_ping:
        text = f"{ping} {text}"
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    text = re.sub(r"^[ \t]+", "", text)
    return text[:2000]


def parse_twitch_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h:
        return f"{h}h {m}m"
    return f"{m}m" if m else "under a minute"


def thumbnail_url(template: str, width: int = 1280, height: int = 720, bust: int | None = None) -> str:
    url = (template or "").replace("{width}", str(width)).replace("{height}", str(height))
    if url and bust:
        url += ("&" if "?" in url else "?") + f"t={bust}"
    return url


def live_embed(*, name: str, login: str, title: str, game: str, viewers: int, thumbnail: str, test: bool = False) -> discord.Embed:
    emb = discord.Embed(title=(title or "Live now")[:256], url=twitch_url(login), color=TWITCH_PURPLE)
    emb.set_author(name=f"{name} is live on Twitch" + (" (TEST)" if test else ""), url=twitch_url(login))
    emb.add_field(name="Game", value=(game or "Just Chatting")[:256], inline=True)
    emb.add_field(name="Viewers", value=f"{viewers:,}", inline=True)
    if thumbnail:
        emb.set_image(url=thumbnail)
    emb.set_footer(text="twitch.tv/" + login)
    return emb


def ended_embed(*, name: str, login: str, title: str, game: str, started_at: str, ended_at: float) -> discord.Embed:
    emb = discord.Embed(title=(title or "Stream")[:256], url=twitch_url(login), color=ENDED_GREY)
    emb.set_author(name=f"{name} was live on Twitch", url=twitch_url(login))
    start = parse_twitch_time(started_at)
    length = format_duration(ended_at - start.timestamp()) if start else None
    desc = "The stream has ended."
    if length:
        desc += f" Streamed for **{length}**."
    emb.description = desc
    emb.add_field(name="Game", value=(game or "Just Chatting")[:256], inline=True)
    emb.set_footer(text="twitch.tv/" + login)
    return emb


# ------------------------------------------------------------------- Twitch API

class TwitchAPI:
    """Minimal Helix client using an app access token (client credentials)."""

    def __init__(self, client_id: str, client_secret: str) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: str | None = None
        self._expires = 0.0
        self._session: aiohttp.ClientSession | None = None

    @classmethod
    def from_env(cls) -> "TwitchAPI | None":
        cid = os.getenv("TWITCH_CLIENT_ID", "").strip()
        secret = os.getenv("TWITCH_CLIENT_SECRET", "").strip()
        return cls(cid, secret) if cid and secret else None

    def _http(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def _ensure_token(self, force: bool = False) -> str:
        if not force and self._token and time.time() < self._expires - 60:
            return self._token
        try:
            async with self._http().post(
                TOKEN_URL,
                data={"client_id": self.client_id, "client_secret": self.client_secret, "grant_type": "client_credentials"},
            ) as resp:
                if resp.status != 200:
                    raise CreatorError("Twitch refused the bot's credentials. Check TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET.")
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CreatorError("I couldn't reach Twitch right now. Try again in a moment.") from err
        self._token = data["access_token"]
        self._expires = time.time() + float(data.get("expires_in", 3600))
        return self._token

    async def _get(self, path: str, params: list[tuple[str, str]]) -> dict:
        for attempt in (0, 1):
            token = await self._ensure_token(force=attempt == 1)
            try:
                async with self._http().get(
                    f"{HELIX}/{path}", params=params,
                    headers={"Client-Id": self.client_id, "Authorization": f"Bearer {token}"},
                ) as resp:
                    if resp.status == 401 and attempt == 0:
                        continue
                    if resp.status != 200:
                        raise CreatorError(f"Twitch answered with an error ({resp.status}). Try again in a moment.")
                    return await resp.json()
            except (aiohttp.ClientError, TimeoutError) as err:
                raise CreatorError("I couldn't reach Twitch right now. Try again in a moment.") from err
        raise CreatorError("Twitch refused the request.")

    async def get_users(self, logins: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for i in range(0, len(logins), 100):
            data = await self._get("users", [("login", l) for l in logins[i : i + 100]])
            for u in data.get("data", []):
                out[u["login"].lower()] = u
        return out

    async def get_streams(self, logins: list[str]) -> dict[str, Stream]:
        out: dict[str, Stream] = {}
        for i in range(0, len(logins), 100):
            data = await self._get("streams", [("user_login", l) for l in logins[i : i + 100]] + [("first", "100")])
            for s in data.get("data", []):
                if s.get("type") != "live":
                    continue
                login = s["user_login"].lower()
                out[login] = Stream(
                    stream_id=str(s["id"]), login=login, name=s.get("user_name") or login,
                    title=s.get("title") or "", game=s.get("game_name") or "",
                    viewers=int(s.get("viewer_count") or 0), started_at=s.get("started_at") or "",
                    thumbnail=s.get("thumbnail_url") or "",
                )
        return out


# ------------------------------------------------------------------------- cog

class TwitchAlerts(commands.Cog):
    """Twitch live alerts (Creator Integration)."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot
        self.api: TwitchAPI | None = TwitchAPI.from_env()

    @property
    def configured(self) -> bool:
        return self.api is not None

    async def cog_load(self) -> None:
        await self.bot.db.db.executescript(SCHEMA)
        await self.bot.db.db.commit()
        if self.api is None:
            log.warning("Twitch alerts: TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET not set; alerts are disabled until they are")
        else:
            self.poll.start()

    async def cog_unload(self) -> None:
        self.poll.cancel()
        if self.api is not None:
            await self.api.close()

    # -- storage
    async def get_settings(self, guild_id: int) -> dict:
        cur = await self.bot.db.db.execute("SELECT * FROM twitch_settings WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if row is None:
            return {"guild_id": guild_id, "channel_id": None, "ping_type": "none", "ping_role_id": None, "message": None, "enabled": 1}
        return dict(row)

    async def save_settings(self, guild: discord.Guild, **fields: Any) -> dict:
        allowed = {"channel_id", "ping_type", "ping_role_id", "message", "enabled"}
        if set(fields) - allowed:
            raise ValueError("bad fields")
        cur = await self.get_settings(guild.id)
        merged = {**cur, **fields}
        merged["ping_type"] = self._check_ping(guild, merged["ping_type"], merged["ping_role_id"])
        if merged["ping_type"] != "role":
            merged["ping_role_id"] = None
        merged["message"] = self._clean_message(merged["message"])
        await self.bot.db.db.execute(
            """INSERT INTO twitch_settings (guild_id, channel_id, ping_type, ping_role_id, message, enabled)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id, ping_type=excluded.ping_type,
               ping_role_id=excluded.ping_role_id, message=excluded.message, enabled=excluded.enabled""",
            (guild.id, merged["channel_id"], merged["ping_type"], merged["ping_role_id"], merged["message"], int(bool(merged["enabled"]))),
        )
        await self.bot.db.db.commit()
        return await self.get_settings(guild.id)

    @staticmethod
    def _check_ping(guild: Any, ping_type: str, role_id: int | None) -> str:
        ping_type = (ping_type or "none").lower()
        if ping_type not in PING_TYPES:
            raise CreatorError("Mention must be none, everyone, here or a role.")
        if ping_type == "role" and (not role_id or guild.get_role(int(role_id)) is None):
            raise CreatorError("I couldn't find that role.")
        return ping_type

    @staticmethod
    def _clean_message(message: str | None) -> str | None:
        text = (message or "").strip()
        if not text or text == DEFAULT_MESSAGE:
            return None
        if len(text) > 1000:
            raise CreatorError("That message is too long (max 1000 characters).")
        return text

    def resolve_channel(self, guild: Any, settings: dict) -> Any | None:
        """The configured channel, else the server's creator integration channel."""
        if settings.get("channel_id"):
            ch = guild.get_channel(int(settings["channel_id"]))
            if ch is not None:
                return ch
        return find_creator_channel(guild)

    def warnings_for(self, guild: Any, settings: dict) -> list[str]:
        channel = self.resolve_channel(guild, settings)
        if channel is None:
            return ["No alert channel is set and I couldn't find a creator integration channel. Pick one."]
        role = guild.get_role(int(settings["ping_role_id"])) if settings.get("ping_role_id") else None
        return permission_warnings(guild, channel, settings["ping_type"], role)

    async def list_links(self, guild_id: int) -> list[Any]:
        cur = await self.bot.db.db.execute("SELECT * FROM twitch_links WHERE guild_id = ? ORDER BY login", (guild_id,))
        return await cur.fetchall()

    async def get_link(self, guild_id: int, user_id: int) -> Any | None:
        cur = await self.bot.db.db.execute("SELECT * FROM twitch_links WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        return await cur.fetchone()

    async def link_channel(self, guild: Any, user_id: int, text: str) -> Any:
        """Link (or re-link) a member's own Twitch channel. One channel per member per server."""
        login = parse_twitch_input(text)
        if not login:
            raise CreatorError("I couldn't read that. Send a Twitch username or a twitch.tv link, like `name` or `https://twitch.tv/name`.")
        existing = await self.list_links(guild.id)
        mine = next((r for r in existing if int(r["user_id"]) == user_id), None)
        taken = next((r for r in existing if r["login"] == login and int(r["user_id"]) != user_id), None)
        if taken is not None:
            raise CreatorError("Someone in this server has already linked that Twitch channel.")
        if mine is None and len(existing) >= MAX_LINKS_PER_GUILD:
            raise CreatorError("This server has reached its Twitch link limit.")
        display, twitch_id, live = login, None, None
        if self.api is not None:
            users = await self.api.get_users([login])
            user = users.get(login)
            if user is None:
                raise CreatorError(f"I couldn't find a Twitch channel called **{login}**. Check the spelling.")
            display, twitch_id = user.get("display_name") or login, str(user["id"])
            live = (await self.api.get_streams([login])).get(login)
        db = self.bot.db.db
        if mine is None:
            cur = await db.execute(
                "INSERT INTO twitch_links (guild_id, user_id, login, display_name, twitch_id, end_update, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (guild.id, user_id, login, display, twitch_id, time.time()),
            )
            link_id = int(cur.lastrowid)
        else:
            link_id = int(mine["id"])
            if mine["login"] != login:
                await self._drop_streams(link_id)
            await db.execute(
                "UPDATE twitch_links SET login = ?, display_name = ?, twitch_id = ? WHERE id = ?", (login, display, twitch_id, link_id)
            )
        if live is not None:
            # Already live right now: remember it so linking never announces an old stream.
            await db.execute(
                "INSERT OR IGNORE INTO twitch_streams (link_id, stream_id, title, game, started_at, ended) VALUES (?, ?, ?, ?, ?, 0)",
                (link_id, live.stream_id, live.title, live.game, live.started_at),
            )
        await db.commit()
        return await self.get_link(guild.id, user_id)

    async def _drop_streams(self, link_id: int) -> None:
        await self.bot.db.db.execute("DELETE FROM twitch_streams WHERE link_id = ?", (link_id,))

    async def remove_link(self, guild_id: int, user_id: int) -> bool:
        link = await self.get_link(guild_id, user_id)
        if link is None:
            return False
        await self._drop_streams(int(link["id"]))
        await self.bot.db.db.execute("DELETE FROM twitch_links WHERE id = ?", (link["id"],))
        await self.bot.db.db.commit()
        return True

    async def set_end_update(self, guild_id: int, user_id: int, on: bool) -> Any:
        """A member's own 'stream ended' update switch."""
        link = await self.get_link(guild_id, user_id)
        if link is None:
            raise CreatorError("Link your Twitch channel first.")
        await self.bot.db.db.execute("UPDATE twitch_links SET end_update = ? WHERE id = ?", (1 if on else 0, link["id"]))
        await self.bot.db.db.commit()
        return await self.get_link(guild_id, user_id)

    async def live_logins(self, guild_id: int) -> set[str]:
        cur = await self.bot.db.db.execute(
            """SELECT l.login FROM twitch_links l JOIN twitch_streams s ON s.link_id = l.id
               WHERE l.guild_id = ? AND s.ended = 0""", (guild_id,)
        )
        return {r[0] for r in await cur.fetchall()}

    # -- posting
    def render_message(self, settings: dict, *, name: str, title: str, game: str, login: str, ping_type: str | None = None, role_id: int | None = None) -> str:
        return format_message(
            settings.get("message"), name=name, title=title, game=game, url=twitch_url(login),
            ping_type=settings["ping_type"] if ping_type is None else ping_type,
            role_id=settings.get("ping_role_id") if ping_type is None else role_id,
        )

    async def post_live(self, guild: Any, settings: dict, link: Any, stream: Stream) -> discord.Message:
        channel = self.resolve_channel(guild, settings)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise CreatorError("There's no channel to post Twitch alerts in.")
        name = link["display_name"] or stream.name
        content = self.render_message(settings, name=name, title=stream.title, game=stream.game, login=link["login"])
        emb = live_embed(
            name=name, login=link["login"], title=stream.title, game=stream.game, viewers=stream.viewers,
            thumbnail=thumbnail_url(stream.thumbnail, bust=int(time.time() // 60)),
        )
        try:
            return await channel.send(
                content=content, embed=emb, allowed_mentions=allowed_mentions_for(settings["ping_type"], settings.get("ping_role_id"))
            )
        except discord.Forbidden as err:
            raise CreatorError(f"I'm not allowed to send messages in #{channel.name}.") from err
        except discord.HTTPException as err:
            raise CreatorError("Discord rejected the alert.") from err

    async def send_test(self, guild: Any, settings: dict, channel: Any | None = None, who: str = "an admin") -> Any:
        """One clearly-marked test alert. Mentions are shown as text but never ping."""
        channel = channel or self.resolve_channel(guild, settings)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise CreatorError("There's no channel to post Twitch alerts in.")
        content = "**[TEST ALERT: nobody was pinged]** " + self.render_message(
            settings, name="ExampleStreamer", title="Example stream title", game="Just Chatting", login="examplestreamer"
        )
        emb = live_embed(
            name="ExampleStreamer", login="examplestreamer", title="Example stream title", game="Just Chatting",
            viewers=123, thumbnail="", test=True,
        )
        emb.set_footer(text=f"Test run by {who}. Real alerts look like this and use the mention above.")
        try:
            return await channel.send(content=content[:2000], embed=emb, allowed_mentions=discord.AllowedMentions.none())
        except discord.Forbidden as err:
            raise CreatorError(f"I'm not allowed to send messages in #{channel.name}.") from err
        except discord.HTTPException as err:
            raise CreatorError("Discord rejected the test alert.") from err

    async def _finalize(self, link: Any, rec: Any) -> None:
        """Mark a stream ended; edit its alert unless the member turned the update off."""
        await self.bot.db.db.execute(
            "UPDATE twitch_streams SET ended = 1 WHERE link_id = ? AND stream_id = ?", (rec["link_id"], rec["stream_id"])
        )
        await self.bot.db.db.commit()
        if not link["end_update"] or not rec["message_id"] or not rec["channel_id"]:
            return
        guild = self.bot.get_guild(int(link["guild_id"]))
        channel = guild.get_channel(int(rec["channel_id"])) if guild else None
        if channel is None:
            return
        try:
            msg = await channel.fetch_message(int(rec["message_id"]))
            name = link["display_name"] or link["login"]
            emb = ended_embed(
                name=name, login=link["login"], title=rec["title"], game=rec["game"],
                started_at=rec["started_at"], ended_at=time.time(),
            )
            await msg.edit(content=f"**{name}** was live on Twitch.", embed=emb, allowed_mentions=discord.AllowedMentions.none())
        except (discord.NotFound, discord.Forbidden):
            pass
        except discord.HTTPException:
            log.info("Twitch alerts: could not edit the ended alert for link %s", link["id"])

    # -- polling
    @tasks.loop(seconds=POLL_SECONDS)
    async def poll(self) -> None:
        try:
            await self.poll_once()
        except CreatorError as err:
            log.info("Twitch alerts: poll skipped (%s)", err)
        except Exception:
            log.exception("Twitch alerts: poll failed")

    @poll.before_loop
    async def _before_poll(self) -> None:
        await self.bot.wait_until_ready()

    async def poll_once(self) -> None:
        assert self.api is not None
        cur = await self.bot.db.db.execute("SELECT * FROM twitch_links")
        links = await cur.fetchall()
        if not links:
            return
        live = await self.api.get_streams(sorted({l["login"] for l in links}))  # raises on API error: nothing is ended by a failed poll
        settings_cache: dict[int, dict] = {}
        for link in links:
            try:
                gid = int(link["guild_id"])
                if gid not in settings_cache:
                    settings_cache[gid] = await self.get_settings(gid)
                await self.process_link(link, settings_cache[gid], live.get(link["login"]))
            except Exception:
                log.exception("Twitch alerts: link %s failed", link["id"])

    async def process_link(self, link: Any, settings: dict, stream: Stream | None) -> None:
        db = self.bot.db.db
        cur = await db.execute("SELECT * FROM twitch_streams WHERE link_id = ? AND ended = 0", (link["id"],))
        open_rows = await cur.fetchall()
        for rec in open_rows:
            if stream is not None and rec["stream_id"] == stream.stream_id:
                await db.execute(
                    "UPDATE twitch_streams SET missed = 0, title = ?, game = ? WHERE link_id = ? AND stream_id = ?",
                    (stream.title, stream.game, rec["link_id"], rec["stream_id"]),
                )
                await db.commit()
            else:
                missed = int(rec["missed"]) + 1
                if stream is not None or missed >= MISSES_BEFORE_END:
                    await self._finalize(link, rec)
                else:
                    await db.execute("UPDATE twitch_streams SET missed = ? WHERE link_id = ? AND stream_id = ?", (missed, rec["link_id"], rec["stream_id"]))
                    await db.commit()
        if stream is None or not settings.get("enabled", 1):
            return
        cur = await db.execute("SELECT 1 FROM twitch_streams WHERE link_id = ? AND stream_id = ?", (link["id"], stream.stream_id))
        if await cur.fetchone():
            return  # this stream was already announced (or was live when linked)
        # Record first so a crash or retry can never post the same stream twice.
        await db.execute(
            "INSERT INTO twitch_streams (link_id, stream_id, title, game, started_at, ended) VALUES (?, ?, ?, ?, ?, 0)",
            (link["id"], stream.stream_id, stream.title, stream.game, stream.started_at),
        )
        await db.commit()
        guild = self.bot.get_guild(int(link["guild_id"]))
        if guild is None or guild.get_member(int(link["user_id"])) is None:
            return
        try:
            msg = await self.post_live(guild, settings, link, stream)
        except CreatorError as err:
            log.info("Twitch alerts: could not post for link %s: %s", link["id"], err)
            return
        await db.execute(
            "UPDATE twitch_streams SET channel_id = ?, message_id = ? WHERE link_id = ? AND stream_id = ?",
            (msg.channel.id, msg.id, link["id"], stream.stream_id),
        )
        await db.commit()

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self.remove_link(member.guild.id, member.id)

    # -- commands
    def _describe_settings(self, guild: Any, s: dict) -> str:
        channel = self.resolve_channel(guild, s)
        where = channel.mention if channel else "*(none found)*"
        if s["ping_type"] == "role":
            role = guild.get_role(int(s["ping_role_id"] or 0))
            ping = f"@{role.name}" if role else "a deleted role"
        else:
            ping = {"none": "no mention", "everyone": "@everyone", "here": "@here"}[s["ping_type"]]
        return f"Alerts go to {where} · {ping} · {'on' if s['enabled'] else '**off**'}"

    async def _fail(self, ctx: commands.Context, err: CreatorError) -> None:
        await ctx.send(view=make_embed("Twitch alerts", str(err), color=DANGER).to_layout(), ephemeral=True)

    @staticmethod
    def _parse_ping(guild: Any, raw: str | None) -> tuple[str, int | None]:
        from cogs.creator_alerts import CreatorAlerts

        return CreatorAlerts._parse_ping(guild, raw)

    @commands.hybrid_group(name="twitch", description="Twitch live alerts for this server.", invoke_without_command=True)
    @commands.guild_only()
    async def twitch(self, ctx: commands.Context) -> None:
        await ctx.send(view=make_embed(
            "Twitch alerts",
            "**Members**\n"
            "• `.twitch link <username or twitch.tv link>`: get live alerts for your own channel\n"
            "• `.twitch unlink` / `.twitch me`\n"
            "• `.twitch ended on|off`: update your alert when your stream ends (default on)\n\n"
            "**Admins** (Manage Server)\n"
            "• `.twitch setup [#channel] [everyone|here|@role|none]`: where alerts go and who they mention\n"
            "• `.twitch list` / `.twitch remove <@member or username>`\n"
            "• `.twitch message <text>`: placeholders " + PLACEHOLDERS + "\n"
            "• `.twitch test`: posts one marked test alert, nobody is pinged\n\n"
            "Members can also manage their link on the dashboard under **Twitch**.",
        ).to_layout(), ephemeral=True)

    @twitch.command(name="link", description="Link your own Twitch channel (username or link) for live alerts.")
    @commands.guild_only()
    @app_commands.describe(channel="Your Twitch username or twitch.tv link")
    async def twitch_link(self, ctx: commands.Context, channel: str) -> None:
        assert ctx.guild
        async with ctx.typing():
            try:
                link = await self.link_channel(ctx.guild, ctx.author.id, channel)
            except CreatorError as err:
                await self._fail(ctx, err)
                return
        text = f"Linked **{link['display_name']}** ({twitch_url(link['login'])}). I'll post when you go live."
        if not self.configured:
            text += "\n\n⚠️ Twitch isn't connected on this bot yet, so alerts start once the owner adds Twitch credentials."
        await ctx.send(view=make_embed("Twitch linked", text, color=SUCCESS).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @twitch.command(name="unlink", description="Remove your Twitch link.")
    @commands.guild_only()
    async def twitch_unlink(self, ctx: commands.Context) -> None:
        assert ctx.guild
        done = await self.remove_link(ctx.guild.id, ctx.author.id)
        text = "Your Twitch link was removed." if done else "You haven't linked a Twitch channel here."
        await ctx.send(view=make_embed("Twitch alerts", text, color=SUCCESS if done else WARNING).to_layout(), ephemeral=True)

    @twitch.command(name="me", description="Show your Twitch link.")
    @commands.guild_only()
    async def twitch_me(self, ctx: commands.Context) -> None:
        assert ctx.guild
        link = await self.get_link(ctx.guild.id, ctx.author.id)
        if link is None:
            text = "You haven't linked a Twitch channel. Use `.twitch link <username or link>`."
        else:
            text = f"**{link['display_name']}** ({twitch_url(link['login'])})\nStream-ended update: **{'on' if link['end_update'] else 'off'}**"
        await ctx.send(view=make_embed("Your Twitch link", text, color=COLOR).to_layout(), ephemeral=True)

    @twitch.command(name="ended", description="Turn the 'stream ended' update on your alert on or off.")
    @commands.guild_only()
    @app_commands.describe(state="on or off")
    async def twitch_ended(self, ctx: commands.Context, state: str) -> None:
        assert ctx.guild
        if state.lower() not in {"on", "off"}:
            await self._fail(ctx, CreatorError("Say `on` or `off`."))
            return
        try:
            await self.set_end_update(ctx.guild.id, ctx.author.id, state.lower() == "on")
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await ctx.send(view=make_embed("Twitch alerts", f"Stream-ended update turned **{state.lower()}**.", color=SUCCESS).to_layout(), ephemeral=True)

    @twitch.command(name="setup", description="Admins: set the alert channel and mention.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(channel="Where to post (default: the creator integration channel)", mention="none, everyone, here or a role")
    async def twitch_setup(self, ctx: commands.Context, channel: discord.TextChannel | None = None, mention: str = "none") -> None:
        assert ctx.guild
        try:
            ping_type, role_id = self._parse_ping(ctx.guild, mention)
            s = await self.save_settings(ctx.guild, channel_id=channel.id if channel else None, ping_type=ping_type, ping_role_id=role_id)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        warns = self.warnings_for(ctx.guild, s)
        text = self._describe_settings(ctx.guild, s)
        if warns:
            text += "\n\n⚠️ " + "\n⚠️ ".join(warns)
        await ctx.send(view=make_embed("Twitch alerts saved", text, color=WARNING if warns else SUCCESS).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @twitch.command(name="message", description="Admins: set the alert text. Use {name} {title} {game} {url} {ping}.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(text="Message, or 'default'")
    async def twitch_message(self, ctx: commands.Context, *, text: str) -> None:
        assert ctx.guild
        try:
            await self.save_settings(ctx.guild, message="" if text.strip().lower() == "default" else text)
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await ctx.send(view=make_embed("Twitch alerts", "Alert message saved.", color=SUCCESS).to_layout(), ephemeral=True)

    @twitch.command(name="list", description="Admins: show everyone's Twitch links.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def twitch_list(self, ctx: commands.Context) -> None:
        assert ctx.guild
        s = await self.get_settings(ctx.guild.id)
        lines = [self._describe_settings(ctx.guild, s), ""]
        rows = await self.list_links(ctx.guild.id)
        live = await self.live_logins(ctx.guild.id)
        for r in rows:
            lines.append(f"<@{r['user_id']}> → [{r['display_name']}]({twitch_url(r['login'])})" + (" 🔴" if r["login"] in live else ""))
        if not rows:
            lines.append("Nobody has linked a Twitch channel yet.")
        await ctx.send(view=make_embed("Twitch alerts", "\n".join(lines)[:4000], color=COLOR).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @twitch.command(name="remove", description="Admins: remove a member's Twitch link.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(target="A member, or their Twitch username or link")
    async def twitch_remove(self, ctx: commands.Context, target: str) -> None:
        assert ctx.guild
        m = re.fullmatch(r"<@!?(\d{15,20})>|(\d{15,20})", target.strip())
        user_id: int | None = int(m.group(1) or m.group(2)) if m else None
        if user_id is None:
            login = parse_twitch_input(target)
            row = next((r for r in await self.list_links(ctx.guild.id) if r["login"] == login), None)
            user_id = int(row["user_id"]) if row else None
        if user_id is None or not await self.remove_link(ctx.guild.id, user_id):
            await self._fail(ctx, CreatorError("I couldn't find a Twitch link for that."))
            return
        await ctx.send(view=make_embed("Twitch alerts", "Link removed.", color=SUCCESS).to_layout(), allowed_mentions=discord.AllowedMentions.none())

    @twitch.command(name="test", description="Admins: post one marked test alert (nobody is pinged).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def twitch_test(self, ctx: commands.Context) -> None:
        assert ctx.guild
        s = await self.get_settings(ctx.guild.id)
        try:
            msg = await self.send_test(ctx.guild, s, who=str(ctx.author))
        except CreatorError as err:
            await self._fail(ctx, err)
            return
        await ctx.send(view=make_embed("Test sent", f"Posted a test alert in {msg.channel.mention}. Nobody was pinged.", color=SUCCESS).to_layout(), ephemeral=True)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(TwitchAlerts(bot))
