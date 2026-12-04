import { Database } from "./database"
import { dashboardUrl } from "./dashboard/auth"

export const TRIAL_DAYS = 7
export const CANCELLATION_DAYS = 7
export const GRACE_SECONDS = 3 * 24 * 60 * 60

export const CREDIT = "Made by Whiskey/WarRaven"
export const ABN = "20 663 730 704"
export const BUSINESS_NAME = "Meowchi Cafe"
export const BUSINESS_DISCLOSURE = "Meowchi Cafe is operated as a legal business in Australia by Whiskey/WarRaven."

export const COUPON_MEOWCHI100 = "MEOWCHI100"

export const MONTHLY_CENTS = 1000
export const YEARLY_CENTS = 7000
export const LIFETIME_CENTS = 20000

export const LOOKUP_MONTHLY = "monthly"
export const LOOKUP_YEARLY = "yearly"
export const LOOKUP_LIFETIME = "lifetime"

export const PLANS: Record<string, {
  key: string
  label: string
  price_cents: number
  price_dollars: number
  currency: string
  mode: string
  interval: string | null
  lookup_key: string | null
  product_name: string
  period_label: string
  tagline: string
  saving: string | null
  renewal_note: string
}> = {
  monthly: {
    key: "monthly",
    label: "Monthly",
    price_cents: MONTHLY_CENTS,
    price_dollars: MONTHLY_CENTS / 100,
    currency: "aud",
    mode: "payment",
    interval: "month",
    lookup_key: LOOKUP_MONTHLY,
    product_name: "Meowchi Premium Monthly",
    period_label: "per month",
    tagline: "One month of Premium for one server.",
    saving: null,
    renewal_note: "Renews automatically every month unless cancelled.",
  },
  yearly: {
    key: "yearly",
    label: "Yearly",
    price_cents: YEARLY_CENTS,
    price_dollars: YEARLY_CENTS / 100,
    currency: "aud",
    mode: "payment",
    interval: "year",
    lookup_key: LOOKUP_YEARLY,
    product_name: "Meowchi Premium Yearly",
    period_label: "per year",
    tagline: "One year of Premium for one server.",
    saving: "A$20 saved versus 12 monthly payments.",
    renewal_note: "Renews automatically every year unless cancelled.",
  },
  lifetime: {
    key: "lifetime",
    label: "Lifetime",
    price_cents: LIFETIME_CENTS,
    price_dollars: LIFETIME_CENTS / 100,
    currency: "aud",
    mode: "payment",
    interval: null,
    lookup_key: LOOKUP_LIFETIME,
    product_name: "Meowchi Premium Lifetime",
    period_label: "one-time",
    tagline: "One server, Premium forever.",
    saving: null,
    renewal_note: "Never renews — one-time payment.",
  },
}

export const PLAN_KEYS = Object.keys(PLANS)

export const EXEMPT_ROOTS = new Set(["help", "ping", "premium", "games"])
export const ACTIVE_STATUSES = new Set(["active", "trialing"])

export class PremiumRequired extends Error {
  constructor(public guildId: number, public reason: string) {
    super(reason)
    this.name = "PremiumRequired"
  }
}

export function ownerIdsFromEnv(): Set<number> {
  const raw = process.env.OWNER_IDS || ""
  const ids = new Set<number>()
  for (const part of raw.split(",")) {
    const trimmed = part.trim()
    if (!trimmed) continue
    const n = Number(trimmed)
    if (!isNaN(n)) ids.add(n)
  }
  return ids
}

export function planOrNone(plan: string | null): string | null {
  if (plan === null || plan === undefined) return null
  return plan in PLANS ? plan : null
}

export function planLabel(plan: string | null): string | null {
  if (!planOrNone(plan)) return null
  return PLANS[plan!].label
}

export function planPriceText(plan: string | null): string | null {
  if (!planOrNone(plan)) return null
  const p = PLANS[plan!]
  return `A$${p.price_dollars} ${p.period_label}`
}

export function isLifetimePlan(plan: string | null): boolean {
  return plan === "lifetime"
}

export function trialAvailable(plan: string): boolean {
  return plan === "monthly" || plan === "yearly"
}

export function trialNote(plan: string): string | null {
  if (!trialAvailable(plan)) return null
  return `Starts with a ${TRIAL_DAYS}-day free trial. Your card is not charged until the trial ends.`
}

export function pricingUrl(): string {
  const base = dashboardUrl()
  return `${base}/pricing`
}

export function premiumNeededMessage(guildId: number): string {
  return `This server needs Meowchi Cafe Premium to use that feature. ${pricingUrl()}`
}

export function commandIsExempt(commandName: string): boolean {
  const lower = String(commandName || "").toLowerCase()
  for (const root of EXEMPT_ROOTS) {
    if (lower === root || lower.startsWith(root + " ")) return true
  }
  return false
}

export interface SubscriptionRow {
  id?: number
  guild_id: number
  payer_user_id?: number | null
  stripe_customer_id?: string | null
  stripe_subscription_id?: string | null
  plan?: string | null
  status: string
  current_period_end?: number | null
  updated_at?: number
}

export interface AccessResult {
  allowed: boolean
  status: string
  source: string
  detail: string | null
  subscription?: SubscriptionRow | null
}

export async function subscriptionIsEffective(sub: SubscriptionRow | null, now?: number): Promise<boolean> {
  if (!sub) return false
  const status = String(sub.status || "")
  const ts = now ?? Date.now() / 1000
  if (!ACTIVE_STATUSES.has(status)) return false
  const periodEnd = Number(sub.current_period_end || 0)
  if (periodEnd > 0 && periodEnd < ts - GRACE_SECONDS) return false
  return true
}

export function statusLabel(access: AccessResult): string {
  if (!access.allowed) return "Inactive"
  if (access.source === "manual") return "Premium (granted)"
  if (access.source === "stripe") return `Premium (${access.subscription?.plan ?? access.status})`
  return "Premium"
}

export function formatRenewal(ts: number | null): string {
  if (!ts) return "Lifetime"
  return new Date(ts * 1000).toISOString().slice(0, 10)
}

export interface GuildAccess extends AccessResult {
  plan: string | null
  renewal: number | null
  reason: string
}

export async function guildHasPremium(db: Database, guildId: number): Promise<boolean> {
  const access = await guildAccess(db, guildId, false)
  return access.allowed
}

export async function guildAccess(db: Database, guildId: number, required = false, grace = false, now?: number): Promise<GuildAccess> {
  const ts = now ?? Date.now() / 1000
  const sub = await db.getSubscriptionForGuild(guildId) as any
  let source: string | null = null
  let effective = false

  if (sub && await subscriptionIsEffective(sub as any, ts)) {
    effective = true
    source = "stripe"
  }

  if (!effective && grace) {
    const grants = await db.listActiveGuildGrants(guildId, ts)
    for (const grant of grants) {
      if (grant.grant_type === "guild" && (!grant.expires_at || grant.expires_at > ts)) {
        effective = true
        source = "manual"
        break
      }
    }
  }

  if (!effective && required) {
    throw new PremiumRequired(guildId, premiumNeededMessage(guildId))
  }

  let plan: string | null = null
  let renewal: number | null = null
  if (sub && sub.plan) plan = sub.plan
  if (sub && sub.current_period_end) renewal = sub.current_period_end

  const status = effective ? "active" : "inactive"
  const detail = effective ? null : premiumNeededMessage(guildId)

  return {
    allowed: effective,
    status,
    source: source ?? "none",
    detail,
    subscription: sub ?? null,
    plan,
    renewal,
    reason: source ?? "none",
  }
}
