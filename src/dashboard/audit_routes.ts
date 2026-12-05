import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"

export function registerAuditRoutes(router: express.Router, bot: any, db: Database): void {
  router.get("/servers/:guildId/auditlogs", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const logs = await db.recentModLog(guildId, 100)
    res.render("auditlogs", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, logs, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/auditlogs/page/:page", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    const page = Number(req.params.page || 1)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const logs = await db.recentModLog(guildId, 50)
    res.render("auditlogs", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, logs, page, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/auditlogs/clear", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    await db.query("DELETE FROM mod_logs WHERE guild_id = $1", [guildId])
    flash(req, "ok", "Audit log cleared.")
    res.redirect(`/servers/${guildId}/auditlogs`)
  })
}

export default registerAuditRoutes
