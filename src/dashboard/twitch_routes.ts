import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"

export function registerTwitchRoutes(router: express.Router, bot: any, db: Database): void {
  router.get("/servers/:guildId/twitch", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const cog = bot.cogModules?.get("TwitchAlerts")
    const settings = cog ? await cog.getSettings(guildId) : { channel_id: null, ping_type: "none", ping_role_id: null, message: "", enabled: 0 }
    const links = cog ? await cog.listLinks(guildId) : []
    const liveLogins = cog ? await cog.liveLogins(guildId) : []
    res.render("creator_twitch", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, settings, links, liveLogins, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/twitch", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const cog = bot.cogModules?.get("TwitchAlerts")
    if (!cog) { flash(req, "error", "Twitch alerts are still starting."); return res.redirect(`/servers/${guildId}/twitch`) }
    const action = String(req.body.action || "")
    const uid = Number(user.id)
    try {
      if (action === "link") {
        const channel = String(req.body.channel || "").trim()
        const link = await cog.linkChannel(guild, uid, channel)
        flash(req, "ok", `Linked ${link.displayName || link.login}. I'll post when you go live.`)
      } else if (action === "unlink") {
        const ok = await cog.removeLink(guildId, uid)
        flash(req, ok ? "ok" : "error", ok ? "Your Twitch link was removed." : "You don't have a Twitch link here.")
      } else if (action === "end_update") {
        const on = String(req.body.end_update || "") === "1"
        await cog.setEndUpdate(guildId, uid, on)
        flash(req, "ok", on ? "Stream-ended update is on." : "Stream-ended update is off.")
      } else if (action === "settings") {
        const channelId = String(req.body.channel_id || "").trim()
        const pingType = String(req.body.ping_type || "none")
        const pingRoleId = String(req.body.ping_role || "").trim()
        const message = String(req.body.message || "").trim()
        const enabled = String(req.body.enabled || "") === "1" ? 1 : 0
        const valid = new Set<number>()
        for (const ch of guild.channels.cache.values()) {
          if (ch.isTextBased()) valid.add(Number(ch.id))
        }
        const chId = channelId && /^\d+$/.test(channelId) && valid.has(Number(channelId)) ? Number(channelId) : null
        const roleId = pingRoleId && /^\d+$/.test(pingRoleId) ? Number(pingRoleId) : null
        await cog.saveSettings(guild, { channelId: chId, pingType, pingRoleId: roleId, message, enabled })
        flash(req, "ok", "Twitch settings saved.")
      } else if (action === "admin_remove") {
        const raw = String(req.body.user_id || "").trim()
        const ok = /^\d+$/.test(raw) && await cog.removeLink(guildId, Number(raw))
        flash(req, ok ? "ok" : "error", ok ? "Link removed." : "That link no longer exists.")
      }
    } catch (e: any) {
      flash(req, "error", String(e.message || e))
    }
    res.redirect(`/servers/${guildId}/twitch`)
  })
}

export default registerTwitchRoutes
