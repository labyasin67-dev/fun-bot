"""Stripe Checkout, Customer Portal, price bootstrap, and webhook handling.

How the owner connects Stripe (no credentials in the site itself)
------------------------------------------------------------------
The bot owner connects *his own* Stripe account in the owner-only
Owner Admin page (/admin -> "Stripe - Owner Settings"):

1. In his own Stripe Dashboard (dashboard.stripe.com) he copies his
   Secret key (sk_live_...) and his webhook Signing secret (whsec_...).
2. He pastes them into /admin. They are stored ONLY in the bot's
   database (owner_settings table, in bot.db on the host's persistent
   disk, DATA_DIR - e.g. /var/data on Render). They survive code updates,
   redeploys and git pulls because the DB file is not part of the repo.
3. They are NEVER written to the repo, render.yaml, .env in the repo,
   logs, or templates, and are never rendered back in full - the admin
   page only ever shows a masked form (sk_live_...1234).

Because API calls use the owner's secret key, money goes to the owner's
Stripe account. The webhook secret proves webhook events really came
from Stripe for that account.

Legacy fallback: if no keys are stored in the DB yet, the old env vars
STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET are still honoured so an
existing deployment does not break overnight. The admin page flags this
as "Legacy env keys" and asks the owner to move them into Owner Settings
and then delete them from the host's env vars. New deployments should
not set those env vars at all - render.yaml no longer declares them.
"""

from __future__ import annotations

import asyncio

import logging
import os
from dataclasses import dataclass
from typing import Any

from premium import (
    COUPON_MEOWCHI100,
    COUPON_MEOWCHI100_PERCENT_OFF,
    PLANS,
    TRIAL_DAYS,
    trial_available,
)

log = logging.getLogger("socialize")

# Backwards-compatible lookup keys (single source is premium.PLANS).
LOOKUP_MONTHLY = PLANS["monthly"]["lookup_key"]
LOOKUP_YEARLY = PLANS["yearly"]["lookup_key"]
LOOKUP_LIFETIME = PLANS["lifetime"]["lookup_key"]

# Keys in the owner_settings table (database.owner_settings).
OWNER_SECRET_KEY = "stripe_secret_key"
OWNER_WEBHOOK_SECRET = "stripe_webhook_secret"
OWNER_PUBLISHABLE_KEY = "stripe_publishable_key"
OWNER_PRICE_MONTHLY = "stripe_price_monthly"
OWNER_PRICE_YEARLY = "stripe_price_yearly"
OWNER_PRICE_LIFETIME = "stripe_price_lifetime"

# Retired USD prices on Meowchi Premium. Left in Stripe (archived, not
# deleted) so any historical invoices stay intact. Never charge these again.
ARCHIVED_PRICE_IDS = frozenset({
    "price_1UhqtOHmPqOq5ldriHNPRXin",  # US$30 / month
    "price_1UhqquHmPqOq5ldr5hDK8QbQ",  # US$100 / year
    "price_1UhqwYHmPqOq5ldrsEJImSYm",  # US$150 / 3 years
})
OWNER_ACCOUNT_ID = "stripe_account_id"
OWNER_ACCOUNT_EMAIL = "stripe_account_email"
OWNER_ACCOUNT_COUNTRY = "stripe_account_country"


@dataclass
class StripeCredentials:
    """One Stripe account's credentials, loaded from DB (preferred) or env (legacy)."""

    secret_key: str
    webhook_secret: str = ""
    publishable_key: str = ""
    price_monthly: str = ""
    price_yearly: str = ""
    price_lifetime: str = ""
    account_id: str = ""
    account_email: str = ""
    account_country: str = ""
    source: str = "owner_settings"  # "owner_settings" | "legacy_env"

    @property
    def price_overrides(self) -> dict[str, str]:
        return {
            "monthly": self.price_monthly,
            "yearly": self.price_yearly,
            "lifetime": self.price_lifetime,
        }


def mask_secret(value: str | None) -> str:
    """Never reveal a full secret. 'sk_live_abc123' -> 'sk_live_...123' / '' -> '—'."""
    if not value:
        return "—"
    value = str(value).strip()
    if len(value) <= 8:
        return "••••••••"
    # Keep the prefix (sk_live_ / whsec_ / rk_...) + last 4, hide the middle.
    prefix = ""
    for cand in ("sk_live_", "sk_test_", "whsec_", "rk_live_", "rk_test_", "pk_live_", "pk_test_"):
        if value.startswith(cand):
            prefix = cand
            break
    return f"{prefix}...{value[-4:]}"


def credentials_from_env() -> StripeCredentials | None:
    """Legacy env-var credentials. Kept only so old deploys keep working."""
    secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not secret:
        return None
    return StripeCredentials(
        secret_key=secret,
        webhook_secret=os.getenv("STRIPE_WEBHOOK_SECRET", "").strip(),
        publishable_key=os.getenv("STRIPE_PUBLISHABLE_KEY", "").strip(),
        price_monthly=os.getenv("STRIPE_PRICE_MONTHLY", "").strip(),
        price_yearly=os.getenv("STRIPE_PRICE_YEARLY", "").strip(),
        price_lifetime=os.getenv("STRIPE_PRICE_LIFETIME", "").strip(),
        account_id=os.getenv("STRIPE_ACCOUNT_ID", "").strip(),
        source="legacy_env",
    )


async def load_stripe_credentials(db: Any | None) -> StripeCredentials | None:
    """DB-first credential load. DB wins; env is only a legacy fallback."""
    if db is not None:
        try:
            settings = await db.get_owner_settings()
        except Exception:
            settings = {}
        secret = (settings.get(OWNER_SECRET_KEY) or "").strip()
        if secret:
            return StripeCredentials(
                secret_key=secret,
                webhook_secret=(settings.get(OWNER_WEBHOOK_SECRET) or "").strip(),
                publishable_key=(settings.get(OWNER_PUBLISHABLE_KEY) or "").strip(),
                price_monthly=(settings.get(OWNER_PRICE_MONTHLY) or "").strip(),
                price_yearly=(settings.get(OWNER_PRICE_YEARLY) or "").strip(),
                price_lifetime=(settings.get(OWNER_PRICE_LIFETIME) or "").strip(),
                account_id=(settings.get(OWNER_ACCOUNT_ID) or "").strip(),
                account_email=(settings.get(OWNER_ACCOUNT_EMAIL) or "").strip(),
                account_country=(settings.get(OWNER_ACCOUNT_COUNTRY) or "").strip(),
                source="owner_settings",
            )
    return credentials_from_env()


async def is_stripe_configured(db: Any | None = None) -> bool:
    return (await load_stripe_credentials(db)) is not None


def stripe_configured() -> bool:
    """Sync legacy check (env only). Prefer ``await is_stripe_configured(db)``."""
    return bool(os.getenv("STRIPE_SECRET_KEY", "").strip())


def _stripe(creds: StripeCredentials | None = None):
    import stripe

    key = (creds.secret_key if creds else "") or os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not key:
        raise RuntimeError("Stripe is not connected. The bot owner must connect Stripe in Owner Admin (/admin).")
    stripe.api_key = key
    return stripe


def plan_from_price_id(price_id: str | None, prices: dict[str, str] | None = None) -> str | None:
    if not price_id:
        return None
    prices = prices or {}
    for plan_key in ("monthly", "yearly", "lifetime"):
        if price_id == prices.get(plan_key):
            return plan_key
        if price_id.endswith(PLANS[plan_key]["lookup_key"].replace("bot_", "")) or price_id.endswith(plan_key):
            # Heuristic for old hand-made prices; exact price-id match above wins.
            pass
    # Fall back to lookup-key suffix matching used by the old code.
    if price_id.endswith("monthly"):
        return "monthly"
    if price_id.endswith("yearly"):
        return "yearly"
    if price_id.endswith("lifetime"):
        return "lifetime"
    return None


def _price_id_from_subscription(sub: dict) -> str | None:
    items = (sub.get("items") or {}).get("data") or []
    if not items:
        return None
    price = items[0].get("price") or {}
    if isinstance(price, str):
        return price
    return price.get("id")


def _period_end(sub: dict) -> float | None:
    raw = sub.get("current_period_end")
    if raw:
        return float(raw)
    items = (sub.get("items") or {}).get("data") or []
    if items and items[0].get("current_period_end"):
        return float(items[0]["current_period_end"])
    return None


def _lookup_or_create_price(
    stripe: Any,
    lookup_key: str,
    *,
    unit_amount: int,
    interval: str | None,
    product_name: str,
    mode: str,
    currency: str = "aud",
) -> str:
    found = stripe.Price.list(lookup_keys=[lookup_key], active=True, limit=1)
    data = list(found.data or [])
    if data:
        return str(data[0].id)
    product = stripe.Product.create(name=product_name, metadata={"lookup_key": lookup_key})
    kwargs: dict[str, Any] = {
        "lookup_key": lookup_key,
        "unit_amount": unit_amount,
        "currency": currency,
        "product": product.id,
    }
    if mode == "subscription" and interval:
        kwargs["recurring"] = {"interval": interval}
    # Lifetime is a one-time price: no "recurring" block at all.
    price = stripe.Price.create(**kwargs)
    return str(price.id)


def ensure_stripe_prices(creds: StripeCredentials | None = None) -> dict[str, str]:
    """Return {monthly, yearly, lifetime} price ids, creating them idempotently.

    Price-ID overrides stored in Owner Settings (or legacy env) win over
    auto-created prices, so the owner can reuse prices he already made in
    his Stripe Dashboard.
    """
    creds = creds or credentials_from_env()
    if creds is None:
        raise RuntimeError("Stripe is not connected.")
    overrides = creds.price_overrides
    stripe = _stripe(creds)
    out: dict[str, str] = {}
    for plan_key, plan in PLANS.items():
        # The Stripe price tagged with this plan's lookup key (created to
        # match PLANS) wins, so stale overrides pointing at old prices are
        # ignored once the current price exists in Stripe.
        found = stripe.Price.list(lookup_keys=[plan["lookup_key"]], active=True, limit=1)
        found_data = list(found.data or [])
        if found_data:
            out[plan_key] = str(found_data[0].id)
            continue
        override = (overrides.get(plan_key) or "").strip()
        if override and override not in ARCHIVED_PRICE_IDS:
            out[plan_key] = override
            continue
        out[plan_key] = _lookup_or_create_price(
            stripe,
            plan["lookup_key"],
            unit_amount=int(plan["price_cents"]),
            interval=plan.get("interval"),
            product_name=str(plan["product_name"]),
            mode=str(plan["mode"]),
            currency=str(plan.get("currency") or "aud"),
        )
    return out


async def ensure_stripe_prices_for_db(db: Any) -> dict[str, str]:
    """Load DB credentials, then (in a thread) ensure prices. Returns price ids."""

    creds = await load_stripe_credentials(db)
    if creds is None:
        raise RuntimeError("Stripe is not connected.")
    return await asyncio.to_thread(ensure_stripe_prices, creds)


def verify_stripe_connection(creds: StripeCredentials) -> dict[str, Any]:
    """Call Stripe Account.retrieve to prove the key works. Returns account info.

    This is what the /admin "Test connection" button uses. It never returns
    the secret key - only the account id / email / country / capabilities.
    """
    stripe = _stripe(creds)
    acct = stripe.Account.retrieve()
    data = acct.to_dict() if hasattr(acct, "to_dict") else dict(acct)
    return {
        "account_id": str(data.get("id") or ""),
        "email": str(data.get("email") or ""),
        "country": str(data.get("country") or ""),
        "charges_enabled": bool(data.get("charges_enabled")),
        "payouts_enabled": bool(data.get("payouts_enabled")),
    }


def create_checkout_session(
    *,
    creds: StripeCredentials | None = None,
    price_id: str,
    plan: str,
    guild_id: int,
    payer_user_id: int,
    success_url: str,
    cancel_url: str,
    coupon: str | None = None,
    promotion_code: str | None = None,
    trial: bool = False,
) -> str:
    """Create a Checkout Session. Monthly/Yearly = subscription, Lifetime = one-time payment.

    coupon: customer-facing code already validated (see
        billing_routes._resolve_coupon). If a matching promotion code exists,
        it is pre-applied as discounts=[{promotion_code}] so use limits count.
        Stripe forbids combining discounts with allow_promotion_codes, so the
        promo-code box is only shown when nothing was pre-applied.
    trial: start Monthly/Yearly with a TRIAL_DAYS free trial. Lifetime never
        gets a trial (one-time payment), even if trial=True is passed.
    """
    plan_row = PLANS.get(str(plan or "").lower())
    if plan_row is None:
        raise ValueError(f"Unknown plan: {plan!r}")
    stripe = _stripe(creds)
    metadata = {
        "guild_id": str(guild_id),
        "payer_user_id": str(payer_user_id),
        "plan": str(plan_row["key"]),
    }
    if coupon:
        metadata["coupon_code"] = str(coupon).upper()
    kwargs: dict[str, Any] = {
        "mode": str(plan_row["mode"]),
        "line_items": [{"price": price_id, "quantity": 1}],
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(guild_id),
        "metadata": metadata,
    }
    # Stripe rejects discounts + allow_promotion_codes in the same session.
    # Pre-apply a promotion code (so max_redemptions counts) when the buyer
    # already entered one on our site; otherwise leave the Checkout promo box on.
    if promotion_code:
        kwargs["discounts"] = [{"promotion_code": str(promotion_code)}]
    elif coupon:
        kwargs["discounts"] = [{"coupon": str(coupon).upper()}]
    else:
        kwargs["allow_promotion_codes"] = True
    if plan_row["mode"] == "subscription":
        sub_data: dict[str, Any] = {"metadata": metadata}
        if trial and trial_available(plan_row["key"]):
            sub_data["trial_period_days"] = TRIAL_DAYS
            metadata["trial"] = "1"
        kwargs["subscription_data"] = sub_data
    else:
        kwargs["payment_intent_data"] = {"metadata": metadata}
    session = stripe.checkout.Session.create(**kwargs)
    url = session.url
    if not url:
        raise RuntimeError("Stripe did not return a checkout URL")
    return str(url)


# --- Coupons (live in Stripe) -------------------------------------------------
# The site cart validates a buyer-typed code via get_coupon; the owner creates
# coupons from /admin via create_coupon. MEOWCHI100 (100% off, once) is the
# house coupon: ensure_meowchi100_coupon creates it on first use so the first
# buyer never hits "invalid code".

def _coupon_row(coupon: Any) -> dict:
    if hasattr(coupon, "to_dict"):
        coupon = coupon.to_dict()
    coupon = dict(coupon or {})
    return {
        "id": str(coupon.get("id") or ""),
        "code": str(coupon.get("id") or "").upper(),
        "percent_off": coupon.get("percent_off"),
        "amount_off": coupon.get("amount_off"),
        "duration": str(coupon.get("duration") or "once"),
        "valid": bool(coupon.get("valid", True)),
    }


def get_coupon(creds: StripeCredentials | None, code: str) -> dict | None:
    """Fetch one Stripe coupon by code. Returns None when it does not exist."""
    from coupons import normalize_coupon_code

    wanted = normalize_coupon_code(code)
    if not wanted:
        return None
    stripe = _stripe(creds)
    try:
        row = _coupon_row(stripe.Coupon.retrieve(wanted))
    except Exception:
        return None
    if row.get("valid") is False:
        return None
    return row


def get_promotion_code(creds: StripeCredentials | None, code: str) -> dict | None:
    """Look up a customer-facing promotion code and its coupon terms."""
    from coupons import normalize_coupon_code

    wanted = normalize_coupon_code(code)
    if not wanted:
        return None
    stripe = _stripe(creds)
    try:
        page = stripe.PromotionCode.list(code=wanted, active=True, limit=1)
        data = list(page.data or [])
        if not data:
            return None
        # Expand coupon terms so the cart can show the discount.
        promo = data[0]
        promotion = promo.get("promotion") if not hasattr(promo, "to_dict") else (promo.to_dict().get("promotion") or {})
        if hasattr(promo, "to_dict"):
            promotion = promo.to_dict().get("promotion") or {}
        coupon_id = promotion.get("coupon") if isinstance(promotion, dict) else None
        coupons = {}
        if coupon_id:
            try:
                coupon_row = _coupon_row(stripe.Coupon.retrieve(str(coupon_id)))
            except Exception:
                log.warning("Could not retrieve coupon %s for promotion code %s", coupon_id, wanted, exc_info=True)
                return None
            if coupon_row.get("valid") is False:
                return None
            coupons[str(coupon_id)] = coupon_row
        return _promo_row(promo, coupons)
    except Exception:
        log.exception("Could not look up promotion code %s", wanted)
        return None


def list_coupons(creds: StripeCredentials | None, limit: int = 50) -> list[dict]:
    stripe = _stripe(creds)
    try:
        page = stripe.Coupon.list(limit=int(limit))
        items = page.data if hasattr(page, "data") else page
        return [_coupon_row(c) for c in (items or [])]
    except Exception:
        return []


def create_coupon(
    creds: StripeCredentials | None,
    *,
    code: str,
    percent_off: int | None = None,
    amount_off_cents: int | None = None,
    duration: str = "once",
) -> dict:
    from coupons import normalize_coupon_code

    wanted = normalize_coupon_code(code)
    if not wanted:
        raise ValueError("Coupon code is required.")
    if percent_off is None and amount_off_cents is None:
        raise ValueError("Give the coupon a percent off or an amount off.")
    if percent_off is not None:
        try:
            _pct = float(percent_off)
        except (TypeError, ValueError):
            raise ValueError("Percent off must be a number.") from None
        if not 1 <= _pct <= 100:
            raise ValueError("Percent off must be between 1 and 100.")
    if amount_off_cents is not None and int(amount_off_cents) <= 0:
        raise ValueError("Amount off must be greater than zero.")
    if duration not in {"once", "repeating", "forever"}:
        raise ValueError("Duration must be once, repeating or forever.")
    stripe = _stripe(creds)
    kwargs: dict[str, Any] = {"id": wanted, "duration": duration or "once"}
    if percent_off is not None:
        kwargs["percent_off"] = int(percent_off)
    else:
        kwargs["amount_off"] = int(amount_off_cents or 0)
        kwargs["currency"] = str(PLANS["monthly"].get("currency") or "aud")
    return _coupon_row(stripe.Coupon.create(**kwargs))


def ensure_meowchi100_coupon(creds: StripeCredentials | None) -> dict:
    """Return MEOWCHI100, creating it in Stripe if it does not exist yet."""
    found = get_coupon(creds, COUPON_MEOWCHI100)
    if found is not None:
        return found
    return create_coupon(
        creds,
        code=COUPON_MEOWCHI100,
        percent_off=COUPON_MEOWCHI100_PERCENT_OFF,
        duration="once",
    )


def create_portal_session(
    *,
    creds: StripeCredentials | None = None,
    customer_id: str,
    return_url: str,
) -> str:
    stripe = _stripe(creds)
    session = stripe.billing_portal.Session.create(customer=customer_id, return_url=return_url)
    if not session.url:
        raise RuntimeError("Stripe did not return a portal URL")
    return str(session.url)


def construct_event(payload: bytes, signature: str, creds: StripeCredentials | None = None) -> dict:
    import stripe as stripe_mod

    secret = ""
    if creds is not None:
        secret = (creds.webhook_secret or "").strip()
    if not secret:
        secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise ValueError("webhook secret missing - connect Stripe in Owner Admin (/admin) and paste the webhook signing secret")
    event = stripe_mod.Webhook.construct_event(payload, signature, secret)
    if hasattr(event, "to_dict"):
        return event.to_dict()
    return dict(event)


def _plan_for_sub(sub: dict, prices: dict[str, str] | None) -> str | None:
    price_id = _price_id_from_subscription(sub)
    plan = plan_from_price_id(price_id, prices)
    if plan:
        return plan
    interval = None
    items = (sub.get("items") or {}).get("data") or []
    if items:
        rec = (items[0].get("price") or {}).get("recurring") or {}
        interval = rec.get("interval")
    if interval == "year":
        return "yearly"
    if interval == "month":
        return "monthly"
    return None


async def apply_subscription_payload(db: Any, sub: dict, *, prices: dict[str, str] | None = None, default_guild_id: int | None = None, default_payer: int | None = None) -> None:
    metadata = sub.get("metadata") or {}
    guild_raw = metadata.get("guild_id") or default_guild_id
    payer_raw = metadata.get("payer_user_id") or default_payer
    if guild_raw is None:
        existing = await db.get_subscription_by_stripe_id(str(sub.get("id") or "")) if sub.get("id") else None
        if existing is not None:
            guild_raw = existing["guild_id"]
            payer_raw = payer_raw or existing["payer_user_id"]
    if guild_raw is None:
        log.warning("Stripe subscription %s has no guild_id metadata", sub.get("id"))
        return
    await db.upsert_subscription(
        guild_id=int(guild_raw),
        payer_user_id=int(payer_raw) if payer_raw else None,
        stripe_customer_id=str(sub["customer"]) if sub.get("customer") else None,
        stripe_subscription_id=str(sub["id"]) if sub.get("id") else None,
        plan=_plan_for_sub(sub, prices),
        status=str(sub.get("status") or "unknown"),
        current_period_end=_period_end(sub),
    )


async def handle_stripe_event(db: Any, event: dict, *, prices: dict[str, str] | None = None, creds: StripeCredentials | None = None) -> None:
    etype = event.get("type") or ""
    obj = (event.get("data") or {}).get("object") or {}
    if etype == "checkout.session.completed":
        metadata = obj.get("metadata") or {}
        guild_id = metadata.get("guild_id") or obj.get("client_reference_id")
        payer = metadata.get("payer_user_id")
        plan = (metadata.get("plan") or "").strip().lower() or None
        sub_id = obj.get("subscription")
        customer = obj.get("customer")
        payment_intent = obj.get("payment_intent")
        if isinstance(payment_intent, dict):
            payment_intent = payment_intent.get("id")
        if sub_id:
            stripe = _stripe(creds)
            sub = stripe.Subscription.retrieve(sub_id, expand=["items.data.price"])
            payload = sub.to_dict() if hasattr(sub, "to_dict") else dict(sub)
            await apply_subscription_payload(
                db,
                payload,
                prices=prices,
                default_guild_id=int(guild_id) if guild_id else None,
                default_payer=int(payer) if payer else None,
            )
        elif guild_id:
            # One-time payment (Lifetime): there is no subscription object.
            # Store it as a subscription row with plan=lifetime, status=active
            # and NO period end (None = never expires). The payment_intent id
            # is kept in stripe_subscription_id so a later refund can find it.
            await db.upsert_subscription(
                guild_id=int(guild_id),
                payer_user_id=int(payer) if payer else None,
                stripe_customer_id=str(customer) if customer else None,
                stripe_subscription_id=str(payment_intent) if payment_intent else f"checkout_{obj.get('id')}",
                plan=plan or "lifetime",
                status="active",
                current_period_end=None,
                clear_current_period_end=True,
            )
        # Payments ledger (Owner Portal: ALL payments, not just active subs).
        # The coupon code comes from checkout metadata (site cart / subscribe
        # page) or from the session discounts; discount = what Stripe took off.
        if guild_id:
            record = getattr(db, "record_payment", None)
            if callable(record):
                try:
                    coupon_code = (metadata.get("coupon_code") or "").upper() or None
                    if not coupon_code:
                        for disc in obj.get("discounts") or []:
                            cand = (disc or {}).get("coupon") or {}
                            if isinstance(cand, dict) and cand.get("id"):
                                coupon_code = str(cand["id"]).upper()
                                break
                    details = obj.get("total_details") or {}
                    await record(
                        guild_id=int(guild_id),
                        plan=plan or None,
                        status="paid",
                        amount_cents=obj.get("amount_total"),
                        currency=str(obj.get("currency") or "aud"),
                        amount_discount_cents=details.get("amount_discount") or 0,
                        coupon_code=coupon_code,
                        stripe_customer_id=str(customer) if customer else None,
                        stripe_payment_intent_id=str(payment_intent) if payment_intent else None,
                    )
                except Exception:
                    pass
            # "You're subscribed" email. Best-effort: never fails a checkout.
            try:
                from billing_email import send_subscribed_email

                details = obj.get("customer_details") or {}
                await asyncio.to_thread(
                    send_subscribed_email,
                    to_email=str(details.get("email") or ""),
                    plan=plan or "monthly",
                    guild_id=int(guild_id),
                    trial=str(metadata.get("trial") or "") == "1",
                )
            except Exception:
                pass
        return
    if etype in {"customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"}:
        if etype == "customer.subscription.deleted" and not obj.get("status"):
            obj = dict(obj)
            obj["status"] = "canceled"
        await apply_subscription_payload(db, obj, prices=prices)
        return
    if etype == "invoice.paid":
        # Renewal invoice: record the payment in the ledger.
        sub_id = obj.get("subscription")
        existing = None
        if sub_id:
            existing = await db.get_subscription_by_stripe_id(str(sub_id))
        record = getattr(db, "record_payment", None)
        if callable(record):
            try:
                await record(
                    guild_id=int(existing["guild_id"]) if existing is not None else None,
                    plan=str(existing["plan"]) if existing is not None else None,
                    status="paid",
                    amount_cents=obj.get("amount_paid"),
                    currency=str(obj.get("currency") or "aud"),
                    amount_discount_cents=(obj.get("total_discount_amounts") or [{}])[0].get("amount") if obj.get("total_discount_amounts") else 0,
                    stripe_customer_id=str(obj.get("customer")) if obj.get("customer") else None,
                    stripe_payment_intent_id=str(obj.get("payment_intent")) if obj.get("payment_intent") else None,
                )
            except Exception:
                pass
        return
    if etype == "invoice.payment_failed":
        sub_id = obj.get("subscription")
        if not sub_id:
            return
        record = getattr(db, "record_payment", None)
        if callable(record):
            try:
                existing0 = await db.get_subscription_by_stripe_id(str(sub_id))
                await record(
                    guild_id=int(existing0["guild_id"]) if existing0 is not None else None,
                    plan=str(existing0["plan"]) if existing0 is not None else None,
                    status="failed",
                    amount_cents=obj.get("amount_due"),
                    currency=str(obj.get("currency") or "aud"),
                    stripe_customer_id=str(obj.get("customer")) if obj.get("customer") else None,
                )
            except Exception:
                pass
        existing = await db.get_subscription_by_stripe_id(str(sub_id))
        if existing is not None:
            await db.upsert_subscription(
                guild_id=int(existing["guild_id"]),
                payer_user_id=int(existing["payer_user_id"]) if existing["payer_user_id"] else None,
                stripe_customer_id=existing["stripe_customer_id"],
                stripe_subscription_id=str(sub_id),
                plan=existing["plan"],
                status="past_due",
                current_period_end=existing["current_period_end"],
            )
        return
    if etype == "charge.dispute.closed":
        # A dispute closing does NOT mean the merchant lost: this event also
        # fires when the merchant wins. Only revoke Lifetime on a positively
        # established loss; a won / unexpanded dispute must never cancel it.
        dispute = obj.get("dispute")
        if not (isinstance(dispute, dict) and dispute.get("status") in {"lost", "charge_refunded"}):
            log.info("Ignoring closed dispute with outcome %r (not a loss); Lifetime kept",
                     dispute.get("status") if isinstance(dispute, dict) else dispute)
            return
    if etype in {"charge.refunded", "charge.dispute.closed"}:
        # A refunded / lost-dispute Lifetime payment revokes Lifetime.
        payment_intent = obj.get("payment_intent")
        if isinstance(payment_intent, dict):
            payment_intent = payment_intent.get("id")
        if payment_intent:
            record = getattr(db, "record_payment", None)
            if callable(record):
                try:
                    await record(
                        stripe_payment_intent_id=str(payment_intent),
                        status="refunded",
                        amount_cents=obj.get("amount_refunded"),
                        currency=str(obj.get("currency") or "aud"),
                    )
                except Exception:
                    log.warning("Could not record refunded payment for intent %s", payment_intent, exc_info=True)
            existing = await db.get_subscription_by_stripe_id(str(payment_intent))
            if existing is not None and str(existing["plan"] or "") == "lifetime":
                await db.upsert_subscription(
                    guild_id=int(existing["guild_id"]),
                    payer_user_id=int(existing["payer_user_id"]) if existing["payer_user_id"] else None,
                    stripe_customer_id=existing["stripe_customer_id"],
                    stripe_subscription_id=str(payment_intent),
                    plan="lifetime",
                    status="canceled",
                    current_period_end=None,
                    clear_current_period_end=True,
                )
        return


# --- Promotion codes (customer-facing codes on top of coupons) ---------------

def _promo_row(promo: Any, coupons: dict[str, dict] | None = None) -> dict:
    if hasattr(promo, "to_dict"):
        promo = promo.to_dict()
    promo = dict(promo or {})
    promotion = promo.get("promotion") or {}
    coupon = promotion.get("coupon") or promo.get("coupon")
    if isinstance(coupon, dict):
        coupon_row = _coupon_row(coupon)
    else:
        coupon_row = (coupons or {}).get(str(coupon or "")) or {"id": str(coupon or "")}
    return {
        "id": str(promo.get("id") or ""),
        "code": str(promo.get("code") or ""),
        "active": bool(promo.get("active", True)),
        "coupon_id": coupon_row.get("id", ""),
        "percent_off": coupon_row.get("percent_off"),
        "amount_off": coupon_row.get("amount_off"),
        "duration": coupon_row.get("duration", ""),
        "duration_in_months": coupon_row.get("duration_in_months"),
        "max_redemptions": promo.get("max_redemptions"),
        "times_redeemed": int(promo.get("times_redeemed") or 0),
    }


def list_promotion_codes(creds: StripeCredentials | None, limit: int = 100) -> list[dict]:
    """Every promotion code in Stripe with its coupon terms, newest first."""
    stripe = _stripe(creds)
    try:
        coupons: dict[str, dict] = {}
        for c in (stripe.Coupon.list(limit=100).data or []):
            row = _coupon_row(c)
            raw = c.to_dict() if hasattr(c, "to_dict") else dict(c)
            row["duration_in_months"] = raw.get("duration_in_months")
            coupons[row["id"]] = row
        page = stripe.PromotionCode.list(limit=int(limit))
        return [_promo_row(p, coupons) for p in (page.data or [])]
    except Exception:
        log.exception("Could not list Stripe promotion codes")
        return []


def create_promotion_code(
    creds: StripeCredentials | None,
    *,
    code: str,
    percent_off: float,
    duration: str = "once",
    duration_in_months: int | None = None,
    max_redemptions: int | None = None,
) -> dict:
    """Create a percent-off coupon (id = code) plus a customer-facing promo code."""
    from coupons import normalize_coupon_code

    from coupons import generate_promo_code

    wanted = normalize_coupon_code(code) or generate_promo_code()
    if not wanted:
        raise ValueError("Enter a code.")
    if not wanted.replace("-", "").isalnum():
        raise ValueError("Codes can only use letters, numbers and dashes.")
    pct = float(percent_off)
    if not 0 < pct <= 100:
        raise ValueError("Percent off must be between 1 and 100.")
    if duration not in {"once", "repeating", "forever"}:
        raise ValueError("Duration must be once, repeating or forever.")
    stripe = _stripe(creds)
    coupon_kwargs: dict[str, Any] = {"id": wanted, "name": f"{pct:g}% off", "percent_off": pct, "duration": duration}
    if duration == "repeating":
        if not duration_in_months or int(duration_in_months) < 1:
            raise ValueError("Repeating coupons need a number of months.")
        coupon_kwargs["duration_in_months"] = int(duration_in_months)
    try:
        coupon = stripe.Coupon.retrieve(wanted)
        # A retrieved coupon is only reusable when its terms match what
        # was requested; otherwise the admin UI would report success
        # while buyers get the OLD discount.
        existing = _coupon_row(coupon)
        if (
            float(existing.get("percent_off") or 0) != float(pct)
            or str(existing.get("duration") or "") != duration
            or int(existing.get("duration_in_months") or 0) != int(coupon_kwargs.get("duration_in_months") or 0)
        ):
            raise ValueError(
                f"A coupon with code {wanted} already exists with different terms. "
                "Use a different code or delete the existing coupon first."
            )
    except ValueError:
        raise
    except Exception:
        coupon = stripe.Coupon.create(**coupon_kwargs)
    promo_kwargs: dict[str, Any] = {"code": wanted, "promotion": {"type": "coupon", "coupon": str(coupon.id)}}
    if max_redemptions:
        promo_kwargs["max_redemptions"] = int(max_redemptions)
    promo = stripe.PromotionCode.create(**promo_kwargs)
    return _promo_row(promo, {str(coupon.id): {**_coupon_row(coupon), "duration_in_months": coupon_kwargs.get("duration_in_months")}})
