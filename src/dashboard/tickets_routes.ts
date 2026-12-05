import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"

export function registerTicketRoutes(router: express.Router, bot: any, db: Database): void {
  router.get("/servers/:guildId/tickets", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const tab = String(req.query.tab || "open")
    const open = await db.listReportTickets(guildId, "open", 50, 0)
    const closed = await db.listReportTickets(guildId, "closed", 50, 0)
    res.render("tickets", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, open, closed, tab, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/tickets", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const action = String(req.body.action || "")
    const cog = bot.cogModules?.get("Tickets")
    try {
      if (action === "close_ticket") {
        const ticketId = Number(req.body.ticket_id || 0)
        await cog.closeTicket(guild, ticketId, { id: user.id, username: user.username }, "Closed from the website")
        flash(req, "ok", "Ticket closed and transcript saved.")
      } else if (action === "settings") {
        const logChannelId = String(req.body.log_channel_id || "").trim()
        await db.setFeatureChannel(guildId, "ticket_log", logChannelId ? Number(logChannelId) : null)
        flash(req, "ok", "Ticket settings saved.")
      } else if (action === "post_panel") {
        const channelId = String(req.body.channel_id || "").trim()
        const channel = guild.channels.cache.get(channelId)
        if (!channel || !channel.isTextBased()) { flash(req, "error", "Pick a valid text channel."); return res.redirect(`/servers/${guildId}/tickets`) }
        await cog.postPanel(channel)
        flash(req, "ok", `Ticket panel posted in #${channel.name}.`)
      }
    } catch (e: any) {
      flash(req, "error", String(e.message || e))
    }
    res.redirect(`/servers/${guildId}/tickets`)
  })

  router.get("/servers/:guildId/tickets/:ticketId", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    const ticketId = Number(req.params.ticketId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const ticket = await db.getReportTicket(ticketId)
    const messages = ticket ? await db.listReportNotes(ticketId) : []
    res.render("ticket_detail", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, ticket, messages, flash: popFlash(req) })
  })
}

export default registerTicketRoutes
