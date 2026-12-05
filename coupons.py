"""Coupon handling for the site cart and Stripe Checkout.

Coupons live in Stripe (Product catalogue -> Coupons). Stripe Checkout reads
them automatically once ``allow_promotion_codes`` is set on the session, so a
buyer can also type any Stripe coupon on Stripe's own checkout page.

The site cart applies the same coupons *before* Stripe, so the buyer sees the
discounted total on our site first. All maths here is pure (no Stripe calls),
so it is unit-testable without a Stripe key.

``MEOWCHI100`` is the house coupon: 100% off, once. If it does not exist in
Stripe yet, ``stripe_billing.ensure_meowchi100_coupon`` creates it.
"""

from __future__ import annotations

import secrets

from premium import COUPON_MEOWCHI100, COUPON_MEOWCHI100_PERCENT_OFF


# Uppercase letters + digits, no lookalikes (0/O, 1/I, S/Z).
PROMO_CODE_ALPHABET = "ABCDEFGHJKLMNPQRTUVWXY23456789"
PROMO_CODE_LENGTH = 14


def generate_promo_code(length: int = PROMO_CODE_LENGTH) -> str:
    """Random unguessable customer-facing code, e.g. 7K4QX9M2PLRT style."""
    n = max(12, int(length or PROMO_CODE_LENGTH))
    return "".join(secrets.choice(PROMO_CODE_ALPHABET) for _ in range(n))


def normalize_coupon_code(code: str | None) -> str:
    """Upper-case, trimmed coupon code (Stripe coupon codes are case-sensitive, ours are not)."""
    return str(code or "").strip().upper()


def coupon_discount_cents(total_cents: int, coupon: dict | None) -> int:
    """Discount in cents for a Stripe-shaped coupon dict.

    Supports ``percent_off`` (e.g. MEOWCHI100 -> 100) and ``amount_off``.
    Never discounts more than the total.
    """
    if not coupon or total_cents <= 0:
        return 0
    if coupon.get("valid", True) is False:
        return 0
    percent = coupon.get("percent_off")
    if percent is not None:
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            pct = 0.0
        return max(0, min(int(total_cents), round(total_cents * pct / 100.0)))
    amount = coupon.get("amount_off")
    if amount is not None:
        try:
            off = int(amount)
        except (TypeError, ValueError):
            off = 0
        return max(0, min(int(total_cents), off))
    return 0


def coupon_from_stripe(coupon: dict | None) -> dict | None:
    """Normalise a Stripe Coupon object (dict) to the shape the cart uses."""
    if not coupon:
        return None
    return {
        "id": str(coupon.get("id") or ""),
        "code": normalize_coupon_code(coupon.get("id") or coupon.get("name")),
        "percent_off": coupon.get("percent_off"),
        "amount_off": coupon.get("amount_off"),
        "duration": coupon.get("duration"),
        "valid": bool(coupon.get("valid", True)),
    }


def meowchi100_coupon() -> dict:
    """The house 100%-off coupon, in cart shape (used when Stripe is unreachable)."""
    return {
        "id": COUPON_MEOWCHI100,
        "code": COUPON_MEOWCHI100,
        "percent_off": COUPON_MEOWCHI100_PERCENT_OFF,
        "amount_off": None,
        "duration": "once",
        "valid": True,
    }


def cart_totals(items: list[dict], coupon: dict | None = None) -> dict:
    """Totals for a cart: items are ``{plan, price_cents, quantity}``.

    Returns ``{subtotal_cents, discount_cents, total_cents, coupon_code}``.
    A 100% coupon makes the total 0 -- the cart still goes through Stripe
    Checkout (Stripe applies the coupon), it is never silently free on our side.
    """
    subtotal = sum(int(i.get("price_cents") or 0) * int(i.get("quantity") or 1) for i in items)
    discount = coupon_discount_cents(subtotal, coupon) if coupon else 0
    return {
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "total_cents": max(0, subtotal - discount),
        "coupon_code": (coupon or {}).get("code") or "",
    }


def format_cents(cents: int) -> str:
    return f"${int(cents) / 100:.2f}"
