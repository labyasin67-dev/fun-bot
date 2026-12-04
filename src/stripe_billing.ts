import Stripe from "stripe"
import { Database } from "./database"

export const OWNER_SECRET_KEY = "stripe_secret_key"
export const OWNER_PUBLISHABLE_KEY = "stripe_publishable_key"
export const OWNER_WEBHOOK_SECRET = "stripe_webhook_secret"
export const OWNER_PRICE_MONTHLY = "stripe_price_monthly"
export const OWNER_PRICE_YEARLY = "stripe_price_yearly"
export const OWNER_PRICE_LIFETIME = "stripe_price_lifetime"
export const OWNER_ACCOUNT_ID = "stripe_account_id"
export const OWNER_ACCOUNT_EMAIL = "stripe_account_email"
export const OWNER_ACCOUNT_COUNTRY = "stripe_account_country"

export interface StripeCredentials {
  source: "owner_settings" | "legacy_env"
  secret_key: string
  publishable_key: string
  webhook_secret: string | null
  account_id: string | null
  account_email: string | null
  account_country: string | null
  price_monthly: string | null
  price_yearly: string | null
  price_lifetime: string | null
}

export async function loadStripeCredentials(db: Database | null): Promise<StripeCredentials | null> {
  if (db) {
    const settings = await db.getOwnerSettings()
    if (settings[OWNER_SECRET_KEY]) {
      return {
        source: "owner_settings",
        secret_key: settings[OWNER_SECRET_KEY],
        publishable_key: settings[OWNER_PUBLISHABLE_KEY] ?? "",
        webhook_secret: settings[OWNER_WEBHOOK_SECRET] ?? null,
        account_id: settings[OWNER_ACCOUNT_ID] ?? null,
        account_email: settings[OWNER_ACCOUNT_EMAIL] ?? null,
        account_country: settings[OWNER_ACCOUNT_COUNTRY] ?? null,
        price_monthly: settings[OWNER_PRICE_MONTHLY] ?? null,
        price_yearly: settings[OWNER_PRICE_YEARLY] ?? null,
        price_lifetime: settings[OWNER_PRICE_LIFETIME] ?? null,
      }
    }
  }
  const secret = process.env.STRIPE_SECRET_KEY
  const publishable = process.env.STRIPE_PUBLISHABLE_KEY
  const webhook = process.env.STRIPE_WEBHOOK_SECRET
  if (!secret) return null
  return {
    source: "legacy_env",
    secret_key: secret,
    publishable_key: publishable ?? "",
    webhook_secret: webhook ?? null,
    account_id: null,
    account_email: null,
    account_country: null,
    price_monthly: null,
    price_yearly: null,
    price_lifetime: null,
  }
}

export function credentialsFromEnv(): StripeCredentials | null {
  const secret = process.env.STRIPE_SECRET_KEY
  if (!secret) return null
  return {
    source: "legacy_env",
    secret_key: secret,
    publishable_key: process.env.STRIPE_PUBLISHABLE_KEY ?? "",
    webhook_secret: process.env.STRIPE_WEBHOOK_SECRET ?? null,
    account_id: null,
    account_email: null,
    account_country: null,
    price_monthly: null,
    price_yearly: null,
    price_lifetime: null,
  }
}

export function maskSecret(key: string): string {
  if (!key) return "—"
  const parts = key.split("_")
  if (parts.length >= 3) return `${parts[0]}_${parts[1]}_${"*".repeat(12)}`
  return key.slice(0, 4) + "*".repeat(Math.max(0, key.length - 8)) + key.slice(-4)
}

export function isStripeConfigured(db: Database | null): boolean {
  return Boolean(process.env.STRIPE_SECRET_KEY || (db ? true : false))
}

export function stripeConfigured(db: Database | null): boolean {
  return isStripeConfigured(db)
}

export async function verifyStripeConnection(creds: StripeCredentials): Promise<{ account_id?: string; email?: string; country?: string; charges_enabled?: boolean; payouts_enabled?: boolean }> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  const account = await stripe.accounts.retrieve()
  return {
    account_id: account.id,
    email: account.email ?? undefined,
    country: account.country ?? undefined,
    charges_enabled: account.charges_enabled,
    payouts_enabled: account.payouts_enabled,
  }
}

export function planFromPriceId(priceId: string | null, creds: StripeCredentials | null, prices?: Record<string, string>): string | null {
  if (!priceId) return null
  if (prices) {
    for (const [plan, id] of Object.entries(prices)) {
      if (id === priceId) return plan
    }
  }
  return null
}

export function _priceIdFromSubscription(sub: any): string | null {
  if (!sub) return null
  return sub.id ?? null
}

export function _periodEnd(sub: any): number | null {
  if (!sub) return null
  return sub.current_period_end ?? null
}

export async function _lookupOrCreatePrice(stripe: Stripe, productName: string, amountCents: number, interval: string | null): Promise<string> {
  const search = await stripe.prices.search({ query: `active:'true' AND product.name:'${productName}'` })
  if (search.data.length > 0) return search.data[0].id
  const product = await stripe.products.create({ name: productName })
  const priceOpts: any = { product: product.id, unit_amount: amountCents, currency: "aud" }
  if (interval) priceOpts.recurring = { interval }
  const price = await stripe.prices.create(priceOpts)
  return price.id
}

export async function ensureStripePricesForDb(creds: StripeCredentials): Promise<Record<string, string>> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  const prices: Record<string, string> = {}
  const plans = [
    { id: "monthly", name: "Meowchi Premium Monthly", amount: 1000, interval: "month" },
    { id: "yearly", name: "Meowchi Premium Yearly", amount: 7000, interval: "year" },
    { id: "lifetime", name: "Meowchi Premium Lifetime", amount: 20000, interval: null },
  ]
  for (const plan of plans) {
    prices[plan.id] = await _lookupOrCreatePrice(stripe, plan.name, plan.amount, plan.interval)
  }
  return prices
}

export async function ensureStripePrices(creds: StripeCredentials): Promise<Record<string, string>> {
  return ensureStripePricesForDb(creds)
}

export async function createCheckoutSession(opts: {
  creds: StripeCredentials; priceId: string; plan: string; guildId: number; payerUserId: number;
  successUrl: string; cancelUrl: string; coupon?: string | null; promotionCode?: string | null; trial?: boolean
}): Promise<string> {
  const stripe = new Stripe(opts.creds.secret_key, { apiVersion: "2024-04-10" })
  const lineItems: any[] = [{ price: opts.priceId, quantity: 1 }]
  const discounts: any[] = []
  if (opts.promotionCode) discounts.push({ promotion_code: opts.promotionCode })
  else if (opts.coupon) discounts.push({ coupon: opts.coupon })
  const session = await stripe.checkout.sessions.create({
    mode: opts.trial ? "subscription" : "payment",
    line_items: lineItems,
    success_url: opts.successUrl,
    cancel_url: opts.cancelUrl,
    metadata: { plan: opts.plan, guild_id: String(opts.guildId), payer_user_id: String(opts.payerUserId) },
    discounts,
    ...(opts.trial ? { subscription_data: { trial_period_days: 7 } } : {}),
  })
  if (!session.url) throw new Error("Stripe Checkout returned no URL")
  return session.url
}

export async function createPortalSession(opts: { creds: StripeCredentials; customerId: string; returnUrl: string }): Promise<string> {
  const stripe = new Stripe(opts.creds.secret_key, { apiVersion: "2024-04-10" })
  const session = await stripe.billingPortal.sessions.create({ customer: opts.customerId, return_url: opts.returnUrl })
  return session.url
}

export function constructEvent(payload: Buffer, signature: string, creds: StripeCredentials): Stripe.Event {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  return stripe.webhooks.constructEvent(payload, signature, creds.webhook_secret || "")
}

export async function handleStripeEvent(db: Database, event: Stripe.Event, prices?: Record<string, string>, creds?: StripeCredentials): Promise<void> {
  if (event.type === "checkout.session.completed") {
    const session = event.data.object as any
    const guildId = Number(session.metadata?.guild_id)
    const plan = session.metadata?.plan
    const customerId = session.customer as string
    const subscriptionId = session.subscription as string | null
    if (guildId && plan) {
      await db.upsertSubscription({
        guildId, stripeCustomerId: customerId, stripeSubscriptionId: subscriptionId ?? null,
        plan, status: session.payment_status === "paid" ? "active" : "incomplete",
        currentPeriodEnd: null,
      })
      await db.recordPayment({
        guildId, plan, status: "paid", amountCents: Number(session.amount_total) || null,
        currency: session.currency, stripeCustomerId: customerId, stripePaymentIntentId: session.payment_intent as string | null,
      })
    }
  } else if (event.type === "customer.subscription.updated" || event.type === "customer.subscription.deleted") {
    const sub = event.data.object as any
    const existing = await db.getSubscriptionByStripeId(sub.id)
    if (existing) {
      await db.upsertSubscription({
        guildId: Number(existing.guild_id), stripeSubscriptionId: sub.id,
        plan: sub.plan?.id ? String(sub.plan.id) : existing.plan,
        status: sub.status,
        currentPeriodEnd: sub.current_period_end ? sub.current_period_end : null,
      })
    }
  }
}

export function _couponRow(coupon: any): { code: string; percent_off?: number; amount_off?: number; currency: string; duration: string } {
  return {
    code: coupon.id,
    ...(coupon.percent_off !== undefined ? { percent_off: coupon.percent_off } : {}),
    ...(coupon.amount_off !== undefined ? { amount_off: coupon.amount_off } : {}),
    currency: coupon.currency,
    duration: coupon.duration,
  }
}

export async function getCoupon(creds: StripeCredentials, code: string): Promise<any | null> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  try {
    return await stripe.coupons.retrieve(code)
  } catch {
    return null
  }
}

export async function listCoupons(creds: StripeCredentials, limit = 50): Promise<any[]> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  const coupons = await stripe.coupons.list({ limit })
  return coupons.data
}

export async function listPromotionCodes(creds: StripeCredentials): Promise<any[]> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  const codes = await stripe.promotionCodes.list({ limit: 50 })
  return codes.data
}

export async function getPromotionCode(creds: StripeCredentials, code: string): Promise<any | null> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  try {
    return await stripe.promotionCodes.retrieve(code)
  } catch {
    return null
  }
}

export async function createCoupon(creds: StripeCredentials, opts: { code: string; percentOff?: number; amountOffCents?: number; duration?: string }): Promise<any> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  const opts2: any = { id: opts.code, currency: "aud", duration: opts.duration ?? "once" }
  if (opts.percentOff !== undefined) opts2.percent_off = opts.percentOff
  if (opts.amountOffCents !== undefined) opts2.amount_off = opts.amountOffCents
  return await stripe.coupons.create(opts2)
}

export async function createPromotionCode(creds: StripeCredentials, opts: { code: string; couponId: string }): Promise<any> {
  const stripe = new Stripe(creds.secret_key, { apiVersion: "2024-04-10" })
  return await stripe.promotionCodes.create({ coupon: opts.couponId, code: opts.code })
}
