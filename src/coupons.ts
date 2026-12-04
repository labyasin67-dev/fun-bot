export const HOUSE_100_COUPON = "MEOWCHI100"

export function normalizeCouponCode(code: string | null): string | null {
  if (!code) return null
  return code.trim().toUpperCase() || null
}

export function couponDiscountCents(code: string | null): { code: string; percent: number | null; amount_cents: number | null } {
  const normalized = normalizeCouponCode(code)
  if (!normalized) return { code: "", percent: null, amount_cents: null }
  if (normalized === HOUSE_100_COUPON) return { code: HOUSE_100_COUPON, percent: 100, amount_cents: null }
  return { code: normalized, percent: null, amount_cents: null }
}

export interface CartItem {
  plan: string
  guild_id: number
  guild_name: string
  trial: boolean
}

export interface CartCoupon {
  code: string
  percent?: number
  amount_off?: number
  promotion_code?: string
}

export interface CartTotals {
  subtotal_cents: number
  discount_cents: number
  total_cents: number
}

export function cartTotals(items: CartItem[], coupon: CartCoupon | null): CartTotals {
  const PRICES: Record<string, number> = { monthly: 1000, yearly: 7000, lifetime: 20000 }
  let subtotal = 0
  for (const item of items) subtotal += PRICES[item.plan] || 0
  let discount = 0
  if (coupon) {
    if (coupon.percent === 100) discount = subtotal
    else if (coupon.percent) discount = Math.floor(subtotal * (coupon.percent / 100))
    else if (coupon.amount_off) discount = Math.min(subtotal, coupon.amount_off)
  }
  return { subtotal_cents: subtotal, discount_cents: discount, total_cents: Math.max(0, subtotal - discount) }
}

export function generatePromoCode(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
  let code = ""
  for (let i = 0; i < 8; i++) code += chars[Math.floor(Math.random() * chars.length)]
  return code
}
