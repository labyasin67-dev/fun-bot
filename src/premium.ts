import { Database } from "./database"

export const PLANS: Record<string, { label: string; price_cents: number; price_dollars: number; period_label: string }> = {
  monthly: { label: "Monthly", price_cents: 1000, price_dollars: 10, period_label: "per month" },
  yearly: { label: "Yearly", price_cents: 7000, price_dollars: 70, period_label: "per year" },
  lifetime: { label: "Lifetime", price_cents: 20000, price_dollars: 200, period_label: "one-time" },
}

export const TRIAL_DAYS = 7
export const CANCELLATION_POLICY = "7-day cancellation policy"

export class PremiumRequired extends Error {
  constructor(public guildId: number, public reason: string) {
    super(reason)
    this.name = "PremiumRequired"
  }
}

export function commandIsExempt(commandName: string): boolean {
  const exempt = ["help", "ping", "invite", "creator", "creator add", "creator list", "premium status", "report"]
  return exempt.includes(commandName)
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

export function pricingUrl(): string {
  return "/pricing"
}

export function formatRenewal(ts: number | null): string {
  if (!ts) return "—"
  return new Date(ts * 1000).toISOString()
}

export function statusLabel(access: any): string {
  if (!access || !access.allowed) return "Inactive"
  return access.plan || "Premium"
}

export function planPriceText(plan: string | null): string | null {
  if (!plan) return null
  const p = PLANS[plan]
  return p ? `A$${p.price_dollars} ${p.period_label}` : null
}

export function trialAvailable(plan: string): boolean {
  return plan === "monthly" || plan === "yearly"
}

export interface GuildAccess {
  allowed: boolean
  plan: string | null
  renewal: number | null
  reason: string
  detail: string | null
}

export async function guildAccess(db: Database, guildId: number, guildOwnerId: number, ownerIds: Set<number>): Promise<GuildAccess> {
  const ownerIdsSet = new Set([...ownerIds, guildOwnerId])
  if (ownerIdsSet.has(guildId)) {
    return { allowed: true, plan: "owner", renewal: null, reason: "owner_server", detail: "Bot owner server" }
  }
  const sub = await db.getSubscriptionForGuild(guildId)
  if (sub && sub.status === "active" && sub.current_period_end && sub.current_period_end > Date.now() / 1000) {
    return { allowed: true, plan: sub.plan, renewal: sub.current_period_end, reason: "stripe_subscription", detail: null }
  }
  const grants = await db.listActiveGuildGrants(guildId)
  for (const grant of grants) {
    if (grant.grant_type === "guild" && (!grant.expires_at || grant.expires_at > Date.now() / 1000)) {
      return { allowed: true, plan: "lifetime", renewal: grant.expires_at ?? null, reason: "manual_grant", detail: grant.note ?? null }
    }
  }
  return { allowed: false, plan: null, renewal: null, reason: "none", detail: null }
}
