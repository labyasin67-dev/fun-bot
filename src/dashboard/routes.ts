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

  router.get("/health", (_req: Request, res: Response) => {
    res.json({ status: "ok", bot_ready: bot.isReady?.() })
  })

  return router
}
