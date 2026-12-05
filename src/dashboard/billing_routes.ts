import express, { Request, Response } from "express"
import { Database } from "../database"
import { currentUser, requireUser, canManageGuild, ensureCsrf, requireCsrf, flash, popFlash, avatarUrl } from "./auth"

export function registerBillingRoutes(router: express.Router, bot: any, db: Database): void {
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

  router.post("/servers/:guildId/billing/cancel", async (req: Request, res: Response) => {
    const user = requireUser(req, res)
    if (!user) return
    const guildId = Number(req.params.guildId)
    if (!canManageGuild(req, guildId)) { flash(req, "error", "You need Administrator in that community."); return res.redirect("/servers") }
    const sub = await db.getSubscriptionForGuild(guildId)
    if (!sub || !sub.stripe_customer_id) {
      flash(req, "error", "No active subscription found.")
      return res.redirect(`/servers/${guildId}/billing`)
    }
    try {
      await require("../stripe_billing").cancelSubscription(sub.stripe_customer_id)
      flash(req, "ok", "Subscription cancelled at the end of the current period.")
    } catch (e: any) {
      flash(req, "error", `Could not cancel: ${e.message}`)
    }
    res.redirect(`/servers/${guildId}/billing`)
  })
}

export default registerBillingRoutes
