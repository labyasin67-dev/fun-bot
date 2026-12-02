"""Twitch alerts pages: members manage their own link; admins set the channel and mention."""

from __future__ import annotations

from typing import Any

import discord
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from cogs.creator_alerts import CreatorError
from cogs.twitch_alerts import twitch_url
from dashboard.auth import can_manage_guild, require_user


def register_twitch_routes(app: FastAPI) -> None:
    from dashboard.routes import _bot, _form, _text_channels, flash, render

    def cog_of(request: Request):
        return _bot(request).get_cog("TwitchAlerts") if _bot(request) is not None else None

    def member_guild(request: Request, user: dict, guild_id: int):
        bot = _bot(request)
        guild = bot.get_guild(guild_id) if bot is not None else None
        if guild is None or guild.get_member(int(user["id"])) is None:
            return None
        return guild

    @app.get("/servers/{guild_id}/twitch")
    async def twitch_from_sidebar(guild_id: int):
        return RedirectResponse(f"/twitch/{guild_id}", status_code=302)

    @app.get("/twitch")
    async def twitch_home(request: Request):
        user = require_user(request)
        if isinstance(user, RedirectResponse):
            return user
        bot = _bot(request)
        uid = int(user["id"])
        guilds = [{"id": g.id, "name": g.name} for g in (bot.guilds if bot is not None else []) if g.get_member(uid) is not None]
        if len(guilds) == 1:
            return RedirectResponse(f"/twitch/{guilds[0]['id']}", status_code=302)
        return render(request, "twitch.html", panel=None, servers=sorted(guilds, key=lambda g: g["name"].lower()))

    @app.get("/twitch/{guild_id}")
    async def twitch_get(request: Request, guild_id: int):
        user = require_user(request)
        if isinstance(user, RedirectResponse):
            return user
        guild = member_guild(request, user, guild_id)
        cog = cog_of(request)
        if guild is None or cog is None:
            flash(request, "error", "You're not in that server, or the bot is still starting.")
            return RedirectResponse("/twitch", status_code=302)
        uid = int(user["id"])
        is_admin = can_manage_guild(request, guild_id)
        settings = await cog.get_settings(guild.id)
        live = await cog.live_logins(guild.id)
        link = await cog.get_link(guild.id, uid)
        mine: dict[str, Any] | None = None
        if link is not None:
            mine = {
                "login": link["login"], "display_name": link["display_name"] or link["login"], "url": twitch_url(link["login"]),
                "end_update": bool(link["end_update"]), "live": link["login"] in live,
            }
        panel: dict[str, Any] = {
            "guild_id": guild.id, "guild_name": guild.name, "csrf_token": request.session.get("csrf_token", ""),
            "configured": cog.configured, "mine": mine, "is_admin": is_admin,
        }
        if is_admin:
            default = cog.resolve_channel(guild, {"channel_id": None})
            role = guild.get_role(int(settings["ping_role_id"])) if settings["ping_role_id"] else None
            panel.update(
                settings={**settings, "role_name": f"@{role.name}" if role else None},
                default_channel=default.name if default else None,
                channels=[(label, [(c.id, c.name) for c in chans]) for label, chans in _grouped(guild)],
                roles=[(r.id, r.name) for r in reversed(guild.roles) if not r.is_default() and not r.managed],
                warnings=cog.warnings_for(guild, settings),
                links=[
                    {
                        "user_id": int(r["user_id"]),
                        "member": (guild.get_member(int(r["user_id"])).display_name if guild.get_member(int(r["user_id"])) else f"ID {r['user_id']}"),
                        "display_name": r["display_name"] or r["login"], "url": twitch_url(r["login"]),
                        "live": r["login"] in live, "end_update": bool(r["end_update"]),
                    }
                    for r in await cog.list_links(guild.id)
                ],
            )
        return render(request, "twitch.html", panel=panel, servers=[])

    def _grouped(guild: discord.Guild):
        from dashboard.routes import _grouped_channels

        return _grouped_channels(guild)

    @app.post("/twitch/{guild_id}")
    async def twitch_post(request: Request, guild_id: int):
        user = require_user(request)
        if isinstance(user, RedirectResponse):
            return user
        form = await _form(request)
        back = RedirectResponse(f"/twitch/{guild_id}", status_code=303)
        guild = member_guild(request, user, guild_id)
        cog = cog_of(request)
        if guild is None or cog is None:
            flash(request, "error", "You're not in that server, or the bot is still starting.")
            return RedirectResponse("/twitch", status_code=303)
        uid = int(user["id"])  # members can only ever act on their own entry
        action = str(form.get("action") or "")
        try:
            if action == "link":
                link = await cog.link_channel(guild, uid, str(form.get("channel") or ""))
                flash(request, "ok", f"Linked {link['display_name']}. I'll post when you go live.")
            elif action == "unlink":
                removed = await cog.remove_link(guild.id, uid)
                flash(request, "ok" if removed else "error", "Your Twitch link was removed." if removed else "You don't have a Twitch link here.")
            elif action == "end_update":
                on = str(form.get("end_update") or "") == "1"
                await cog.set_end_update(guild.id, uid, on)
                flash(request, "ok", "Stream-ended update is on." if on else "Stream-ended update is off. Your alert stays as it was.")
            elif action in {"settings", "admin_remove"}:
                if not can_manage_guild(request, guild_id):
                    flash(request, "error", "Only server admins can do that.")
                    return back
                if action == "admin_remove":
                    raw = str(form.get("user_id") or "")
                    ok = raw.isdigit() and await cog.remove_link(guild.id, int(raw))
                    flash(request, "ok" if ok else "error", "Link removed." if ok else "That link no longer exists.")
                else:
                    valid = {c.id for c in _text_channels(guild)}
                    raw_ch = str(form.get("channel_id") or "")
                    channel_id = int(raw_ch) if raw_ch.isdigit() and int(raw_ch) in valid else None
                    role_raw = str(form.get("ping_role") or "")
                    s = await cog.save_settings(
                        guild,
                        channel_id=channel_id,
                        ping_type=str(form.get("ping_type") or "none"),
                        ping_role_id=int(role_raw) if role_raw.isdigit() else None,
                        message=str(form.get("message") or ""),
                        enabled=1 if str(form.get("enabled") or "") == "1" else 0,
                    )
                    flash(request, "ok", "Settings saved.")
                    for w in cog.warnings_for(guild, s):
                        flash(request, "error", w)
        except CreatorError as err:
            flash(request, "error", str(err))
        return back
