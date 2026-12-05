"""Multi-platform Creator Integration fetchers (no logins required unless noted).

YouTube stays in cogs/creator_alerts.py (public RSS). This module adds
Twitch, TikTok, Dailymotion, Spotify and Google (News RSS) with the same
shape: parse input -> canonical key -> fetch latest items -> Feed-like object.
Every fetcher raises PlatformError with a user-safe message on failure.
"""
from __future__ import annotations
import base64, json, logging, os, re, time, urllib.parse, xml.etree.ElementTree as ET

import aiohttp

log = logging.getLogger("socialize.creator")

_MAX_BODY = 1_000_000


def _host_matches(host: str | None, domain: str) -> bool:
    """Exact host or a real subdomain of ``domain``.

    A plain substring check (``domain in host``) accepts attacker hosts
    such as ``twitch.tv.evil.com`` or ``eviltwitch.tv``; this does not.
    """
    h = (host or "").lower()
    return h == domain or h.endswith("." + domain)
from dataclasses import dataclass

PLATFORMS = ("youtube", "twitch", "tiktok", "dailymotion", "spotify", "google")
PLATFORM_LABELS = {
    "youtube": "YouTube", "twitch": "Twitch", "tiktok": "TikTok",
    "dailymotion": "Dailymotion", "spotify": "Spotify", "google": "Google News",
}
_ALIASES = {"yt": "youtube", "tt": "tiktok", "dm": "dailymotion", "dailymotion": "dailymotion",
            "tw": "twitch", "sp": "spotify", "goog": "google", "news": "google", "google news": "google", "google-news": "google", "gnews": "google", "you tube": "youtube"}

def normalize_platform(raw) -> str | None:
    if not raw: return None
    return _ALIASES.get(str(raw).strip().lower().lstrip("#"), str(raw).strip().lower() if isinstance(raw, str) else None) if str(raw).strip().lower() in _ALIASES else (str(raw).strip().lower() if str(raw).strip().lower() in PLATFORMS else None)

def platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get((platform or "").lower(), (platform or "Creator").title())

class PlatformError(Exception):
    pass

@dataclass
class Item:
    item_id: str
    title: str
    url: str
    published: str = ""

@dataclass
class PlatformFeed:
    channel_name: str
    items: list[Item]

# ---------- pure parsing ----------
_TWITCH_RE = re.compile(r"^[a-z0-9_]{4,25}$")
_HANDLE_RE = re.compile(r"^[A-Za-z0-9._-]{2,30}$")
_DM_RE = re.compile(r"^[A-Za-z0-9_.-]{2,50}$")
_SPOTIFY_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")

def parse_creator_input(platform: str, text: str) -> tuple[str | None, str | None]:
    """Return (key, error). Key is what is stored in creator_alerts.yt_channel_id."""
    plat = normalize_platform(platform)
    raw = (text or "").strip().strip("<>").strip()
    if not plat: return None, "Unknown platform. Use youtube, twitch, tiktok, dailymotion, spotify or google."
    if not raw: return None, "Paste a link, handle or search query."
    if plat == "google":
        raw = " ".join(raw.split())
        if len(raw) > 200: return None, "That Google query is too long (max 200 characters)."
        return raw, None
    if plat == "twitch":
        cand = raw
        try:
            if "://" in cand:
                p = urllib.parse.urlparse(cand if cand.startswith("http") else "https://" + cand)
                if not _host_matches(p.hostname, "twitch.tv"): return None, "That is not a Twitch link."
                parts = [x for x in p.path.split("/") if x]
                if not parts: return None, "Paste a Twitch channel link like twitch.tv/shroud."
                cand = parts[0]
        except ValueError:
            return None, "I could not read that Twitch link."
        cand = cand.lstrip("@").lower()
        if not _TWITCH_RE.fullmatch(cand): return None, "Twitch names are 4-25 letters, numbers or underscores."
        return cand, None
    if plat == "tiktok":
        cand = raw
        if "://" in cand:
            try:
                p = urllib.parse.urlparse(cand if cand.startswith("http") else "https://" + cand)
                if not _host_matches(p.hostname, "tiktok.com"): return None, "That is not a TikTok link."
                parts = [x for x in p.path.split("/") if x]
                if not parts or not parts[0].startswith("@"): return None, "Paste a TikTok link like tiktok.com/@handle."
                cand = parts[0]
            except ValueError:
                return None, "I could not read that TikTok link."
        cand = cand.lstrip("@")
        if not _HANDLE_RE.fullmatch(cand): return None, "TikTok handles are 2-30 letters, numbers, dots or underscores."
        return cand, None
    if plat == "dailymotion":
        cand = raw
        if "://" in cand:
            try:
                p = urllib.parse.urlparse(cand if cand.startswith("http") else "https://" + cand)
                if not _host_matches(p.hostname, "dailymotion.com"): return None, "That is not a Dailymotion link."
                parts = [x for x in p.path.split("/") if x]
                if not parts: return None, "Paste a Dailymotion link like dailymotion.com/username."
                cand = parts[-1] if parts[0] in ("user", "video") else parts[0]
            except ValueError:
                return None, "I could not read that Dailymotion link."
        cand = cand.lstrip("@")
        if not _DM_RE.fullmatch(cand): return None, "That Dailymotion username looks invalid."
        return cand, None
    if plat == "youtube":
        m = re.search(r"UC[0-9A-Za-z_-]{22}", raw)
        if m: return m.group(0), None
        if "youtube.com" in raw or "youtu.be" in raw:
            m = re.search(r"@([A-Za-z0-9._-]{3,30})", raw)
            if m: return m.group(1), None
            m = re.search(r"/(?:c|user|channel)/([A-Za-z0-9._-]+)", raw)
            if m: return m.group(1), None
            return None, "Paste a YouTube channel link, @handle or channel ID."
        cand = raw.lstrip("@")
        if _HANDLE_RE.fullmatch(cand): return cand, None
        return None, "Paste a YouTube channel link, @handle or channel ID."
    if plat == "spotify":
        # forms: open.spotify.com/<kind>/<id>, spotify:<kind>:<id>, <kind>:<id>, bare 22-char id (artist)
        m = re.search(r"open\.spotify\.com/(artist|show|playlist|album|track)/([A-Za-z0-9]{22})", raw)
        if m: return f"{m.group(1)}:{m.group(2)}", None
        m = re.fullmatch(r"spotify:(artist|show|playlist|album):([A-Za-z0-9]{22})", raw)
        if m: return f"{m.group(1)}:{m.group(2)}", None
        m = re.fullmatch(r"(artist|show|playlist|album):([A-Za-z0-9]{22})", raw)
        if m: return f"{m.group(1)}:{m.group(2)}", None
        if _SPOTIFY_ID_RE.fullmatch(raw): return f"artist:{raw}", None
        return None, "Paste a Spotify artist, show, playlist or album link."
    return None, "Unknown platform."

def source_url(platform: str, key: str) -> str:
    plat = normalize_platform(platform) or "youtube"
    k = (key or "")
    if plat == "twitch": return f"https://www.twitch.tv/{k}"
    if plat == "tiktok": return f"https://www.tiktok.com/@{k.lstrip('@')}"
    if plat == "dailymotion": return f"https://www.dailymotion.com/{k}"
    if plat == "spotify":
        kind, _, sid = k.partition(":")
        return f"https://open.spotify.com/{kind or 'artist'}/{sid}"
    if plat == "google": return f"https://news.google.com/search?q={urllib.parse.quote(k)}&hl=en-US&gl=US&ceid=US:en"
    if k.startswith("UC"): return f"https://www.youtube.com/channel/{k}"
    return f"https://www.youtube.com/@{k.lstrip('@')}"

def display_name(platform: str, key: str, fetched_name: str = "") -> str:
    if fetched_name: return fetched_name
    if normalize_platform(platform) == "google": return f"Google: {key}"
    if normalize_platform(platform) == "spotify": return key
    return key

# ---------- token helpers (cached, env credentials) ----------
_cache: dict[str, tuple[str, float]] = {}
async def _twitch_token(session) -> str | None:
    cid, sec = os.getenv("TWITCH_CLIENT_ID", "").strip(), os.getenv("TWITCH_CLIENT_SECRET", "").strip()
    if not cid or not sec: return None
    tok, exp = _cache.get("twitch", ("", 0))
    if tok and exp > time.time() + 60: return tok
    try:
        async with session.post("https://id.twitch.tv/oauth2/token", params={"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"}) as r:
            if r.status != 200: return None
            data = await r.json()
        tok = data.get("access_token", "")
        _cache["twitch"] = (tok, time.time() + int(data.get("expires_in", 3600)) - 60)
        return tok or None
    except Exception:
        log.warning("Creator alerts: Twitch token fetch failed", exc_info=True)
        return None
async def _spotify_token(session) -> str | None:
    cid, sec = os.getenv("SPOTIFY_CLIENT_ID", "").strip(), os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()
    if not cid or not sec: return None
    tok, exp = _cache.get("spotify", ("", 0))
    if tok and exp > time.time() + 60: return tok
    try:
        cred = base64.b64encode(f"{cid}:{sec}".encode()).decode()
        async with session.post("https://accounts.spotify.com/api/token", data={"grant_type": "client_credentials"}, headers={"Authorization": f"Basic {cred}", "Content-Type": "application/x-www-form-urlencoded"}) as r:
            if r.status != 200: return None
            data = await r.json()
        tok = data.get("access_token", "")
        _cache["spotify"] = (tok, time.time() + int(data.get("expires_in", 3600)) - 60)
        return tok or None
    except Exception:
        log.warning("Creator alerts: Spotify token fetch failed", exc_info=True)
        return None

async def _get_json(session, url, *, headers=None):
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 404: raise PlatformError("I could not find that creator.")
            if r.status != 200: raise PlatformError(f"That platform answered with an error ({r.status}). Try again in a moment.")
            # Bounded read: never let a runaway platform response fill memory.
            return json.loads((await r.content.read(_MAX_BODY)).decode("utf-8", errors="replace"))
    except PlatformError: raise
    except Exception as e: raise PlatformError("I could not reach that platform right now. Try again in a moment.") from e
async def _get_text(session, url, *, headers=None):
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 404: raise PlatformError("I could not find that creator.")
            if r.status != 200: raise PlatformError(f"That platform answered with an error ({r.status}). Try again in a moment.")
            # Bounded read: never let a runaway platform response fill memory.
            return (await r.content.read(_MAX_BODY)).decode("utf-8", errors="replace")
    except PlatformError: raise
    except Exception as e: raise PlatformError("I could not reach that platform right now. Try again in a moment.") from e

# ---------- fetchers ----------
async def fetch_twitch(session, login: str) -> PlatformFeed:
    tok = await _twitch_token(session)
    cid = os.getenv("TWITCH_CLIENT_ID", "").strip()
    if tok and cid:
        data = await _get_json(session, f"https://api.twitch.tv/helix/users?login={urllib.parse.quote(login)}", headers={"Client-ID": cid, "Authorization": f"Bearer {tok}"})
        users = data.get("data") or []
        if not users: raise PlatformError("I could not find that Twitch channel.")
        uid, name = users[0].get("id"), users[0].get("display_name") or login
        streams = await _get_json(session, f"https://api.twitch.tv/helix/streams?user_id={uid}", headers={"Client-ID": cid, "Authorization": f"Bearer {tok}"})
        items = []
        for s in (streams.get("data") or [])[:3]:
            items.append(Item(item_id=f"live:{s.get('id')}", title=s.get("title") or "Live on Twitch", url=f"https://www.twitch.tv/{login}", published=s.get("started_at") or ""))
        if items: return PlatformFeed(channel_name=name, items=items)
        vods = await _get_json(session, f"https://api.twitch.tv/helix/videos?user_id={uid}&type=archive&first=5", headers={"Client-ID": cid, "Authorization": f"Bearer {tok}"})
        for v in (vods.get("data") or [])[:5]:
            items.append(Item(item_id=v.get("id") or "", title=v.get("title") or "New VOD", url=v.get("url") or f"https://www.twitch.tv/{login}", published=v.get("created_at") or ""))
        return PlatformFeed(channel_name=name, items=items)
    # Fallback without credentials: public channel page, best-effort live check.
    html = await _get_text(session, f"https://www.twitch.tv/{login}", headers={"User-Agent": "Mozilla/5.0"})
    m = re.search(r'"isLiveBroadcast"\s*:\s*(true|false)', html)
    title_m = re.search(r'"description"\s*:\s*"([^"]{1,200})"', html)
    if m and m.group(1) == "true":
        return PlatformFeed(channel_name=login, items=[Item(item_id=f"live:{login}", title=(title_m.group(1) if title_m else "Live on Twitch"), url=f"https://www.twitch.tv/{login}")])
    return PlatformFeed(channel_name=login, items=[])

async def fetch_tiktok(session, handle: str) -> PlatformFeed:
    try:
        data = await _get_json(session, f"https://www.tikwm.com/api/user/posts?unique_id=%40{urllib.parse.quote(handle)}&count=5")
        d = (data or {}).get("data") or {}
        videos = d.get("videos") or []
        items = []
        for v in videos[:5]:
            vid = str(v.get("aweme_id") or v.get("id") or "")
            if not vid: continue
            items.append(Item(item_id=vid, title=(v.get("title") or v.get("desc") or "New TikTok")[:200], url=f"https://www.tiktok.com/@{handle}/video/{vid}", published=str(v.get("create_time") or "")))
        return PlatformFeed(channel_name=(d.get("user") or {}).get("nickname") or handle, items=items)
    except PlatformError:
        raise
    except Exception as e:
        raise PlatformError("TikTok did not answer. Try again in a moment.") from e

async def fetch_dailymotion(session, user: str) -> PlatformFeed:
    data = await _get_json(session, f"https://api.dailymotion.com/user/{urllib.parse.quote(user)}/videos?fields=id,title,url,created_time&limit=5")
    items = []
    for v in (data.get("list") or [])[:5]:
        items.append(Item(item_id=str(v.get("id") or ""), title=v.get("title") or "New video", url=v.get("url") or f"https://www.dailymotion.com/{user}", published=str(v.get("created_time") or "")))
    return PlatformFeed(channel_name=user, items=items)

async def fetch_spotify(session, key: str) -> PlatformFeed:
    tok = await _spotify_token(session)
    if not tok:
        # Fallback: public page scrape, best-effort (dashboard shows a warning when no credentials are set).
        html = await _get_text(session, source_url("spotify", key), headers={"User-Agent": "Mozilla/5.0"})
        title_m = re.search(r'<title>([^<]{1,200})</title>', html)
        name = (title_m.group(1).replace(" | Spotify", "").strip() if title_m else key)
        return PlatformFeed(channel_name=name, items=[])
    kind, _, sid = key.partition(":")
    kind = kind or "artist"
    h = {"Authorization": f"Bearer {tok}"}
    if kind == "artist":
        a = await _get_json(session, f"https://api.spotify.com/v1/artists/{sid}", headers=h)
        al = await _get_json(session, f"https://api.spotify.com/v1/artists/{sid}/albums?include_groups=album,single&limit=5", headers=h)
        return PlatformFeed(channel_name=a.get("name") or key, items=[Item(item_id=x.get("id") or "", title=x.get("name") or "New release", url=(x.get("external_urls") or {}).get("spotify") or source_url("spotify", key), published=str(x.get("release_date") or "")) for x in (al.get("items") or [])[:5]])
    if kind == "show":
        s = await _get_json(session, f"https://api.spotify.com/v1/shows/{sid}", headers=h)
        ep = await _get_json(session, f"https://api.spotify.com/v1/shows/{sid}/episodes?limit=5", headers=h)
        return PlatformFeed(channel_name=s.get("name") or key, items=[Item(item_id=x.get("id") or "", title=x.get("name") or "New episode", url=(x.get("external_urls") or {}).get("spotify") or source_url("spotify", key), published=str(x.get("release_date") or "")) for x in (ep.get("items") or [])[:5]])
    if kind == "playlist":
        p = await _get_json(session, f"https://api.spotify.com/v1/playlists/{sid}?fields=name", headers=h)
        tr = await _get_json(session, f"https://api.spotify.com/v1/playlists/{sid}/tracks?limit=5", headers=h)
        items = []
        for it in (tr.get("items") or [])[:5]:
            t = (it or {}).get("track") or {}
            items.append(Item(item_id=t.get("id") or "", title=t.get("name") or "New track", url=(t.get("external_urls") or {}).get("spotify") or source_url("spotify", key), published=""))
        return PlatformFeed(channel_name=p.get("name") or key, items=items)
    # album
    a = await _get_json(session, f"https://api.spotify.com/v1/albums/{sid}", headers=h)
    items = [Item(item_id=t.get("id") or "", title=t.get("name") or "New track", url=(t.get("external_urls") or {}).get("spotify") or source_url("spotify", key)) for t in (a.get("tracks") or {}).get("items") or []][:5]
    return PlatformFeed(channel_name=a.get("name") or key, items=items)

async def fetch_google(session, query: str) -> PlatformFeed:
    q = urllib.parse.quote(query)
    xml = await _get_text(session, f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en", headers={"User-Agent": "Mozilla/5.0"})
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise PlatformError("Google News sent back a feed I could not read.") from e
    items = []
    for it in root.findall(".//item")[:5]:
        t = it.findtext("title") or "New article"
        link = it.findtext("link") or ""
        guid = it.findtext("guid") or link
        pub = it.findtext("pubDate") or ""
        if not guid: continue
        items.append(Item(item_id=guid, title=t.strip(), url=link.strip() or source_url("google", query), published=pub.strip()))
    return PlatformFeed(channel_name=f"Google: {query}", items=items)

async def fetch_platform(session, platform: str, key: str) -> PlatformFeed:
    plat = normalize_platform(platform) or "youtube"
    if plat == "twitch": return await fetch_twitch(session, key)
    if plat == "tiktok": return await fetch_tiktok(session, key)
    if plat == "dailymotion": return await fetch_dailymotion(session, key)
    if plat == "spotify": return await fetch_spotify(session, key)
    if plat == "google": return await fetch_google(session, key)
    raise PlatformError("YouTube is handled by the YouTube feed, not this module.")
