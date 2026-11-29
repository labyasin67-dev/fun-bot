"""Packages — owner-granted server packages with time-left status (cross-platform).

Base idea from the owner: bot owner can add these packages to a server:
  7 Day Trial, 14 Day Trial, 1 Month, 1 Year, Lifetime Access
with a status showing how long is left. Cross-platform = the same status
is visible in Discord (.package) AND on the Website Panel
(/servers/{id}/packages), because both read the same DB tables.

Improvements over the base idea:
* Trials are one-per-guild (and one trial ever per guild — you can't chain
  7-day trials forever). The bot enforces it in DB, not just in UI.
* Upgrades replace the old package (old one is kept in history as 'replaced').
* Grace + expiry: when a package expires, the server falls back to Free.
  The status shows "Expired 3d ago" instead of vanishing, and the owner can
  re-grant from either surface.
* Progress bar + human time-left ("6d 4h left", "Lifetime — never expires")
  shared by Discord + Dashboard via format_time_left() / package_status().
* Trial claim: a server admin can claim their one trial themselves with
  `.package trial 7` / `.package trial 14` if the owner hasn't granted one.
* Owner-only grant/revoke, plus a full history log (who granted what, when,
  via Discord or Dashboard) for audit.
* Premium check (premium.guild_access) now also honours active packages,
  so a packaged server gets premium features everywhere, not just on one surface.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import discord
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed

# --- package catalogue -------------------------------------------------------

@dataclass(frozen=True)
class PackageDef:
    key: str
    name: str
    days: int | None  # None = lifetime
    is_trial: bool
    tagline: str
    emoji: str
    price_hint: str = ""

PACKAGE_DEFS: dict[str, PackageDef] = {
    "trial_7": PackageDef("trial_7", "7 Day Trial", 7, True, "Try every premium feature for a week.", "🧪", "Free"),
    "trial_14": PackageDef("trial_14", "14 Day Trial", 14, True, "Two weeks of full premium.", "🧪", "Free"),
    "month_1": PackageDef("month_1", "1 Month", 30, False, "One month of premium.", "📅", "1 month"),
    "year_1": PackageDef("year_1", "1 Year", 365, False, "A full year of premium — best value.", "📆", "1 year"),
    "lifetime": PackageDef("lifetime", "Lifetime Access", None, False, "Premium forever. Never expires.", "♾️", "One-time"),
}

# Aliases the owner / admins might type.
PACKAGE_ALIASES = {
    "7": "trial_7", "7d": "trial_7", "7day": "trial_7", "7-day": "trial_7", "trial7": "trial_7",
    "14": "trial_14", "14d": "trial_14", "14day": "trial_14", "14-day": "trial_14", "trial14": "trial_14",
    "1m": "month_1", "month": "month_1", "1month": "month_1", "1-month": "month_1",
    "1y": "year_1", "year": "year_1", "1year": "year_1", "1-year": "year_1",
    "life": "lifetime", "lifetime": "lifetime", "forever": "lifetime",
}

def resolve_package_key(raw: str | None) -> str | None:
    if not raw:
        return None
    key = str(raw).strip().lower().replace(" ", "").replace("_", "")
    # direct key
    for k in PACKAGE_DEFS:
        if k.replace("_", "") == key:
            return k
    # alias
    if key in PACKAGE_ALIASES:
        return PACKAGE_ALIASES[key]
    # name match
    for k, d in PACKAGE_DEFS.items():
        if d.name.lower().replace(" ", "") == key:
            return k
    return None

def ends_at_for(package_key: str, starts_at: float | None = None) -> float | None:
    d = PACKAGE_DEFS.get(package_key)
    if d is None:
        return None
    if d.days is None:
        return None
    if starts_at is None:
        starts_at = time.time()
    return starts_at + d.days * 86400

def format_time_left(ends_at: float | None, *, now: float | None = None) -> str:
    """Human time-left: '6d 4h left', 'Expires in 2 days', 'Lifetime — never expires', 'Expired 3d ago'."""
    if ends_at is None:
        return "Lifetime — never expires"
    if now is None:
        now = time.time()
    delta = ends_at - now
    if delta <= 0:
        ago = -delta
        if ago < 3600:
            return f"Expired {int(ago // 60)}m ago"
        if ago < 86400:
            return f"Expired {int(ago // 3600)}h ago"
        return f"Expired {int(ago // 86400)}d ago"
    if delta < 3600:
        return f"{int(delta // 60)}m left"
    if delta < 86400:
        h = int(delta // 3600)
        m = int((delta % 3600) // 60)
        return f"{h}h {m}m left" if m else f"{h}h left"
    d = int(delta // 86400)
    h = int((delta % 86400) // 3600)
    if d >= 30:
        # for year packages, show months-ish
        return f"{d}d left ({d // 30}mo approx.)" if h == 0 else f"{d}d {h}h left"
    return f"{d}d {h}h left" if h else f"{d}d left"

def progress_pct(starts_at: float, ends_at: float | None, *, now: float | None = None) -> float | None:
    if ends_at is None:
        return None
    if now is None:
        now = time.time()
    total = max(1, ends_at - starts_at)
    used = max(0, min(total, now - starts_at))
    return used / total

def progress_bar(pct: float | None, width: int = 12) -> str:
    if pct is None:
        return "♾️ " + "━" * width
    filled = int(round(pct * width))
    return "█" * filled + "░" * (width - filled)

def package_status(guild_id: int, row, *, now: float | None = None) -> dict:
    """Shared status dict used by Discord + Dashboard — single source of truth."""
    if now is None:
        now = time.time()
    if row is None:
        return {"has_package": False, "key": None, "name": "Free", "emoji": "🆓", "is_trial": False, "is_lifetime": False, "time_left": "No package", "ends_at": None, "starts_at": None, "progress": None, "bar": progress_bar(None), "status": "free"}
    key = str(row["package_key"])
    d = PACKAGE_DEFS.get(key)
    ends_at = row["ends_at"]
    starts_at = row["starts_at"]
    return {
        "has_package": True,
        "key": key,
        "name": d.name if d else key,
        "emoji": d.emoji if d else "📦",
        "is_trial": bool(d.is_trial) if d else False,
        "is_lifetime": d.days is None if d else False,
        "time_left": format_time_left(ends_at, now=now),
        "ends_at": ends_at,
        "starts_at": starts_at,
        "progress": progress_pct(starts_at, ends_at, now=now) if ends_at else None,
        "bar": progress_bar(progress_pct(starts_at, ends_at, now=now) if ends_at else None),
        "status": str(row["status"]),
        "granted_by": row["granted_by"],
        "granted_via": row["granted_via"],
        "note": row["note"],
    }

def _is_owner(bot, user_id: int) -> bool:
    # Bot owner = application owner, or OWNER_IDS in main, or premium owner check.
    try:
        if getattr(bot, "owner_id", None) == user_id:
            return True
    except Exception:
        pass
    try:
        owner_ids = getattr(bot, "owner_ids", None) or set()
        if user_id in owner_ids:
            return True
    except Exception:
        pass
    # Fallback: premium module's owner helper if present
    try:
        from premium import is_bot_owner
        return bool(is_bot_owner(bot, user_id))
    except Exception:
        return False


class Packages(commands.Cog):
    """`.package` — view / grant / revoke server packages."""

    def __init__(self, bot) -> None:
        self.bot = bot

    # --- helpers ---

    async def _send_status(self, ctx, guild_id: int) -> None:
        row = await self.bot.db.get_active_package(guild_id)
        st = package_status(guild_id, row)
        if not st["has_package"]:
            e = make_embed(
                "📦 Package — Free",
                "This server has no package.\nAsk the bot owner for a trial, or claim your one trial with `.package trial 7`.",
                color=COLOR,
            )
            e.add_field(name="Available packages", value="🧪 7 Day Trial · 🧪 14 Day Trial\n📅 1 Month · 📆 1 Year · ♾️ Lifetime Access", inline=False)
            await ctx.send(embed=e.to_embed())
            return
        desc = f"{st['emoji']} **{st['name']}**\n{st['bar']} {st['time_left']}"
        if st["is_trial"]:
            desc += "\n🧪 Trial — one per server."
        if st["ends_at"]:
            desc += f"\nEnds <t:{int(st['ends_at'])}:R> · Started <t:{int(st['starts_at'])}:R>"
        else:
            desc += "\nNever expires."
        e = make_embed(f"📦 Package — {st['name']}", desc, color=SUCCESS if st["status"] == "active" else WARNING)
        if st.get("note"):
            e.add_field(name="Note", value=str(st["note"])[:200], inline=False)
        await ctx.send(embed=e.to_embed())

    # --- commands ---

    @commands.hybrid_group(name="package", description="View or manage this server's package.", invoke_without_command=True)
    @commands.guild_only()
    async def package(self, ctx: commands.Context) -> None:
        await self._send_status(ctx, ctx.guild.id)

    @package.command(name="status", description="Show this server's package and how long is left.")
    @commands.guild_only()
    async def package_status_cmd(self, ctx: commands.Context) -> None:
        await self._send_status(ctx, ctx.guild.id)

    @package.command(name="list", description="List all packages the owner can grant.")
    @commands.guild_only()
    async def package_list(self, ctx: commands.Context) -> None:
        lines = []
        for k, d in PACKAGE_DEFS.items():
            dur = "Lifetime" if d.days is None else f"{d.days} days"
            trial = " · 🧪 trial (one per server)" if d.is_trial else ""
            lines.append(f"{d.emoji} **{d.name}** — {dur}{trial}\n{d.tagline}")
        e = make_embed("📦 Packages", "\n".join(lines), color=COLOR)
        await ctx.send(embed=e.to_embed())

    @package.command(name="trial", description="Claim your server's one trial (7 or 14 days).")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def package_trial(self, ctx: commands.Context, days: str = "7") -> None:
        key = resolve_package_key(days if days in ("7", "14") else f"trial_{days}")
        if key not in ("trial_7", "trial_14"):
            await ctx.send(embed=make_embed("Invalid trial", "Use `.package trial 7` or `.package trial 14`.", color=DANGER).to_embed())
            return
        guild_id = ctx.guild.id
        # One trial ever per guild — enforce in DB.
        if await self.bot.db.has_used_any_trial(guild_id):
            await ctx.send(embed=make_embed("Trial already used", "This server has already used its one trial. Ask the bot owner for a package.", color=DANGER).to_embed())
            return
        active = await self.bot.db.get_active_package(guild_id)
        if active is not None:
            await ctx.send(embed=make_embed("Already has a package", "This server already has an active package. Trials can't stack on top of it.", color=DANGER).to_embed())
            return
        now = time.time()
        await self.bot.db.grant_package(guild_id=guild_id, package_key=key, granted_by=ctx.author.id, granted_via="discord-trial", note="Trial claimed by server admin", starts_at=now, ends_at=ends_at_for(key, now))
        await self._send_status(ctx, guild_id)

    @package.command(name="grant", description="[Bot owner] Grant a package to a server.")
    @commands.guild_only()
    async def package_grant(self, ctx: commands.Context, package: str, guild_id: str | None = None) -> None:
        if not _is_owner(self.bot, ctx.author.id):
            await ctx.send(embed=make_embed("Owner only", "Only the bot owner can grant packages.", color=DANGER).to_embed(), ephemeral=True)
            return
        key = resolve_package_key(package)
        if key is None:
            await ctx.send(embed=make_embed("Unknown package", f"Unknown package `{package}`. Use `.package list` to see them.", color=DANGER).to_embed(), ephemeral=True)
            return
        # guild_id defaults to this server; owner can pass another server's ID.
        try:
            target_gid = int(guild_id) if guild_id else ctx.guild.id
        except ValueError:
            await ctx.send(embed=make_embed("Invalid server", "Guild ID must be a number.", color=DANGER).to_embed(), ephemeral=True)
            return
        d = PACKAGE_DEFS[key]
        # Trial guard: owner can re-grant a trial only if the server never used one (unless they explicitly want to override — owner can, but we warn).
        if d.is_trial and await self.bot.db.has_used_any_trial(target_gid, key):
            await ctx.send(embed=make_embed("Trial already used", f"Server {target_gid} already used {d.name}. Grant a paid package instead, or revoke history via Dashboard.", color=DANGER).to_embed(), ephemeral=True)
            return
        now = time.time()
        await self.bot.db.grant_package(guild_id=target_gid, package_key=key, granted_by=ctx.author.id, granted_via="discord-owner", note=f"Granted by owner via Discord", starts_at=now, ends_at=ends_at_for(key, now))
        st = package_status(target_gid, await self.bot.db.get_active_package(target_gid))
        e = make_embed("📦 Package granted", f"{d.emoji} **{d.name}** granted to server `{target_gid}`.\n{st['bar']} {st['time_left']}", color=SUCCESS)
        await ctx.send(embed=e.to_embed())

    @package.command(name="revoke", description="[Bot owner] Revoke this server's package.")
    @commands.guild_only()
    async def package_revoke(self, ctx: commands.Context, guild_id: str | None = None) -> None:
        if not _is_owner(self.bot, ctx.author.id):
            await ctx.send(embed=make_embed("Owner only", "Only the bot owner can revoke packages.", color=DANGER).to_embed(), ephemeral=True)
            return
        try:
            target_gid = int(guild_id) if guild_id else ctx.guild.id
        except ValueError:
            await ctx.send(embed=make_embed("Invalid server", "Guild ID must be a number.", color=DANGER).to_embed(), ephemeral=True)
            return
        ok = await self.bot.db.revoke_package(target_gid, by_id=ctx.author.id, reason="Revoked by owner via Discord")
        if not ok:
            await ctx.send(embed=make_embed("No package", f"Server `{target_gid}` has no active package to revoke.", color=DANGER).to_embed(), ephemeral=True)
            return
        await ctx.send(embed=make_embed("📦 Package revoked", f"Package for server `{target_gid}` has been revoked. It now falls back to Free.", color=SUCCESS).to_embed())

    @package.command(name="history", description="Show this server's package history.")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def package_history(self, ctx: commands.Context) -> None:
        rows = await self.bot.db.get_package_history(ctx.guild.id, limit=10)
        if not rows:
            await ctx.send(embed=make_embed("📦 Package history", "No package history for this server yet.", color=COLOR).to_embed())
            return
        lines = []
        for r in rows:
            d = PACKAGE_DEFS.get(str(r["package_key"]))
            name = d.name if d else str(r["package_key"])
            when = f"<t:{int(r['created_at'])}:R>"
            lines.append(f"• **{str(r['action']).capitalize()}** {name} — {when} (by <@{r['by_id']}>)" if r["by_id"] else f"• **{str(r['action']).capitalize()}** {name} — {when}")
        await ctx.send(embed=make_embed("📦 Package history", "\n".join(lines), color=COLOR).to_embed())


async def setup(bot) -> None:
    await bot.add_cog(Packages(bot))
