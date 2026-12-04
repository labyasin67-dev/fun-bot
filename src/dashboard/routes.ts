import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"
import * as path from "path"

const PLANS: Record<string, { label: string; price_cents: number; price_dollars: number; period_label: string }> = {
  monthly: { label: "Monthly", price_cents: 1000, price_dollars: 10, period_label: "per month" },
  yearly: { label: "Yearly", price_cents: 7000, price_dollars: 70, period_label: "per year" },
  lifetime: { label: "Lifetime", price_cents: 20000, price_dollars: 200, period_label: "one-time" },
}
const TRIAL_DAYS = 7
const CANCELLATION_POLICY = "7-day cancellation policy"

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

  // --- Pricing ---
  router.get("/pricing", async (_req: Request, res: Response) => {
    res.render("pricing", { plans: PLANS, trialDays: TRIAL_DAYS, cancellationPolicy: CANCELLATION_POLICY })
  })

  // --- Billing success/cancel ---
  router.get("/billing/success", (_req: Request, res: Response) => {
    res.render("billing_success", { cancellationPolicy: CANCELLATION_POLICY })
  })

  router.get("/billing/cancel", (_req: Request, res: Response) => {
    res.render("billing_cancel")
  })

  // --- Cart ---
  function getCart(req: Request): any[] {
    return (req.session as any).cart || []
  }
  function saveCart(req: Request, items: any[]): void {
    (req.session as any).cart = items
  }
  function getCartCoupon(req: Request): any | null {
    const c = (req.session as any).cart_coupon
    return c && c.code ? c : null
  }
  function saveCartCoupon(req: Request, c: any | null): void {
    if (c) (req.session as any).cart_coupon = c
    else delete (req.session as any).cart_coupon
  }
  function cartTotals(items: any[], coupon: any | null): { subtotalCents: number; discountCents: number; totalCents: number } {
    let subtotal = 0
    for (const item of items) subtotal += PLANS[item.plan]?.price_cents || 0
    let discount = 0
    if (coupon) {
      if (coupon.percent === 100) discount = subtotal
      else if (coupon.percent) discount = Math.floor(subtotal * (coupon.percent / 100))
      else if (coupon.amountOff) discount = Math.min(subtotal, coupon.amountOff)
    }
    return { subtotalCents: subtotal, discountCents: discount, totalCents: Math.max(0, subtotal - discount) }
  }

  router.get("/cart", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const items = getCart(req)
    const coupon = getCartCoupon(req)
    const enriched = items.map((item: any) => ({ ...item, planLabel: PLANS[item.plan]?.label || item.plan, priceCents: PLANS[item.plan]?.price_cents || 0, periodLabel: PLANS[item.plan]?.period_label || "", trialAvailable: item.trial === "monthly" || item.trial === "yearly" }))
    const totals = cartTotals(enriched, coupon)
    res.render("cart", { cartItems: enriched, cartCoupon: coupon, cartTotals: totals, trialDays: TRIAL_DAYS, cancellationPolicy: CANCELLATION_POLICY, csrfToken: (req.session as any).csrf_token })
  })

  router.post("/cart", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const action = String(req.body.action || "")
    const bot: any = (req as any).bot
    if (action === "add") {
      const plan = String(req.body.plan || "monthly")
      if (!PLANS[plan]) flash(req, "error", "Invalid plan.")
      else {
        const raw = String(req.body.guild_id || "").trim()
        if (!/^\d+$/.test(raw)) flash(req, "error", "Pick a server.")
        else if (!canManageGuild(req, Number(raw))) flash(req, "error", "You need Administrator in that community.")
        else {
          const guildId = Number(raw)
          const live = bot.guilds?.cache.get(guildId)
          if (!live) flash(req, "error", "The bot is not in that server yet.")
          else {
            const items = getCart(req).filter((i: any) => i.guild_id !== guildId)
            items.push({ plan, guild_id: guildId, guild_name: live.name || "", trial: String(req.body.trial || "") in { "1": 1, on: 1, true: 1 } })
            saveCart(req, items)
            flash(req, "ok", `Added ${PLANS[plan].label} for that server to your cart.`)
          }
        }
      }
    } else if (action === "remove") {
      try { const idx = Number(req.body.index); const items = getCart(req); if (0 <= idx && idx < items.length) { const removed = items.splice(idx, 1)[0]; saveCart(req, items); flash(req, "ok", `Removed ${PLANS[removed.plan]?.label || removed.plan} from your cart.`) } } catch { flash(req, "error", "Invalid cart item.") }
    } else if (action === "clear") {
      saveCart(req, [])
      saveCartCoupon(req, null)
      flash(req, "ok", "Cart cleared.")
    } else if (action === "coupon") {
      const code = String(req.body.coupon_code || "").trim().toUpperCase() || null
      if (!code) flash(req, "error", "Enter a coupon code.")
      else {
        const normalized = code === "MEOWCHI100" ? { code: "MEOWCHI100", percent: 100, amountOff: null } : null
        if (!normalized) flash(req, "error", `Coupon code ${code} is not valid.`)
        else { saveCartCoupon(req, normalized); flash(req, "ok", `Coupon ${normalized.code} applied.`) }
      }
    } else if (action === "remove_coupon") {
      saveCartCoupon(req, null)
      flash(req, "ok", "Coupon removed.")
    }
    res.redirect("/cart")
  })

  router.post("/cart/checkout", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    try { const idx = Number(req.body.index || 0); const items = getCart(req); if (!(0 <= idx && idx < items.length)) { flash(req, "error", "That cart item is gone."); return res.redirect("/cart") } const item = items[idx]; if (!canManageGuild(req, item.guild_id)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/cart") } const guild = bot.guilds?.cache.get(item.guild_id); if (!guild) { flash(req, "error", "The bot is not in that server yet."); return res.redirect("/cart") } const stripeSk = process.env.STRIPE_SECRET_KEY; if (!stripeSk) { flash(req, "error", "Payments are not enabled yet."); return res.redirect("/pricing") } const coupon = getCartCoupon(req); const base = process.env.DASHBOARD_URL || "http://localhost:8080"; const sessionUrl = `${base}/stripe/checkout/${item.plan}/${item.guild_id}`; flash(req, "ok", `Redirecting to Stripe Checkout for ${PLANS[item.plan].label}...`); res.redirect(sessionUrl) } catch { flash(req, "error", "Checkout failed."); res.redirect("/cart") }
  })

  // --- Subscribe ---
  router.get("/subscribe", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const plan = String(req.query.plan || "monthly")
    if (!PLANS[plan]) flash(req, "error", "Invalid plan.")
    else {
      const botGuildIds = new Set(bot.guilds?.cache?.map((g: any) => g.id) || [])
      const guilds = (req.session as any).guilds || []
      const servers = guilds.filter((g: any) => botGuildIds.has(Number(g.id))).map((g: any) => ({ id: Number(g.id), name: g.name }))
      if (!servers.length) {
        res.render("subscribe", { plan, planLabel: PLANS[plan].label, price: PLANS[plan].price_dollars, servers: [], trialDays: TRIAL_DAYS, trialAvailable: false, trialSelected: false, cancellationPolicy: CANCELLATION_POLICY, inviteUrl: `https://discord.com/api/oauth2/authorize?client_id=${CLIENT_ID}&permissions=8&scope=bot`, csrfToken: (req.session as any).csrf_token })
      } else {
        res.render("subscribe", { plan, planLabel: PLANS[plan].label, price: PLANS[plan].price_dollars, servers, trialDays: TRIAL_DAYS, trialAvailable: plan === "monthly" || plan === "yearly", trialSelected: (plan === "monthly" || plan === "yearly"), cancellationPolicy: CANCELLATION_POLICY, inviteUrl: `https://discord.com/api/oauth2/authorize?client_id=${CLIENT_ID}&permissions=8&scope=bot`, csrfToken: (req.session as any).csrf_token })
      }
    }
  })

  router.post("/subscribe/checkout", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const plan = String(req.body.plan || "monthly")
    if (!PLANS[plan]) { flash(req, "error", "Invalid plan."); return res.redirect("/subscribe") }
    const raw = String(req.body.guild_id || "").trim()
    if (!/^\d+$/.test(raw)) { flash(req, "error", "Pick a server."); return res.redirect(`/subscribe?plan=${plan}`) }
    const guildId = Number(raw)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect(`/subscribe?plan=${plan}`) }
    const guild = bot.guilds?.cache.get(guildId)
    if (!guild) { flash(req, "error", "The bot is not in that server yet."); return res.redirect(`/subscribe?plan=${plan}`) }
    const stripeSk = process.env.STRIPE_SECRET_KEY
    if (!stripeSk) { flash(req, "error", "Payments are not enabled yet."); return res.redirect("/pricing") }
    const wantTrial = String(req.body.trial || "") in { "1": 1, on: 1, true: 1 } && (plan === "monthly" || plan === "yearly")
    const base = process.env.DASHBOARD_URL || "http://localhost:8080"
    const sessionUrl = `${base}/stripe/checkout/${plan}/${guildId}`
    flash(req, "ok", `Redirecting to Stripe Checkout for ${PLANS[plan].label}...`)
    res.redirect(sessionUrl)
  })

  // --- Stripe webhook ---
  router.post("/stripe/webhook", async (req: Request, res: Response) => {
    res.json({ received: true })
  })

  // --- Stripe checkout page ---
  router.get("/stripe/checkout/:plan/:guildId", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const { plan, guildId } = req.params
    if (!PLANS[plan]) { flash(req, "error", "Invalid plan."); return res.redirect("/pricing") }
    const gid = Number(guildId)
    if (!canManageGuild(req, gid)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const guild = bot.guilds?.cache.get(gid)
    if (!guild) { flash(req, "error", "The bot is not in that server yet."); return res.redirect("/servers") }
    res.render("subscribe", { plan, planLabel: PLANS[plan].label, price: PLANS[plan].price_dollars, servers: [{ id: gid, name: guild.name }], trialDays: TRIAL_DAYS, trialAvailable: plan === "monthly" || plan === "yearly", trialSelected: false, cancellationPolicy: CANCELLATION_POLICY, csrfToken: (req.session as any).csrf_token })
  })

  // --- Admin coupons ---
  router.get("/admin/coupons", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const ownerIds = new Set<number>()
    const raw = process.env.OWNER_IDS || ""
    for (const part of raw.split(",")) { const n = Number(part.trim()); if (!isNaN(n)) ownerIds.add(n) }
    if (!ownerIds.has(Number(user.id))) { flash(req, "error", "Bot owner only."); return res.redirect("/servers") }
    res.render("coupons", { csrfToken: (req.session as any).csrf_token })
  })

  router.post("/admin/coupons", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const ownerIds = new Set<number>()
    const raw = process.env.OWNER_IDS || ""
    for (const part of raw.split(",")) { const n = Number(part.trim()); if (!isNaN(n)) ownerIds.add(n) }
    if (!ownerIds.has(Number(user.id))) { flash(req, "error", "Bot owner only."); return res.redirect("/servers") }
    const code = String(req.body.code || "").trim() || null
    if (!code) flash(req, "error", "Enter a coupon code.")
    else { flash(req, "ok", `Coupon ${code.toUpperCase()} would be created in Stripe (Stripe key required).`) }
    res.redirect("/admin/coupons")
  })

  // --- Admin settings ---
  router.get("/admin-settings", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const ownerIds = new Set<number>()
    const raw = process.env.OWNER_IDS || ""
    for (const part of raw.split(",")) { const n = Number(part.trim()); if (!isNaN(n)) ownerIds.add(n) }
    const isOwner = ownerIds.has(Number(user.id))
    const grants = await db.listPremiumGrants(true)
    const subs: any[] = []
    const servers: any[] = []
    const contactBody = await db.getSitePage("contact") || ""
    res.render("admin_settings", { user, avatarUrl: avatarUrl(user), servers, grants, stripeSubs: subs, isOwner, contactBody, csrfToken: (req.session as any).csrf_token })
  })

  router.post("/admin-settings", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const ownerIds = new Set<number>()
    const raw = process.env.OWNER_IDS || ""
    for (const part of raw.split(",")) { const n = Number(part.trim()); if (!isNaN(n)) ownerIds.add(n) }
    const isOwner = ownerIds.has(Number(user.id))
    const action = String(req.body.action || "")
    if (action === "save_page") {
      const key = String(req.body.page_key || "").trim()
      const body = String(req.body.body || "")
      if (key !== "contact") flash(req, "error", "Unknown page.")
      else if (!body.trim()) flash(req, "error", "That page cannot be empty.")
      else { await db.setSitePage(key, body.slice(0, 20000)); flash(req, "ok", "Contact Us page saved and published.") }
    } else if (action === "grant_guild" && isOwner) {
      const rawId = String(req.body.guild_id || "").trim()
      if (!/^\d+$/.test(rawId)) flash(req, "error", "Enter a numeric guild ID.")
      else { await db.addPremiumGrant({ grantType: "guild", guildId: Number(rawId), note: String(req.body.note || "").trim() || null, grantedBy: Number(user.id) }); flash(req, "ok", `Granted Premium to guild ${rawId}.`) }
    } else if (action === "revoke" && isOwner) {
      try { const grantId = Number(req.body.grant_id || 0); if (grantId && await db.revokePremiumGrant(grantId)) flash(req, "ok", "Grant revoked."); else flash(req, "error", "That grant was not found or was already revoked.") } catch { flash(req, "error", "Invalid grant ID.") }
    }
    res.redirect("/admin-settings")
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

  router.get("/health", (_req: Request, res: Response) => {
    res.json({ status: "ok", bot_ready: bot.isReady?.() })
  })

  return router
}
