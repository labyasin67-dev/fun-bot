"""Moderation commands: ban, kick, timeout, warns, purge, slowmode, lock."""

from __future__ import annotations

import asyncio
import re
import time
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from cogs.channels import post_modlog
from utils import COLOR, DANGER, NO_MENTIONS, SUCCESS, WARNING, embed as make_embed, V2Card

if TYPE_CHECKING:
    from main import SocializeBot

DURATION_RE = re.compile(r"^(\d+)\s*([smhd])$", re.IGNORECASE)
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
MAX_TIMEOUT = 28 * 24 * 3600

DEFAULT_BAN_DM = "You were banned from {server}.\nReason: {reason}"
DEFAULT_BAN_ANNOUNCE = "{user} was banned from {server}.\nReason: {reason}"
BAN_PLACEHOLDERS = "{user} {username} {server} {reason} {moderator}"


class ModerationActionError(Exception):
    """A user-facing reason a staff action could not be completed."""


def parse_duration(text: str) -> timedelta | None:
    match = DURATION_RE.fullmatch(text.strip())
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    seconds = amount * UNITS[unit]
    if seconds < 1 or seconds > MAX_TIMEOUT:
        return None
    return timedelta(seconds=seconds)


def format_delta(delta: timedelta) -> str:
    secs = int(delta.total_seconds())
    if secs % 86400 == 0:
        d = secs // 86400
        return f"{d} day{'s' if d != 1 else ''}"
    if secs % 3600 == 0:
        h = secs // 3600
        return f"{h} hour{'s' if h != 1 else ''}"
    if secs % 60 == 0:
        m = secs // 60
        return f"{m} minute{'s' if m != 1 else ''}"
    return f"{secs} second{'s' if secs != 1 else ''}"


def hierarchy_error(actor: discord.Member, target: discord.Member, bot_member: discord.Member) -> str | None:
    if target.id == actor.id:
        return "You can't use that on yourself."
    if target.id == actor.guild.owner_id:
        return "You can't use that on the server owner."
    if actor.id != actor.guild.owner_id and target.top_role >= actor.top_role:
        return "That member is above or equal to you in the role list."
    if target.top_role >= bot_member.top_role:
        return "That member is above or equal to me in the role list."
    return None


async def try_dm(user: discord.abc.User, card: V2Card) -> bool:
    try:
        await user.send(view=(card).to_layout())
        return True
    except discord.HTTPException:
        return False


# --- Dashboard moderation panel helpers (added; the commands below are unchanged) ---

def render_ban_message(
    template: str | None,
    *,
    user: discord.abc.User,
    guild: discord.Guild,
    reason: str,
    moderator: discord.abc.User | None,
    default: str = DEFAULT_BAN_DM,
) -> str:
    username = getattr(user, "name", None) or str(user)
    mention = getattr(user, "mention", f"<@{user.id}>")
    if moderator is None:
        mod_name = "Unknown"
    else:
        mod_name = getattr(moderator, "mention", None) or str(moderator)
    return (
        (template or default)
        .replace("{user}", mention)
        .replace("{username}", username)
        .replace("{server}", guild.name)
        .replace("{reason}", reason or "No reason provided.")
        .replace("{moderator}", mod_name)
    )


async def send_ban_dm(
    member: discord.abc.User,
    guild: discord.Guild,
    reason: str,
    moderator: discord.abc.User | None,
    settings: Any,
) -> bool:
    why = reason or "No reason provided."
    enabled = bool(settings and int(settings["ban_dm_enabled"] or 0))
    if enabled:
        text = render_ban_message(
            settings["ban_dm_message"] if settings else None,
            user=member,
            guild=guild,
            reason=why,
            moderator=moderator,
            default=DEFAULT_BAN_DM,
        )
        return await try_dm(member, make_embed("You were banned", text, color=DANGER))
    return await try_dm(
        member,
        make_embed("You were banned", f"You were banned from **{guild.name}**.\nReason: {why}", color=DANGER),
    )


def _require_bot_member(guild: discord.Guild) -> discord.Member:
    if guild.me is None:
        raise ModerationActionError("I'm still starting up in this server. Try again in a moment.")
    return guild.me


def _require_hierarchy(actor: discord.Member, target: discord.Member, guild: discord.Guild) -> None:
    err = hierarchy_error(actor, target, _require_bot_member(guild))
    if err:
        raise ModerationActionError(err)


async def perform_ban(
    bot: Any,
    guild: discord.Guild,
    actor: discord.Member,
    member: discord.Member,
    reason: str | None,
    *,
    recent_bot_bans: dict[tuple[int, int], float] | None = None,
) -> tuple[bool, str]:
    _require_hierarchy(actor, member, guild)
    if not guild.me.guild_permissions.ban_members:
        raise ModerationActionError("I need the Ban Members permission.")
    why = reason or "No reason provided."
    settings = await bot.db.get_settings(guild.id)
    dm_ok = await send_ban_dm(member, guild, why, actor, settings)
    if recent_bot_bans is not None:
        recent_bot_bans[(guild.id, member.id)] = time.time()
    try:
        await member.ban(reason=f"{actor} : {why}", delete_message_seconds=0)
    except discord.Forbidden:
        if recent_bot_bans is not None:
            recent_bot_bans.pop((guild.id, member.id), None)
        raise ModerationActionError("I don't have permission to ban that member.")
    except discord.HTTPException:
        if recent_bot_bans is not None:
            recent_bot_bans.pop((guild.id, member.id), None)
        raise ModerationActionError("Discord rejected the ban. Try again in a moment.")
    await post_modlog(
        bot,
        guild,
        "Member banned",
        f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {actor.mention}\n**Reason:** {why}",
        color=DANGER,
    )
    extra = "" if dm_ok else " I couldn't DM them."
    return dm_ok, f"**{member}** was banned. Reason: {why}.{extra}"


async def perform_unban(bot: Any, guild: discord.Guild, actor: discord.Member, user_id: int) -> str:
    if not _require_bot_member(guild).guild_permissions.ban_members:
        raise ModerationActionError("I need the Ban Members permission.")
    try:
        await guild.unban(discord.Object(id=user_id), reason=f"Unbanned by {actor}")
    except discord.NotFound:
        raise ModerationActionError("I couldn't find a ban for that user ID.")
    except discord.Forbidden:
        raise ModerationActionError("I don't have permission to unban that user.")
    except discord.HTTPException:
        raise ModerationActionError("Discord rejected the unban. Try again in a moment.")
    await post_modlog(
        bot,
        guild,
        "Member unbanned",
        f"**User:** <@{user_id}> (`{user_id}`)\n**Staff:** {actor.mention}",
        color=SUCCESS,
    )
    return f"<@{user_id}> (`{user_id}`) can join again."


async def perform_kick(
    bot: Any,
    guild: discord.Guild,
    actor: discord.Member,
    member: discord.Member,
    reason: str | None,
) -> str:
    _require_hierarchy(actor, member, guild)
    if not guild.me.guild_permissions.kick_members:
        raise ModerationActionError("I need the Kick Members permission.")
    why = reason or "No reason provided."
    dm_ok = await try_dm(
        member,
        make_embed("You were kicked", f"You were kicked from **{guild.name}**.\nReason: {why}", color=DANGER),
    )
    try:
        await member.kick(reason=f"{actor} : {why}")
    except discord.Forbidden:
        raise ModerationActionError("I don't have permission to kick that member.")
    except discord.HTTPException:
        raise ModerationActionError("Discord rejected the kick. Try again in a moment.")
    created = member.created_at.timestamp() if member.created_at else None
    await bot.db.add_alt_mod_action(guild.id, member.id, "kick", created)
    await post_modlog(
        bot,
        guild,
        "Member kicked",
        f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {actor.mention}\n**Reason:** {why}",
        color=DANGER,
    )
    extra = "" if dm_ok else " I couldn't DM them."
    return f"**{member}** was kicked. Reason: {why}.{extra}"


async def perform_timeout(
    bot: Any,
    guild: discord.Guild,
    actor: discord.Member,
    member: discord.Member,
    duration: str,
    reason: str | None,
) -> str:
    _require_hierarchy(actor, member, guild)
    if not guild.me.guild_permissions.moderate_members:
        raise ModerationActionError("I need the Timeout Members permission.")
    delta = parse_duration(duration)
    if delta is None:
        raise ModerationActionError("Use a number followed by s, m, h or d — for example `10m`, `1h`, `1d`. Max 28 days.")
    why = reason or "No reason provided."
    dm_ok = await try_dm(
        member,
        make_embed(
            "You were muted",
            f"You were muted in **{guild.name}** for **{format_delta(delta)}**.\nReason: {why}",
            color=WARNING,
        ),
    )
    try:
        await member.timeout(delta, reason=f"{actor} : {why}")
    except discord.Forbidden:
        raise ModerationActionError("I don't have permission to mute that member.")
    except discord.HTTPException:
        raise ModerationActionError("Discord rejected the mute. Try again in a moment.")
    await post_modlog(
        bot,
        guild,
        "Member muted",
        f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {actor.mention}\n**Duration:** {format_delta(delta)}\n**Reason:** {why}",
        color=WARNING,
    )
    extra = "" if dm_ok else " I couldn't DM them."
    return f"**{member}** is muted for **{format_delta(delta)}**. Reason: {why}.{extra}"


async def perform_warn(
    bot: Any,
    guild: discord.Guild,
    actor: discord.Member,
    member: discord.Member,
    reason: str | None,
) -> str:
    _require_hierarchy(actor, member, guild)
    why = reason or "No reason provided."
    count_before = len(await bot.db.get_warnings(guild.id, member.id))
    warning_id = await bot.db.add_warning(guild.id, member.id, actor.id, why)
    total = count_before + 1
    await try_dm(member, make_embed("You were warned", f"You were warned in **{guild.name}**.\nReason: {why}", color=WARNING))
    await post_modlog(
        bot,
        guild,
        "Member warned",
        f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {actor.mention}\n**Reason:** {why}\n**Warnings:** {total}",
        color=WARNING,
    )
    return f"**{member}** was warned. Reason: {why}\nWarning **#{warning_id}**. They now have **{total}** warning{'s' if total != 1 else ''}."


def _staff_username(user: Any) -> str | None:
    if user is None:
        return None
    return getattr(user, "name", None) or getattr(user, "global_name", None) or getattr(user, "display_name", None)


async def perform_clearwarns(
    bot: Any,
    guild: discord.Guild,
    member_label: str,
    user_id: int,
    *,
    actor: Any = None,
    reason: str | None = None,
    user_name: str | None = None,
) -> str:
    member = guild.get_member(int(user_id)) if guild is not None else None
    removed = await bot.db.clear_warnings(
        guild.id,
        user_id,
        removed_by=int(getattr(actor, "id", 0) or 0),
        removed_by_name=_staff_username(actor),
        user_name=user_name or _staff_username(member),
        removal_reason=reason,
    )
    return f"Removed **{removed}** warning{'s' if removed != 1 else ''} from **{member_label}**."


class Moderation(commands.Cog):
    """Staff tools for bans, kicks, timeouts, warns and channel cleanup."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot

    async def _target_check(self, ctx: commands.Context, member: discord.Member) -> bool:
        assert ctx.guild and ctx.guild.me and isinstance(ctx.author, discord.Member)
        err = hierarchy_error(ctx.author, member, ctx.guild.me)
        if err:
            await ctx.send(view=(make_embed("Can't do that", err, color=DANGER)).to_layout(), ephemeral=True)
            return False
        return True

    @commands.hybrid_command(name="ban", description="Ban a member from the server.")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    @app_commands.describe(member="The member to ban.", reason="Optional reason, shown in the audit log.")
    async def ban(self, ctx: commands.Context, member: discord.Member, *, reason: str | None = None) -> None:
        if not await self._target_check(ctx, member):
            return
        why = reason or "No reason provided."
        assert ctx.guild
        await member.ban(reason=f"{ctx.author} : {why}", delete_message_seconds=0)
        dm_ok = await try_dm(
            member,
            make_embed("You were banned", f"You were banned from **{ctx.guild.name}**.\nReason: {why}", color=DANGER),
        )
        extra = "" if dm_ok else " I couldn't DM them."
        await ctx.send(view=(make_embed("Member banned", f"**{member}** was banned. Reason: {why}.{extra}", color=SUCCESS)).to_layout())
        await post_modlog(self.bot, ctx.guild, "Member banned", f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {ctx.author.mention}\n**Reason:** {why}", color=DANGER)

    @commands.hybrid_command(name="unban", description="Unban a user by their Discord ID.")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    @app_commands.describe(user_id="The numeric Discord ID of the banned user.")
    async def unban(self, ctx: commands.Context, user_id: str) -> None:
        assert ctx.guild
        if not user_id.isdigit():
            await ctx.send(view=(make_embed("Invalid ID", "Give a numeric Discord user ID.", color=DANGER)).to_layout(), ephemeral=True)
            return
        uid = int(user_id)
        try:
            await ctx.guild.unban(discord.Object(id=uid), reason=f"Unbanned by {ctx.author}")
        except discord.NotFound:
            await ctx.send(view=(make_embed("Not banned", "I couldn't find a ban for that user ID.", color=DANGER)).to_layout(), ephemeral=True)
            return
        await ctx.send(view=(make_embed("User unbanned", f"<@{uid}> (`{uid}`) can join again.", color=SUCCESS)).to_layout())

    @commands.hybrid_command(name="kick", description="Kick a member from the server.")
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    @app_commands.describe(member="The member to kick.", reason="Optional reason, shown in the audit log.")
    async def kick(self, ctx: commands.Context, member: discord.Member, *, reason: str | None = None) -> None:
        if not await self._target_check(ctx, member):
            return
        why = reason or "No reason provided."
        assert ctx.guild
        await member.kick(reason=f"{ctx.author} : {why}")
        created = member.created_at.timestamp() if member.created_at else None
        await self.bot.db.add_alt_mod_action(ctx.guild.id, member.id, "kick", created)
        dm_ok = await try_dm(
            member,
            make_embed("You were kicked", f"You were kicked from **{ctx.guild.name}**.\nReason: {why}", color=DANGER),
        )
        extra = "" if dm_ok else " I couldn't DM them."
        await ctx.send(view=(make_embed("Member kicked", f"**{member}** was kicked. Reason: {why}.{extra}", color=SUCCESS)).to_layout())
        await post_modlog(self.bot, ctx.guild, "Member kicked", f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {ctx.author.mention}\n**Reason:** {why}", color=DANGER)

    @commands.hybrid_command(name="timeout", description="Timeout a member. Duration examples: 10m, 1h, 1d.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    @app_commands.describe(member="The member to timeout.", duration="How long, for example 10m, 1h or 1d.", reason="Optional reason.")
    async def timeout(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str | None = None) -> None:
        if not await self._target_check(ctx, member):
            return
        delta = parse_duration(duration)
        if delta is None:
            await ctx.send(view=(make_embed("Invalid duration", "Use a number followed by s, m, h or d — for example `10m`, `1h`, `1d`. Max 28 days.", color=DANGER)).to_layout(), ephemeral=True)
            return
        why = reason or "No reason provided."
        assert ctx.guild
        await member.timeout(delta, reason=f"{ctx.author} : {why}")
        dm_ok = await try_dm(
            member,
            make_embed(
                "You were timed out",
                f"You were timed out in **{ctx.guild.name}** for **{format_delta(delta)}**.\nReason: {why}",
                color=WARNING,
            ),
        )
        extra = "" if dm_ok else " I couldn't DM them."
        await ctx.send(view=(make_embed("Member timed out", f"**{member}** is timed out for **{format_delta(delta)}**. Reason: {why}.{extra}", color=SUCCESS)).to_layout())
        await post_modlog(self.bot, ctx.guild, "Member timed out", f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {ctx.author.mention}\n**Duration:** {format_delta(delta)}\n**Reason:** {why}", color=WARNING)

    @commands.hybrid_command(name="untimeout", description="Remove a timeout from a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    @app_commands.describe(member="The member to remove the timeout from.")
    async def untimeout(self, ctx: commands.Context, member: discord.Member) -> None:
        if not await self._target_check(ctx, member):
            return
        await member.timeout(None, reason=f"Timeout removed by {ctx.author}")
        await ctx.send(view=(make_embed("Timeout removed", f"**{member}** can speak again.", color=SUCCESS)).to_layout())

    @commands.hybrid_group(name="warn", description="Warn a member and log the reason.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="The member to warn.", reason="Why they're being warned.")
    async def warn(self, ctx: commands.Context, member: discord.Member, *, reason: str | None = None) -> None:
        if ctx.invoked_subcommand is not None:
            return
        if not await self._target_check(ctx, member):
            return
        why = reason or "No reason provided."
        assert ctx.guild
        count_before = len(await self.bot.db.get_warnings(ctx.guild.id, member.id))
        warning_id = await self.bot.db.add_warning(ctx.guild.id, member.id, ctx.author.id, why)
        total = count_before + 1
        await try_dm(member, make_embed("You were warned", f"You were warned in **{ctx.guild.name}**.\nReason: {why}", color=WARNING))
        await ctx.send(view=(make_embed("Member warned", f"**{member}** was warned. Reason: {why}\nWarning **#{warning_id}**. They now have **{total}** warning{'s' if total != 1 else ''}.", color=SUCCESS)).to_layout())
        await post_modlog(self.bot, ctx.guild, "Member warned", f"**User:** {member.mention} (`{member.id}`)\n**Staff:** {ctx.author.mention}\n**Reason:** {why}\n**Warning ID:** {warning_id}\n**Warnings:** {total}", color=WARNING)

    @warn.command(name="remove", description="Remove one warning from a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(
        member="The member to remove a warning from.",
        warning="The warning id, or latest.",
        reason="Optional reason for removing the warning.",
    )
    async def warn_remove(
        self,
        ctx: commands.Context,
        member: discord.Member,
        warning: str | None = None,
        *,
        reason: str | None = None,
    ) -> None:
        assert ctx.guild
        raw = (warning or "").strip()
        rest = (reason or "").strip()
        if not raw or raw.lower() in {"latest", "last", "recent"}:
            selector = "latest"
            why = rest or None
        elif raw.isdigit():
            selector = raw
            why = rest or None
        else:
            selector = "latest"
            why = " ".join(part for part in (raw, rest) if part) or None
        record = {
            "removed_by": ctx.author.id,
            "removed_by_name": _staff_username(ctx.author),
            "user_name": _staff_username(member),
            "removal_reason": why,
        }
        if selector == "latest":
            row = await self.bot.db.delete_latest_warning(ctx.guild.id, member.id, **record)
            if row is None:
                await ctx.send(view=(make_embed("No warnings", f"**{member}** has no warnings to remove.", color=DANGER)).to_layout(), ephemeral=True)
                return
        else:
            warning_id = int(selector)
            rows = await self.bot.db.get_warnings(ctx.guild.id, member.id)
            row = next((r for r in rows if int(r["id"]) == warning_id), None)
            if row is None:
                await ctx.send(view=(make_embed("Warning not found", f"**{member}** has no warning **#{warning_id}** in this server.", color=DANGER)).to_layout(), ephemeral=True)
                return
            await self.bot.db.delete_warning(ctx.guild.id, member.id, warning_id, **record)
        left = len(await self.bot.db.get_warnings(ctx.guild.id, member.id))
        original = row["reason"] or "No reason provided."
        extra = f"\n**Removed because:** {why}" if why else ""
        await ctx.send(view=(make_embed(
                "Warning removed",
                f"Removed warning **#{row['id']}** from **{member}**. Original reason: {original}{extra}\nThey now have **{left}** warning{'s' if left != 1 else ''}.",
                color=SUCCESS,
            )).to_layout())

    @commands.hybrid_command(name="warnings", description="List a member's warnings.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="The member whose warnings you want to see.")
    async def warnings(self, ctx: commands.Context, member: discord.Member) -> None:
        assert ctx.guild
        rows = await self.bot.db.get_warnings(ctx.guild.id, member.id)
        if not rows:
            await ctx.send(view=(make_embed("Warnings", f"**{member}** has no warnings.")).to_layout())
            return
        lines = []
        for row in rows:
            reason = row["reason"] or "No reason provided."
            lines.append(f"**#{row['id']}.** {reason} — by <@{row['moderator_id']}>")
        await ctx.send(view=(make_embed(f"Warnings for {member}", "\n".join(lines[:25]))).to_layout())

    @commands.hybrid_command(name="clearwarns", description="Clear all warnings for a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="The member whose warnings should be cleared.", reason="Optional reason for clearing the warnings.")
    async def clearwarns(self, ctx: commands.Context, member: discord.Member, *, reason: str | None = None) -> None:
        assert ctx.guild
        summary = await perform_clearwarns(
            self.bot,
            ctx.guild,
            str(member),
            member.id,
            actor=ctx.author,
            reason=reason,
            user_name=_staff_username(member),
        )
        await ctx.send(view=(make_embed("Warnings cleared", summary, color=SUCCESS)).to_layout())

    @commands.hybrid_command(name="purge", description="Delete a number of recent messages in this channel.")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    @app_commands.describe(amount="How many messages to delete (1–100).")
    async def purge(self, ctx: commands.Context, amount: int) -> None:
        if amount < 1 or amount > 100:
            await ctx.send(view=(make_embed("Invalid amount", "Choose a number from 1 to 100.", color=DANGER)).to_layout(), ephemeral=True)
            return
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send(view=(make_embed("Can't purge here", "I can only purge text channels.", color=DANGER)).to_layout(), ephemeral=True)
            return
        if ctx.interaction:
            await ctx.defer(ephemeral=True)
        deleted = await ctx.channel.purge(limit=amount + (0 if ctx.interaction else 1), check=lambda m: True)
        # For prefix commands, the invoke message is included in the purge window; that's intended.
        count = len(deleted)
        await ctx.send(view=(make_embed("Messages deleted", f"Deleted **{count}** message{'s' if count != 1 else ''}.", color=SUCCESS)).to_layout(), ephemeral=True, delete_after=5)
        await post_modlog(self.bot, ctx.guild, "Messages purged", f"**Channel:** {ctx.channel.mention}\n**Staff:** {ctx.author.mention}\n**Deleted:** {count}", color=WARNING)

    @commands.hybrid_command(name="slowmode", description="Set slowmode in this channel, in seconds. 0 turns it off.")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    @app_commands.describe(seconds="Slowmode delay in seconds (0–21600). 0 disables it.")
    async def slowmode(self, ctx: commands.Context, seconds: int) -> None:
        if seconds < 0 or seconds > 21600:
            await ctx.send(view=(make_embed("Invalid slowmode", "Use a value from 0 to 21600 seconds.", color=DANGER)).to_layout(), ephemeral=True)
            return
        if not isinstance(ctx.channel, (discord.TextChannel, discord.Thread)):
            await ctx.send(view=(make_embed("Can't set slowmode here", "Slowmode only works in text channels.", color=DANGER)).to_layout(), ephemeral=True)
            return
        await ctx.channel.edit(slowmode_delay=seconds, reason=f"Slowmode set by {ctx.author}")
        if seconds == 0:
            await ctx.send(view=(make_embed("Slowmode off", "Slowmode has been disabled in this channel.", color=SUCCESS)).to_layout())
        else:
            await ctx.send(view=(make_embed("Slowmode updated", f"Members can send one message every **{seconds}** second{'s' if seconds != 1 else ''}.", color=SUCCESS)).to_layout())

    @commands.hybrid_command(name="lock", description="Lock a channel so @everyone can't send messages.")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    @app_commands.describe(channel="Channel to lock. Defaults to the current channel.")
    async def lock(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        assert ctx.guild
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send(view=(make_embed("Can't lock that", "I can only lock text channels.", color=DANGER)).to_layout(), ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = False
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"Locked by {ctx.author}")
        await ctx.send(view=(make_embed("Channel locked", f"{target.mention} is locked. @everyone can no longer send messages.", color=SUCCESS)).to_layout())

    @commands.hybrid_command(name="unlock", description="Unlock a channel so @everyone can send messages again.")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    @app_commands.describe(channel="Channel to unlock. Defaults to the current channel.")
    async def unlock(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        assert ctx.guild
        target = channel or ctx.channel
        if not isinstance(target, discord.TextChannel):
            await ctx.send(view=(make_embed("Can't unlock that", "I can only unlock text channels.", color=DANGER)).to_layout(), ephemeral=True)
            return
        overwrite = target.overwrites_for(ctx.guild.default_role)
        overwrite.send_messages = None
        await target.set_permissions(ctx.guild.default_role, overwrite=overwrite, reason=f"Unlocked by {ctx.author}")
        await ctx.send(view=(make_embed("Channel unlocked", f"{target.mention} is unlocked.", color=SUCCESS)).to_layout())

    # --- Added: ban announcement (Messages panel) and .mute/.unmute names ---

    async def _ban_audit(
        self, guild: discord.Guild, user: discord.abc.User
    ) -> tuple[discord.abc.User | None, str | None]:
        await asyncio.sleep(0.8)
        try:
            async for entry in guild.audit_logs(limit=6, action=discord.AuditLogAction.ban):
                if entry.target and getattr(entry.target, "id", None) == user.id:
                    return entry.user, entry.reason
        except discord.HTTPException:
            pass
        return None, None

    @commands.Cog.listener("on_member_ban")
    async def ban_announcement(self, guild: discord.Guild, user: discord.User) -> None:
        settings = await self.bot.db.get_settings(guild.id)
        if not settings or not int(settings["ban_announce_enabled"] or 0):
            return
        channel_id = settings["ban_announce_channel_id"]
        if not channel_id:
            return
        channel = guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            return
        moderator, reason = await self._ban_audit(guild, user)
        text = render_ban_message(
            settings["ban_announce_message"],
            user=user,
            guild=guild,
            reason=reason or "No reason provided.",
            moderator=moderator,
            default=DEFAULT_BAN_ANNOUNCE,
        )
        try:
            await channel.send(view=(make_embed("Member banned", text, color=DANGER)).to_layout(), allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            pass

    @commands.hybrid_command(name="mute", description="Mute (timeout) a member. Duration examples: 10m, 1h, 1d.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    @app_commands.describe(member="The member to mute.", duration="How long, for example 10m, 1h or 1d.", reason="Optional reason.")
    async def mute(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str | None = None) -> None:
        """Same as .timeout; runs the existing timeout command."""
        await ctx.invoke(self.timeout, member, duration, reason=reason)

    @commands.hybrid_command(name="unmute", description="Unmute a member (remove their timeout).")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    @app_commands.describe(member="The member to unmute.")
    async def unmute(self, ctx: commands.Context, member: discord.Member) -> None:
        """Same as .untimeout; runs the existing untimeout command."""
        await ctx.invoke(self.untimeout, member)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(Moderation(bot))

def resolve_reply_target(ctx):
    try:
        ref=getattr(getattr(ctx, "message", None), "reference", None)
        if ref and getattr(ref, "resolved", None) is not None:
            return getattr(ref.resolved, "author", None)
    except Exception: pass
    return None
