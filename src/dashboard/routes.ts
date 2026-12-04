import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"
import * as path from "path"

export function createDashboardRouter(bot: any, db: Database): express.Router {
  const router = express.Router()
  router.use(express.urlencoded({ extended: true }))
  router.use(express.json())

  router.use((req: Request, _res: Response, next) => {
    ;(req as any).bot = bot
    next()
  })

  const CLIENT_ID = process.env.DISCORD_CLIENT_ID || "1573391890227925002"
  const CLIENT_SECRET = process.env.DISCORD_CLIENT_SECRET || ""
  const REDIRECT_URI = `${process.env.DASHBOARD_URL || "http://localhost:8080"}/callback`

  router.get("/", (req: Request, res: Response) => {
    if (currentUser(req)) return res.redirect("/servers")
    res.render("home")
  })

  router.get("/login", (req: Request, res: Response) => {
    if (!CLIENT_SECRET) return res.render("home", { loginDisabled: true })
    const state = require("crypto").randomBytes(16).toString("hex")
    ;(req.session as any).oauth_state = state
    const scope = encodeURIComponent("identify guilds")
    const redirect = encodeURIComponent(REDIRECT_URI)
    res.redirect(`https://discord.com/api/oauth2/authorize?client_id=${CLIENT_ID}&redirect_uri=${redirect}&response_type=code&scope=${scope}&state=${state}&prompt=consent`)
  })

  router.get("/callback", async (_req: Request, res: Response) => {
    const req: any = _req
    const { code, state, error } = req.query as any
    if (error) { flash(req, "error", "Discord login was cancelled."); return res.redirect("/") }
    const expected = (req.session as any).oauth_state
    if (!code || !state || !expected || state !== expected) { flash(req, "error", "Login state did not match."); return res.redirect("/") }
    try {
      const tokenRes = await fetch("https://discord.com/api/oauth2/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          client_id: CLIENT_ID,
          client_secret: CLIENT_SECRET,
          grant_type: "authorization_code",
          code,
          redirect_uri: REDIRECT_URI,
        }),
      })
      const tokenData: any = await tokenRes.json()
      if (!tokenData.access_token) { flash(req, "error", "Could not complete login."); return res.redirect("/") }
      const accessToken = tokenData.access_token
      const userRes = await fetch("https://discord.com/api/v10/users/@me", { headers: { Authorization: `Bearer ${accessToken}` } })
      const user: any = await userRes.json()
      const guildsRes = await fetch("https://discord.com/api/v10/users/@me/guilds", { headers: { Authorization: `Bearer ${accessToken}` } })
      const guilds: any = await guildsRes.json()
      const managed = (Array.isArray(guilds) ? guilds : []).filter((g: any) => {
        const perms = Number(g.permissions || 0)
        return (perms & 0x8) !== 0 || g.owner === true
      })
      ;(req.session as any).user = { id: String(user.id), username: user.global_name || user.username, avatar: user.avatar }
      ;(req.session as any).guilds = managed.map((g: any) => ({ id: String(g.id), name: g.name, icon: g.icon, permissions: Number(g.permissions || 0), owner: Boolean(g.owner) }))
      ;(req.session as any).csrf_token = require("crypto").randomBytes(32).toString("hex")
      res.redirect((req.session as any).oauth_next || "/servers")
    } catch {
      flash(req, "error", "Could not complete Discord login.")
      res.redirect("/")
    }
  })

  router.post("/logout", (_req: Request, res: Response) => {
    ;(_req.session as any).destroy(() => {})
    res.redirect("/")
  })

  router.get("/servers", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guilds = (req.session as any).guilds || []
    const botGuildIds = new Set(bot.guilds?.cache?.map((g: any) => g.id) || [])
    const rows = guilds.map((g: any) => {
      const id = Number(g.id)
      const live = bot.guilds?.cache.get(id)
      return {
        id, name: live?.name ?? g.name, icon: g.icon ? `https://cdn.discordapp.com/icons/${g.id}/${g.icon}.png` : (live?.icon ? live.icon.url : ""),
        present: botGuildIds.has(id),
        members: live?.memberCount,
      }
    })
    rows.sort((a: any, b: any) => (a.present ? 0 : 1) - (b.present ? 0 : 1) || a.name.localeCompare(b.name))
    res.render("servers", { user, avatarUrl: avatarUrl(user), servers: rows, botReady: bot.isReady?.(), flash: popFlash(req) })
  })

  router.get("/servers/:guildId", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const online = guild.members?.cache.filter((m: any) => !m.user.bot).size || 0
    res.render("overview", { user, avatarUrl: avatarUrl(user), guild, guildId, memberCount: guild.memberCount, onlineCount: online, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/channels", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const textChannels = guild.channels.cache.filter((c: any) => c.isText?.() && !c.isThread?.()).map((c: any) => ({ id: c.id, name: c.name }))
    const features = ["welcome", "levelups", "modlog", "alts", "counting", "anonymous", "troll", "games", "jtc"]
    const assignments: Record<string, number[]> = {}
    for (const f of features) {
      assignments[f] = await db.getFeatureChannels(guildId, f)
    }
    res.render("channels", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, textChannels, assignments, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/channels", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const { feature, channel_id } = req.body
    if (channel_id === "none" || channel_id === "") {
      await db.setFeatureChannel(guildId, feature, null)
      flash(req, "ok", `Cleared ${feature} channel.`)
    } else {
      await db.setFeatureChannel(guildId, feature, Number(channel_id))
      flash(req, "ok", `Set ${feature} channel.`)
    }
    res.redirect(`/servers/${guildId}/channels`)
  })

  router.get("/servers/:guildId/levels", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const levelRoles = await db.levelRoles(guildId)
    res.render("levels", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, levelRoles, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/moderation", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const logs = await db.recentModLog(guildId, 40)
    res.render("moderation", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, logs, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/billing", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const sub = await db.getSubscriptionForGuild(guildId)
    const paymentsReady = Boolean(process.env.STRIPE_SECRET_KEY)
    res.render("billing", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, sub, planText: sub?.plan || null, statusText: sub ? `Status: ${sub.status}` : "Not subscribed.", paymentsReady, flash: popFlash(req) })
  })

  router.post("/servers/:guildId/billing/portal", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const sub = await db.getSubscriptionForGuild(guildId)
    if (!sub || !sub.stripe_customer_id) {
      flash(req, "error", "No active Stripe subscription found.")
      return res.redirect(`/servers/${guildId}/billing`)
    }
    try {
      const url = await require("../stripe_billing").createPortalSession({
        creds: { secret_key: process.env.STRIPE_SECRET_KEY || "", publishable_key: "", webhook_secret: null, account_id: null, account_email: null, account_country: null, price_monthly: null, price_yearly: null, price_lifetime: null },
        customerId: sub.stripe_customer_id,
        returnUrl: `${process.env.DASHBOARD_URL || "http://localhost:8080"}/servers/${guildId}/billing`,
      })
      res.redirect(url)
    } catch (e: any) {
      flash(req, "error", `Could not open Stripe portal: ${e.message}`)
      res.redirect(`/servers/${guildId}/billing`)
    }
  })

  router.get("/servers/:guildId/tickets", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const open = await db.listReportTickets(guildId, "open", 50, 0)
    const closed = await db.listReportTickets(guildId, "closed", 50, 0)
    res.render("tickets", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, open, closed, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/customroles", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const roles = await db.listCustomRoles(guildId)
    res.render("customroles", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, roles, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/auditlogs", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    res.render("auditlogs", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/creator_panel", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    res.render("creator_panel", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/games", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const disabled = await db.disabledGameKeys(guildId)
    res.render("games", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, disabled, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/welcome", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const settings = await db.getSettings(guildId)
    res.render("welcome", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, settings, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/selfroles", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const selfRoles = await db.selfRoles(guildId)
    res.render("selfroles", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, selfRoles, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/reports", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const open = await db.listReportTickets(guildId, "open", 50, 0)
    res.render("reports", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, open, flash: popFlash(req) })
  })

  router.get("/servers/:guildId/alts", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server."); return res.redirect("/servers") }
    const config = await db.getAltConfig(guildId)
    const flags = await db.recentAltFlags(guildId, 15)
    const whitelist = await db.listAltWhitelist(guildId)
    res.render("alts", { user, avatarUrl: avatarUrl(user), guildId, guildName: guild.name, config, flags, whitelist, flash: popFlash(req) })
  })

  router.get("/admin", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const ownerIds = new Set<number>()
    const raw = process.env.OWNER_IDS || ""
    for (const part of raw.split(",")) {
      const n = Number(part.trim())
      if (!isNaN(n)) ownerIds.add(n)
    }
    if (!ownerIds.has(Number(user.id))) {
      flash(req, "error", "Bot owner only.")
      return res.redirect("/servers")
    }
    const adminUsers = await db.listAdminUsers()
    const grants = await db.listPremiumGrants(true)
    res.render("admin", { user, avatarUrl: avatarUrl(user), adminUsers, grants, flash: popFlash(req) })
  })

  router.get("/health", (_req: Request, res: Response) => {
    res.json({ status: "ok", bot_ready: bot.isReady?.() })
  })

  return router
}
