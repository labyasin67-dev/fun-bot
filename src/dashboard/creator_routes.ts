import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"

export function registerCreatorRoutes(router: express.Router, bot: any, db: Database): void {
  router.get("/servers/:guildId/creator_panel", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    res.render("creator_panel", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/creator_panel", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const action = String(req.body.action || "")
    const cog = bot.cogModules?.get("CreatorAlerts")
    if (!cog) { flash(req, "error", "Creator Integration is still starting."); return res.redirect(`/servers/${guildId}/creator_panel`) }
    try {
      if (action === "add_alert") {
        const link = String(req.body.link || "").trim()
        const channelId = String(req.body.channel_id || "").trim()
        const platform = String(req.body.platform || "youtube").trim()
        const message = String(req.body.message || "").trim()
        const channel = guild.channels.cache.get(channelId)
        if (!channel || !channel.isTextBased()) { flash(req, "error", "Pick a valid text channel."); return res.redirect(`/servers/${guildId}/creator_panel`) }
        await cog.addAlert(guild, link, channel, message, platform)
        flash(req, "ok", "Alert added.")
      } else if (action === "remove_alert") {
        const num = Number(req.body.num || 0)
        const ok = await cog.removeAlert(guildId, num)
        flash(req, ok ? "ok" : "error", ok ? "Alert removed." : "That alert no longer exists.")
      } else if (action === "toggle_alert") {
        const num = Number(req.body.num || 0)
        const alert = await cog.getAlert(guildId, num)
        if (!alert) { flash(req, "error", "That alert no longer exists."); return res.redirect(`/servers/${guildId}/creator_panel`) }
        await cog.updateAlert(guildId, num, { enabled: alert.enabled ? 0 : 1 })
        flash(req, "ok", alert.enabled ? "Alert turned off." : "Alert turned on.")
      } else if (action === "test_alert") {
        const num = Number(req.body.num || 0)
        const alert = await cog.getAlert(guildId, num)
        if (!alert) { flash(req, "error", "That alert no longer exists."); return res.redirect(`/servers/${guildId}/creator_panel`) }
        await cog.sendTest(guild, alert)
        flash(req, "ok", "Test alert posted.")
      }
    } catch (e: any) {
      flash(req, "error", String(e.message || e))
    }
    res.redirect(`/servers/${guildId}/creator_panel`)
  })
}

export default registerCreatorRoutes
