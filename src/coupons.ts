export const HOUSE_100_COUPON = "MEOWCHI100"
export const PROMO_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
export const PROMO_CODE_LENGTH = 8

export function generatePromoCode(): string {
  let code = ""
  for (let i = 0; i < PROMO_CODE_LENGTH; i++) code += PROMO_CODE_ALPHABET[Math.floor(Math.random() * PROMO_CODE_ALPHABET.length)]
  return code
}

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

export function couponFromStripe(coupon: any): { code: string; percent?: number; amount_cents?: number } {
  return {
    code: coupon.id,
    ...(coupon.percent_off !== undefined ? { percent: coupon.percent_off } : {}),
    ...(coupon.amount_off !== undefined ? { amount_cents: coupon.amount_off } : {}),
  }
}

export function meowchi100Coupon(): { code: string; percent: number } {
  return { code: HOUSE_100_COUPON, percent: 100 }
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

export const PRICES: Record<string, number> = { monthly: 1000, yearly: 7000, lifetime: 20000 }

export function cartTotals(items: CartItem[], coupon: CartCoupon | null): CartTotals {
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

export function formatCents(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`
}
