"""Pricing, Stripe Checkout/portal, webhooks, and the owner admin panel."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import date, datetime, timezone

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from dashboard import dashboard_url
from site_pages import CONTACT_KEY, load_site_page, save_site_page
from premium import (
    CANCELLATION_POLICY,
    PLANS,
    TRIAL_DAYS,
    format_renewal,
    guild_access,
    owner_ids_from_env,
    plan_price_text,
    status_label,
    trial_available,
)
from stripe_billing import (
    OWNER_ACCOUNT_COUNTRY,
    OWNER_ACCOUNT_EMAIL,
    OWNER_ACCOUNT_ID,
    OWNER_PRICE_LIFETIME,
    OWNER_PRICE_MONTHLY,
    OWNER_PRICE_YEARLY,
    OWNER_PUBLISHABLE_KEY,
    OWNER_SECRET_KEY,
    OWNER_WEBHOOK_SECRET,
    construct_event,
    create_checkout_session,
    create_coupon as stripe_create_coupon,
    create_portal_session,
    get_coupon as stripe_get_coupon,
    get_promotion_code as stripe_get_promotion_code,
    list_coupons as stripe_list_coupons,
    ensure_stripe_prices,
    handle_stripe_event,
    is_stripe_configured,
    load_stripe_credentials,
    mask_secret,
    verify_stripe_connection,
)


log = logging.getLogger("socialize")


def _owner_ids(bot) -> set[int]:
    ids = owner_ids_from_env()
    if bot is not None:
        ids |= set(getattr(bot, "app_owner_ids", None) or set())
        if getattr(bot, "owner_ids", None):
            ids |= set(bot.owner_ids)
        if getattr(bot, "owner_id", None):
            ids.add(int(bot.owner_id))
    return ids


async def _stripe_settings_for_admin(db) -> dict:
    """Owner-safe Stripe status: masked secrets only, never the full key."""
    if db is None:
        return {"connected": False, "source": "none", "masked_secret": "—", "masked_webhook": "—",
                "account_id": "", "account_email": "", "account_country": "",
                "price_monthly": "", "price_yearly": "", "price_lifetime": "", "publishable": ""}
    creds = await load_stripe_credentials(db)
    if creds is None:
        return {"connected": False, "source": "none", "masked_secret": "—", "masked_webhook": "—",
                "account_id": "", "account_email": "", "account_country": "",
                "price_monthly": "", "price_yearly": "", "price_lifetime": "", "publishable": ""}
    return {
        "connected": True,
        "source": creds.source,  # "owner_settings" | "legacy_env"
        "masked_secret": mask_secret(creds.secret_key),
        "masked_webhook": mask_secret(creds.webhook_secret) if creds.webhook_secret else "— not set —",
        "has_webhook": bool(creds.webhook_secret),
        "account_id": creds.account_id or "",
        "account_email": creds.account_email or "",
        "account_country": creds.account_country or "",
        "price_monthly": creds.price_monthly or "",
        "price_yearly": creds.price_yearly or "",
        "price_lifetime": creds.price_lifetime or "",
        "publishable": mask_secret(creds.publishable_key) if creds.publishable_key else "",
    }


# --- Site cart ----------------------------------------------------------------
# The cart lives in the signed session: the buyer sees the order on OUR site
# (items, coupon discount, total), then pays via Stripe Checkout. One plan
# per server (the product model), so adding a plan for a server replaces any
# earlier plan for that same server. Checkout is one server at a time because
# Stripe ties a subscription to a single server (guild_id metadata).

def _cart(request: Request) -> list[dict]:
    raw = request.session.get("cart") or []
    items: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict) or str(entry.get("plan") or "") not in PLANS:
            continue
        try:
            guild_id = int(entry.get("guild_id") or 0)
        except (TypeError, ValueError):
            continue  # a malformed session cart entry must not 500 /cart
        items.append(
            {
                "plan": str(entry["plan"]),
                "guild_id": guild_id,
                "guild_name": str(entry.get("guild_name") or ""),
                "trial": bool(entry.get("trial")),
            }
        )
    return items


def _save_cart(request: Request, items: list[dict]) -> None:
    request.session["cart"] = items


def _cart_coupon(request: Request) -> dict | None:
    raw = request.session.get("cart_coupon")
    return raw if isinstance(raw, dict) and raw.get("code") else None


def _save_cart_coupon(request: Request, coupon: dict | None) -> None:
    if coupon:
        request.session["cart_coupon"] = coupon
    else:
        request.session.pop("cart_coupon", None)


def _cart_view(request: Request) -> dict:
    from coupons import cart_totals

    items = _cart(request)
    enriched = []
    for item in items:
        plan = PLANS[item["plan"]]
        enriched.append(
            {
                **item,
                "plan_label": plan["label"],
                "price_cents": int(plan["price_cents"]),
                "period_label": plan["period_label"],
                "trial_available": trial_available(item["plan"]),
            }
        )
    totals = cart_totals(enriched, _cart_coupon(request))
    return {"items": enriched, "coupon": _cart_coupon(request), "totals": totals}


async def _resolve_coupon(request: Request, bot, code: str | None) -> dict | None:
    """Validate a buyer-typed code against Stripe promotion codes (then coupons).

    The returned dict includes ``promotion_code`` (the promo_… id) when a
    customer-facing promotion code exists, so Checkout can apply it with
    discounts=[{promotion_code}] and the use limit is counted.
    """
    from coupons import normalize_coupon_code

    wanted = normalize_coupon_code(code)
    if not wanted:
        return None
    try:
        creds = await load_stripe_credentials(getattr(bot, "db", None) if bot is not None else None)
    except Exception:
        log.exception("Failed to load Stripe credentials while resolving coupon")
        creds = None
    if creds is not None:
        try:
            promo = await asyncio.to_thread(stripe_get_promotion_code, creds, wanted)
            if promo:
                return {
                    "id": promo.get("coupon_id") or wanted,
                    "code": promo.get("code") or wanted,
                    "percent_off": promo.get("percent_off"),
                    "amount_off": promo.get("amount_off"),
                    "duration": promo.get("duration"),
                    "valid": bool(promo.get("active", True)),
                    "promotion_code": promo.get("id"),
                }
        except Exception:
            log.exception("Stripe promotion-code lookup failed for coupon")
        try:
            found = await asyncio.to_thread(stripe_get_coupon, creds, wanted)
            if found:
                return found
        except Exception:
            log.exception("Stripe coupon lookup failed for coupon")
    return None


def register_billing_routes(app) -> None:
    from dashboard.routes import (
        _bot,
        _form,
        _need_login,
        render,
        _nav,
        _guild_or_redirect,
        ajax_json,
        ajax_respond,
        is_ajax,
    )
    from dashboard.auth import (
        can_manage_guild,
        current_user,
        flash,
        managed_guilds,
        require_user,
    )

    async def _is_admin(request: Request) -> bool:
        user = current_user(request)
        if not user:
            return False
        bot = _bot(request)
        try:
            uid = int(user["id"])
        except (TypeError, ValueError, KeyError):
            return False
        if uid in _owner_ids(bot):
            return True
        if bot is not None and getattr(bot, "db", None) is not None:
            try:
                return bool(await bot.db.is_admin_user(uid))
            except Exception:
                return False
        return False

    def _parse_until(raw: str | None) -> float | None:
        if not raw:
            return None
        raw = raw.strip()
        if not raw:
            return None
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            return None
        return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=timezone.utc).timestamp()

    @app.get("/pricing", response_class=HTMLResponse)
    async def pricing(request: Request):
        bot = _bot(request)
        db = getattr(bot, "db", None) if bot is not None else None
        return render(
            request,
            "pricing.html",
            plans=PLANS,
            payments_ready=await is_stripe_configured(db),
            trial_days=TRIAL_DAYS,
            cancellation_policy=CANCELLATION_POLICY,
        )

    @app.get("/billing/success", response_class=HTMLResponse)
    async def billing_success(request: Request):
        return render(
            request,
            "billing_success.html",
            cancellation_policy=CANCELLATION_POLICY,
        )

    @app.get("/billing/cancel", response_class=HTMLResponse)
    async def billing_cancel(request: Request):
        return render(request, "billing_cancel.html")

    @app.get("/cart", response_class=HTMLResponse)
    async def cart_get(request: Request):
        user = require_user(request)
        redir = _need_login(user)
        if redir:
            return redir
        view = _cart_view(request)
        return render(
            request,
            "cart.html",
            cart_items=view["items"],
            cart_coupon=view["coupon"],
            cart_totals=view["totals"],
            trial_days=TRIAL_DAYS,
            cancellation_policy=CANCELLATION_POLICY,
        )

    @app.post("/cart")
    async def cart_post(request: Request):
        user = require_user(request)
        redir = _need_login(user)
        if redir:
            return redir
        form = await _form(request)
        action = str(form.get("action") or "")
        bot = _bot(request)
        msg_kind = "ok"
        msg = ""
        if action == "add":
            plan = str(form.get("plan") or "monthly")
            if plan not in PLANS:
                plan = "monthly"
            raw = str(form.get("guild_id") or "").strip()
            if not raw.isdigit():
                msg_kind = "error"
                msg = "Pick a server."
            elif not can_manage_guild(request, int(raw)):
                msg_kind = "error"
                msg = "You need Administrator in that community."
            elif bot is None or bot.get_guild(int(raw)) is None:
                msg_kind = "error"
                msg = "The bot is not in that server yet."
            else:
                guild_id = int(raw)
                live = bot.get_guild(guild_id)
                items = [i for i in _cart(request) if i["guild_id"] != guild_id]
                items.append(
                    {
                        "plan": plan,
                        "guild_id": guild_id,
                        "guild_name": live.name if live else "",
                        "trial": str(form.get("trial") or "") in {"1", "on", "true"} and trial_available(plan),
                    }
                )
                _save_cart(request, items)
                msg = f"Added {PLANS[plan]['label']} for that server to your cart."
        elif action == "remove":
            try:
                idx = int(form.get("index") or -1)
            except ValueError:
                idx = -1
            items = _cart(request)
            if 0 <= idx < len(items):
                removed = items.pop(idx)
                _save_cart(request, items)
                msg = f"Removed {PLANS[removed['plan']]['label']} from your cart."
        elif action == "clear":
            _save_cart(request, [])
            _save_cart_coupon(request, None)
            msg = "Cart cleared."
        elif action == "coupon":
            code = str(form.get("coupon_code") or "").strip()
            coupon = await _resolve_coupon(request, bot, code)
            if coupon is None:
                msg_kind = "error"
                msg = f"Coupon code {code.upper()} is not valid. Check the code and try again."
            else:
                _save_cart_coupon(request, coupon)
                msg = f"Coupon {coupon['code']} applied."
        elif action == "remove_coupon":
            _save_cart_coupon(request, None)
            msg = "Coupon removed."
        if is_ajax(request):
            return ajax_json({"ok": msg_kind == "ok", "message": msg or "Cart updated.", "redirect": "/cart"})
        flash(request, msg_kind, msg or "Cart updated.")
        return RedirectResponse("/cart", status_code=303)

    @app.post("/cart/checkout")
    async def cart_checkout(request: Request):
        user = require_user(request)
        redir = _need_login(user)
        if redir:
            return redir
        form = await _form(request)
        try:
            idx = int(form.get("index") or 0)
        except ValueError:
            idx = 0
        items = _cart(request)
        if not (0 <= idx < len(items)):
            flash(request, "error", "That cart item is gone. Pick a server again.")
            return RedirectResponse("/cart", status_code=303)
        item = items[idx]
        plan = item["plan"]
        guild_id = item["guild_id"]
        if not can_manage_guild(request, guild_id):
            flash(request, "error", "You need Administrator in that community.")
            return RedirectResponse("/cart", status_code=303)
        bot = _bot(request)
        if bot is None or bot.get_guild(guild_id) is None:
            flash(request, "error", "The bot is not in that server yet.")
            return RedirectResponse("/cart", status_code=303)
        creds = await load_stripe_credentials(getattr(bot, "db", None) if bot is not None else None)
        if creds is None:
            flash(request, "error", "Payments are not enabled yet.")
            return RedirectResponse("/pricing", status_code=303)
        coupon = _cart_coupon(request)
        prices = getattr(bot, "stripe_prices", None) or {}
        if not prices.get(plan):
            try:
                prices = await asyncio.to_thread(ensure_stripe_prices, creds)
                bot.stripe_prices = prices
            except Exception:
                prices = {}
        price_id = prices.get(plan)
        if not price_id:
            flash(request, "error", "Stripe prices are not ready yet. Try again in a moment.")
            return RedirectResponse("/pricing", status_code=303)
        base = dashboard_url(request)
        try:
            url = await asyncio.to_thread(
                create_checkout_session,
                creds=creds,
                price_id=price_id,
                plan=plan,
                guild_id=guild_id,
                payer_user_id=int(user["id"]),
                success_url=f"{base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{base}/billing/cancel",
                coupon=(coupon or {}).get("code") or (coupon or {}).get("id") if coupon else None,
                promotion_code=(coupon or {}).get("promotion_code") if coupon else None,
                trial=bool(item["trial"]) and trial_available(plan),
            )
        except Exception:
            flash(request, "error", "Could not start Stripe Checkout. Check the Stripe configuration.")
            return RedirectResponse("/cart", status_code=303)
        return RedirectResponse(url, status_code=303)

    @app.get("/subscribe", response_class=HTMLResponse)
    async def subscribe_get(request: Request, plan: str = "monthly", trial: str = ""):
        user = require_user(request)
        redir = _need_login(user)
        if redir:
            return redir
        if plan not in PLANS:
            plan = "monthly"
        bot = _bot(request)
        if not await is_stripe_configured(getattr(bot, "db", None) if bot is not None else None):
            flash(request, "error", "Payments are not enabled yet.")
            return RedirectResponse("/pricing", status_code=303)
        bot_ids = {g.id for g in bot.guilds} if bot is not None else set()
        servers = []
        for guild in managed_guilds(request):
            gid = int(guild["id"])
            if gid not in bot_ids:
                continue
            live = bot.get_guild(gid) if bot is not None else None
            servers.append({"id": gid, "name": (live.name if live else guild["name"])})
        return render(
            request,
            "subscribe.html",
            plan=plan,
            plan_row=PLANS[plan],
            plan_label=PLANS[plan]["label"],
            price=str(PLANS[plan]["price_dollars"]),
            servers=servers,
            trial_days=TRIAL_DAYS,
            trial_available=trial_available(plan),
            trial_selected=trial_available(plan) and str(trial).lower() in {"1", "on", "true"},
            cancellation_policy=CANCELLATION_POLICY,
        )

    @app.post("/subscribe/checkout")
    async def subscribe_checkout(request: Request):
        user = require_user(request)
        redir = _need_login(user)
        if redir:
            return redir
        form = await _form(request)
        plan = str(form.get("plan") or "monthly")
        if plan not in PLANS:
            plan = "monthly"
        raw = str(form.get("guild_id") or "").strip()
        if not raw.isdigit():
            flash(request, "error", "Pick a server.")
            return RedirectResponse(f"/subscribe?plan={plan}", status_code=303)
        guild_id = int(raw)
        if not can_manage_guild(request, guild_id):
            flash(request, "error", "You need Administrator in that community.")
            return RedirectResponse(f"/subscribe?plan={plan}", status_code=303)
        bot = _bot(request)
        if bot is None or bot.get_guild(guild_id) is None:
            flash(request, "error", "The bot is not in that server yet.")
            return RedirectResponse(f"/subscribe?plan={plan}", status_code=303)
        creds = await load_stripe_credentials(getattr(bot, "db", None) if bot is not None else None)
        if creds is None:
            flash(request, "error", "Payments are not enabled yet.")
            return RedirectResponse("/pricing", status_code=303)
        # Coupon typed on our site (optional). Invalid codes stop here, before Stripe.
        coupon_code = str(form.get("coupon_code") or "").strip().upper() or None
        coupon = None
        if coupon_code:
            coupon = await _resolve_coupon(request, bot, coupon_code)
            if coupon is None:
                flash(request, "error", f"Coupon code {coupon_code} is not valid. Check the code and try again.")
                return RedirectResponse(f"/subscribe?plan={plan}", status_code=303)
        want_trial = str(form.get("trial") or "") in {"1", "on", "true"} and trial_available(plan)
        prices = getattr(bot, "stripe_prices", None) or {}
        if not prices.get(plan):
            try:
                prices = await asyncio.to_thread(ensure_stripe_prices, creds)
                bot.stripe_prices = prices
            except Exception:
                prices = {}
        price_id = prices.get(plan)
        if not price_id:
            flash(request, "error", "Stripe prices are not ready yet. Try again in a moment.")
            return RedirectResponse("/pricing", status_code=303)
        base = dashboard_url(request)
        try:
            url = await asyncio.to_thread(
                create_checkout_session,
                creds=creds,
                price_id=price_id,
                plan=plan,
                guild_id=guild_id,
                payer_user_id=int(user["id"]),
                success_url=f"{base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{base}/billing/cancel",
                coupon=(coupon or {}).get("code") or (coupon or {}).get("id") if coupon else None,
                promotion_code=(coupon or {}).get("promotion_code") if coupon else None,
                trial=want_trial,
            )
        except Exception:
            flash(request, "error", "Could not start Stripe Checkout. Check the Stripe configuration.")
            return RedirectResponse("/pricing", status_code=303)
        return RedirectResponse(url, status_code=303)

    @app.get("/servers/{guild_id}/billing", response_class=HTMLResponse)
    async def billing_get(request: Request, guild_id: int):
        redir, guild, _user = await _guild_or_redirect(request, guild_id)
        if redir:
            return redir
        assert guild
        bot = _bot(request)
        access = await guild_access(
            bot.db,
            guild.id,
            guild_owner_id=guild.owner_id,
            owner_ids=_owner_ids(bot),
        )
        sub = await bot.db.get_subscription_for_guild(guild.id)
        plan = access.plan or (sub["plan"] if sub else None)
        plan_text = plan_price_text(plan)
        if access.reason in {"manual_grant", "user_grant", "owner_server"}:
            plan_text = access.detail or "Manual grant"
        try:
            payments = await bot.db.list_payments(guild_id=guild.id, limit=50)
        except Exception:
            log.exception("Failed to list payments for guild %s", guild.id)
            payments = []
        return render(
            request,
            "billing.html",
            **_nav(guild, "billing"),
            access=access,
            status_text=status_label(access),
            plan_text=plan_text,
            renewal_text=format_renewal(access.renewal),
            plan_row=PLANS.get(plan or ""),
            is_lifetime=(plan == "lifetime"),
            payments_ready=await is_stripe_configured(getattr(bot, "db", None) if bot is not None else None),
            customer_id=(sub["stripe_customer_id"] if sub and sub["stripe_customer_id"] else None),
            payments=payments,
            cancellation_policy=CANCELLATION_POLICY,
        )

    @app.post("/servers/{guild_id}/billing/portal")
    async def billing_portal(request: Request, guild_id: int):
        redir, guild, _user = await _guild_or_redirect(request, guild_id)
        if redir:
            return redir
        assert guild
        await _form(request)
        bot = _bot(request)
        sub = await bot.db.get_subscription_for_guild(guild.id)
        creds = await load_stripe_credentials(getattr(bot, "db", None) if bot is not None else None)
        if creds is None or not sub or not sub["stripe_customer_id"]:
            flash(request, "error", "There is no Stripe customer on file for this server.")
            return RedirectResponse(f"/servers/{guild.id}/billing", status_code=303)
        base = dashboard_url(request)
        try:
            url = await asyncio.to_thread(
                create_portal_session,
                creds=creds,
                customer_id=str(sub["stripe_customer_id"]),
                return_url=f"{base}/servers/{guild.id}/billing",
            )
        except Exception:
            flash(request, "error", "Could not open the billing portal.")
            return RedirectResponse(f"/servers/{guild.id}/billing", status_code=303)
        return RedirectResponse(url, status_code=303)

    @app.post("/stripe/webhook")
    @app.post("/api/stripe/webhook")  # the URL registered in the Stripe Dashboard
    async def stripe_webhook(request: Request):
        payload = await request.body()
        signature = request.headers.get("stripe-signature", "")
        bot = _bot(request)
        if bot is None or getattr(bot, "db", None) is None:
            return JSONResponse({"error": "bot is not ready"}, status_code=503)
        creds = await load_stripe_credentials(bot.db)
        if creds is None or not creds.webhook_secret or not signature:
            return JSONResponse({"error": "invalid signature"}, status_code=400)
        try:
            event = await asyncio.to_thread(construct_event, payload, signature, creds)
        except Exception:
            log.warning("Stripe webhook signature verification failed")
            return JSONResponse({"error": "invalid signature"}, status_code=400)
        try:
            await handle_stripe_event(bot.db, event, prices=getattr(bot, "stripe_prices", None), creds=creds)
        except Exception:
            log.exception("Stripe webhook handler failed for event %s", event.get("type"))
            return JSONResponse({"error": "handler failed"}, status_code=500)
        return JSONResponse({"received": True})

    async def _is_owner(request: Request) -> bool:
        """Bot owner only (env / app owner ids) — not DB admin users."""
        user = current_user(request)
        if not user:
            return False
        try:
            uid = int(user["id"])
        except (TypeError, ValueError, KeyError):
            return False
        return uid in _owner_ids(_bot(request))

    async def _admin_or_redirect(request: Request):
        # /admin and /admin/coupons are owner-only: they expose Stripe keys,
        # payments and grants. DB admin users get /admin-settings instead, and
        # the UI hides these pages from them — the server must enforce it too.
        user = require_user(request)
        if _need_login(user):
            return _need_login(user)
        if not await _is_owner(request):
            return HTMLResponse("You don't have access to this page.", status_code=403)
        return None

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_get(request: Request):
        denied = await _admin_or_redirect(request)
        if denied:
            return denied
        bot = _bot(request)
        db = bot.db if bot is not None else None
        servers = []
        if bot is not None and db is not None:
            owners = _owner_ids(bot)
            for guild in bot.guilds:
                access = await guild_access(db, guild.id, guild_owner_id=guild.owner_id, owner_ids=owners)
                servers.append(
                    {
                        "id": guild.id,
                        "name": guild.name,
                        "access": access,
                        "status": status_label(access),
                        "renewal": format_renewal(access.renewal),
                    }
                )
            servers.sort(key=lambda r: r["name"].lower())
            grants = await db.list_premium_grants(active_only=True)
            subs = [
                s
                for s in await db.list_subscriptions()
                if s["status"] in {"active", "trialing", "past_due"}
            ]
        else:
            grants, subs = [], []
        stripe_settings = await _stripe_settings_for_admin(db)
        # Owner Portal: ALL payments (not just active subscriptions) + coupons.
        payments = []
        totals = {"count": 0, "paid_cents": 0, "refunded_cents": 0, "discount_cents": 0}
        coupons = []
        if db is not None:
            try:
                payments = await db.list_payments(limit=200)
            except Exception:
                log.warning("Owner Portal: could not list payments", exc_info=True)
                payments = []
            try:
                totals = await db.payments_totals()
            except Exception:
                log.warning("Owner Portal: could not load payment totals", exc_info=True)
        creds = await load_stripe_credentials(db) if db is not None else None
        if creds is not None:
            try:
                coupons = await asyncio.to_thread(stripe_list_coupons, creds, 50)
            except Exception:
                log.warning("Owner Portal: could not list Stripe coupons", exc_info=True)
                coupons = []
        return render(
            request,
            "admin.html",
            servers=servers,
            grants=grants,
            stripe_subs=subs,
            format_renewal=format_renewal,
            contact_body=await load_site_page(db, CONTACT_KEY),
            plans=PLANS,
            stripe_settings=stripe_settings,
            webhook_url=f"{dashboard_url(request)}/stripe/webhook",
            payments=payments,
            payment_totals=totals,
            coupons=coupons,
            cancellation_policy=CANCELLATION_POLICY,
            admin_users=await db.list_admin_users() if db is not None else [],
        )

    @app.post("/admin")
    async def admin_post(request: Request):
        denied = await _admin_or_redirect(request)
        if denied:
            return denied
        form = await _form(request)
        bot = _bot(request)
        if bot is None:
            flash(request, "error", "The bot is not ready.")
            return RedirectResponse("/admin", status_code=303)
        action = str(form.get("action") or "")
        user = current_user(request)
        granted_by = int(user["id"]) if user else None
        if action == "grant_guild":
            raw = str(form.get("guild_id") or "").strip()
            if not raw.isdigit():
                flash(request, "error", "Enter a numeric guild ID.")
            else:
                expires = _parse_until(str(form.get("until") or ""))
                note = str(form.get("note") or "").strip() or None
                await bot.db.add_premium_grant(
                    grant_type="guild",
                    guild_id=int(raw),
                    expires_at=expires,
                    note=note,
                    granted_by=granted_by,
                )
                flash(request, "ok", f"Granted Premium to guild {raw}.")
        elif action == "grant_user":
            raw = str(form.get("user_id") or "").strip()
            if not raw.isdigit():
                flash(request, "error", "Enter a numeric Discord user ID.")
            else:
                expires = _parse_until(str(form.get("until") or ""))
                note = str(form.get("note") or "").strip() or None
                await bot.db.add_premium_grant(
                    grant_type="user",
                    user_id=int(raw),
                    expires_at=expires,
                    note=note,
                    granted_by=granted_by,
                )
                flash(request, "ok", f"Granted Premium for servers owned by {raw}.")
        elif action == "revoke":
            try:
                grant_id = int(form.get("grant_id") or 0)
            except ValueError:
                grant_id = 0
            if grant_id and await bot.db.revoke_premium_grant(grant_id):
                flash(request, "ok", "Grant revoked.")
            else:
                flash(request, "error", "That grant was not found or was already revoked.")
        elif action == "save_stripe":
            # Owner Settings -> Stripe. Empty secret/webhook fields mean "keep existing".
            # Keys are stored ONLY in the DB (owner_settings), never in the repo.
            secret = str(form.get("stripe_secret_key") or "").strip()
            webhook = str(form.get("stripe_webhook_secret") or "").strip()
            publishable = str(form.get("stripe_publishable_key") or "").strip()
            price_monthly = str(form.get("stripe_price_monthly") or "").strip()
            price_yearly = str(form.get("stripe_price_yearly") or "").strip()
            price_lifetime = str(form.get("stripe_price_lifetime") or "").strip()
            errors: list[str] = []
            if secret and not (secret.startswith("sk_live_") or secret.startswith("sk_test_")):
                errors.append("Secret key must start with sk_live_ or sk_test_.")
            if webhook and not webhook.startswith("whsec_"):
                errors.append("Webhook secret must start with whsec_.")
            if publishable and not (publishable.startswith("pk_live_") or publishable.startswith("pk_test_")):
                errors.append("Publishable key must start with pk_live_ or pk_test_.")
            for label, pid in (("Monthly price", price_monthly), ("Yearly price", price_yearly), ("Lifetime price", price_lifetime)):
                if pid and not pid.startswith("price_"):
                    errors.append(f"{label} ID must start with price_.")
            if errors:
                flash(request, "error", " ".join(errors))
            else:
                if secret:
                    await bot.db.set_owner_setting(OWNER_SECRET_KEY, secret)
                if webhook:
                    await bot.db.set_owner_setting(OWNER_WEBHOOK_SECRET, webhook)
                if publishable:
                    await bot.db.set_owner_setting(OWNER_PUBLISHABLE_KEY, publishable)
                # Price IDs: empty clears the override (auto-create on next checkout).
                for key, val in ((OWNER_PRICE_MONTHLY, price_monthly), (OWNER_PRICE_YEARLY, price_yearly), (OWNER_PRICE_LIFETIME, price_lifetime)):
                    if val:
                        await bot.db.set_owner_setting(key, val)
                    else:
                        await bot.db.delete_owner_setting(key)
                bot.stripe_prices = {}  # force re-ensure with the new keys
                flash(request, "ok", "Stripe settings saved to the bot database. They survive code updates. Use Test connection to verify.")
        elif action == "test_stripe":
            creds = await load_stripe_credentials(bot.db)
            if creds is None:
                flash(request, "error", "No Stripe secret key saved yet. Paste one above and save first.")
            else:
                try:
                    info = await asyncio.to_thread(verify_stripe_connection, creds)
                except Exception as exc:
                    flash(request, "error", f"Stripe connection failed: {exc}")
                else:
                    if info.get("account_id"):
                        await bot.db.set_owner_setting(OWNER_ACCOUNT_ID, str(info["account_id"]))
                    if info.get("email"):
                        await bot.db.set_owner_setting(OWNER_ACCOUNT_EMAIL, str(info["email"]))
                    if info.get("country"):
                        await bot.db.set_owner_setting(OWNER_ACCOUNT_COUNTRY, str(info["country"]))
                    who = info.get("email") or info.get("account_id") or "your Stripe account"
                    flash(request, "ok", f"Connected to {who} ({info.get('country','')}). Charges enabled: {info.get('charges_enabled')}, payouts enabled: {info.get('payouts_enabled')}.")
        elif action == "refresh_stripe_prices":
            creds = await load_stripe_credentials(bot.db)
            if creds is None:
                flash(request, "error", "Connect Stripe first.")
            else:
                try:
                    bot.stripe_prices = await asyncio.to_thread(ensure_stripe_prices, creds)
                except Exception as exc:
                    flash(request, "error", f"Could not ensure Stripe prices: {exc}")
                else:
                    flash(request, "ok", "Stripe prices are ready (Monthly / Yearly / Lifetime).")
        elif action == "disconnect_stripe":
            for key in (OWNER_SECRET_KEY, OWNER_WEBHOOK_SECRET, OWNER_PUBLISHABLE_KEY,
                        OWNER_PRICE_MONTHLY, OWNER_PRICE_YEARLY, OWNER_PRICE_LIFETIME,
                        OWNER_ACCOUNT_ID, OWNER_ACCOUNT_EMAIL, OWNER_ACCOUNT_COUNTRY):
                await bot.db.delete_owner_setting(key)
            bot.stripe_prices = {}
            flash(request, "ok", "Stripe disconnected. Keys were deleted from the bot database. Existing subscriptions keep their Premium until they end; new checkouts are disabled until you reconnect.")
        elif action == "create_coupon":
            code = str(form.get("coupon_code") or "").strip()
            duration = str(form.get("coupon_duration") or "once").strip() or "once"
            if not code:
                flash(request, "error", "Enter a coupon code.")
            else:
                creds = await load_stripe_credentials(bot.db)
                if creds is None:
                    flash(request, "error", "Connect Stripe first.")
                else:
                    try:
                        pct_raw = str(form.get("coupon_percent") or "").strip()
                        amt_raw = str(form.get("coupon_amount") or "").strip()
                        if pct_raw:
                            await asyncio.to_thread(
                                stripe_create_coupon, creds,
                                code=code, percent_off=int(pct_raw), duration=duration,
                            )
                        elif amt_raw:
                            await asyncio.to_thread(
                                stripe_create_coupon, creds,
                                code=code, amount_off_cents=int(round(float(amt_raw) * 100)), duration=duration,
                            )
                        else:
                            flash(request, "error", "Give the coupon a percent off or an amount off.")
                            return RedirectResponse("/admin", status_code=303)
                    except Exception as exc:
                        flash(request, "error", f"Could not create coupon: {exc}")
                    else:
                        flash(request, "ok", f"Coupon {code.upper()} created in Stripe. Buyers can use it in the site cart or on Stripe's checkout page.")
        elif action == "add_admin":
            raw = str(form.get("admin_user_id") or "").strip()
            if not raw.isdigit():
                flash(request, "error", "Enter a numeric Discord user ID.")
            else:
                uid = int(raw)
                owner_ids = _owner_ids(bot)
                if uid in owner_ids:
                    flash(request, "error", "That user is already the bot owner.")
                elif await bot.db.is_admin_user(uid):
                    flash(request, "error", "That user is already an admin.")
                else:
                    granted_by = int(user["id"]) if user else None
                    ok = await bot.db.add_admin_user(uid, granted_by)
                    if ok:
                        flash(request, "ok", f"Added <@{uid}> as an admin. They can access /admin-settings.")
                    else:
                        flash(request, "error", "Could not add admin (already exists?).")
        elif action == "remove_admin":
            raw = str(form.get("admin_user_id") or "").strip()
            if not raw.isdigit():
                flash(request, "error", "Enter a numeric Discord user ID.")
            else:
                uid = int(raw)
                owner_ids = _owner_ids(bot)
                if uid in owner_ids:
                    flash(request, "error", "Cannot remove the bot owner from admins.")
                elif await bot.db.remove_admin_user(uid):
                    flash(request, "ok", f"Removed <@{uid}> from admins.")
                else:
                    flash(request, "error", "That user was not an admin.")
        return RedirectResponse("/admin", status_code=303)

    # --- shared admin settings page (owner + admins) ---

    async def _admin_settings_or_redirect(request: Request):
        user = require_user(request)
        if _need_login(user):
            return _need_login(user)
        bot = _bot(request)
        if not await _is_admin(request):
            return HTMLResponse("You don't have access to this page.", status_code=403)
        return None

    @app.get("/admin/coupons", response_class=HTMLResponse)
    async def admin_coupons_get(request: Request):
        denied = await _admin_or_redirect(request)
        if denied:
            return denied
        from stripe_billing import list_promotion_codes

        bot = _bot(request)
        creds = await load_stripe_credentials(bot.db if bot is not None else None)
        promos = await asyncio.to_thread(list_promotion_codes, creds) if creds is not None else []
        from coupons import generate_promo_code
        return render(
            request,
            "coupons.html",
            promos=promos,
            stripe_ready=creds is not None,
            default_code=generate_promo_code(),
        )

    @app.post("/admin/coupons")
    async def admin_coupons_post(request: Request):
        denied = await _admin_or_redirect(request)
        if denied:
            return denied
        from stripe_billing import create_promotion_code

        form = await _form(request)
        bot = _bot(request)
        creds = await load_stripe_credentials(bot.db if bot is not None else None)
        if creds is None:
            flash(request, "error", "Connect Stripe first.")
            return RedirectResponse("/admin/coupons", status_code=303)

        def _int(name: str) -> int | None:
            raw = str(form.get(name) or "").strip()
            return int(raw) if raw.isdigit() else None

        from coupons import generate_promo_code

        code = str(form.get("code") or "").strip() or generate_promo_code()
        try:
            promo = await asyncio.to_thread(
                create_promotion_code,
                creds,
                code=code,
                percent_off=float(str(form.get("percent_off") or "0") or 0),
                duration=str(form.get("duration") or "once"),
                duration_in_months=_int("duration_in_months"),
                max_redemptions=_int("max_redemptions"),
            )
        except Exception as exc:
            flash(request, "error", f"Could not create the code: {exc}")
        else:
            promo_code = promo.get("code") if isinstance(promo, dict) else None
            flash(request, "ok", f"Code {promo_code or code} created in Stripe.")
        return RedirectResponse("/admin/coupons", status_code=303)

    @app.get("/admin-settings", response_class=HTMLResponse)
    async def admin_settings_get(request: Request):
        denied = await _admin_settings_or_redirect(request)
        if denied:
            return denied
        bot = _bot(request)
        db = bot.db if bot is not None else None
        servers = []
        grants = []
        subs = []
        if bot is not None and db is not None:
            owners = _owner_ids(bot)
            for guild in bot.guilds:
                access = await guild_access(db, guild.id, guild_owner_id=guild.owner_id, owner_ids=owners)
                servers.append(
                    {
                        "id": guild.id,
                        "name": guild.name,
                        "access": access,
                        "status": status_label(access),
                        "renewal": format_renewal(access.renewal),
                    }
                )
            servers.sort(key=lambda r: r["name"].lower())
            grants = await db.list_premium_grants(active_only=True)
            subs = [
                s
                for s in await db.list_subscriptions()
                if s["status"] in {"active", "trialing", "past_due"}
            ]
        return render(
            request,
            "admin_settings.html",
            servers=servers,
            grants=grants,
            stripe_subs=subs,
            format_renewal=format_renewal,
            contact_body=await load_site_page(db, CONTACT_KEY),
            is_owner=bool(current_user(request) and int(current_user(request)["id"]) in _owner_ids(bot)),
        )

    @app.post("/admin-settings")
    async def admin_settings_post(request: Request):
        denied = await _admin_settings_or_redirect(request)
        if denied:
            return denied
        form = await _form(request)
        bot = _bot(request)
        if bot is None:
            flash(request, "error", "The bot is not ready.")
            return RedirectResponse("/admin-settings", status_code=303)
        action = str(form.get("action") or "")
        if action in {"grant_guild", "revoke"} and not await _is_owner(request):
            # The UI hides these buttons from non-owner admins; enforce it
            # server-side so a direct POST cannot grant/revoke Premium.
            flash(request, "error", "Only the bot owner can grant or revoke Premium.")
            return RedirectResponse("/admin-settings", status_code=303)
        if action == "save_page":
            key = str(form.get("page_key") or "").strip()
            body = str(form.get("body") or "")
            if key != CONTACT_KEY:
                flash(request, "error", "Unknown page.")
            elif not body.strip():
                flash(request, "error", "That page cannot be empty.")
            else:
                await save_site_page(bot.db, key, body[:20000])
                flash(request, "ok", "Contact Us page saved and published.")
        elif action == "grant_guild":
            raw = str(form.get("guild_id") or "").strip()
            if not raw.isdigit():
                flash(request, "error", "Enter a numeric guild ID.")
            else:
                expires = _parse_until(str(form.get("until") or ""))
                note = str(form.get("note") or "").strip() or None
                granted_by = int(current_user(request)["id"]) if current_user(request) else None
                await bot.db.add_premium_grant(
                    grant_type="guild",
                    guild_id=int(raw),
                    expires_at=expires,
                    note=note,
                    granted_by=granted_by,
                )
                flash(request, "ok", f"Granted Premium to guild {raw}.")
        elif action == "revoke":
            try:
                grant_id = int(form.get("grant_id") or 0)
            except ValueError:
                grant_id = 0
            if grant_id and await bot.db.revoke_premium_grant(grant_id):
                flash(request, "ok", "Grant revoked.")
            else:
                flash(request, "error", "That grant was not found or was already revoked.")
        return RedirectResponse("/admin-settings", status_code=303)

