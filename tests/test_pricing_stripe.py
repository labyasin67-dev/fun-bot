"""Pricing single-source-of-truth + Stripe Owner Settings + Lifetime flow."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("PREMIUM_REQUIRED", "true")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stripe_billing  # noqa: E402
from database import Database  # noqa: E402
from premium import PLANS, is_lifetime_plan, plan_price_text  # noqa: E402


class PricingTests(unittest.TestCase):
    def test_plans_are_the_new_prices(self):
        self.assertEqual(PLANS["monthly"]["price_cents"], 1000)
        self.assertEqual(PLANS["monthly"]["price_dollars"], 10)
        self.assertEqual(PLANS["yearly"]["price_cents"], 7000)
        self.assertEqual(PLANS["yearly"]["price_dollars"], 70)
        self.assertEqual(PLANS["lifetime"]["price_cents"], 20000)
        self.assertEqual(PLANS["lifetime"]["price_dollars"], 200)

    def test_modes(self):
        self.assertEqual(PLANS["monthly"]["mode"], "subscription")
        self.assertEqual(PLANS["yearly"]["mode"], "subscription")
        self.assertEqual(PLANS["lifetime"]["mode"], "payment")
        self.assertIsNone(PLANS["lifetime"]["interval"])
        self.assertTrue(is_lifetime_plan("lifetime"))
        self.assertFalse(is_lifetime_plan("monthly"))

    def test_yearly_saving_math(self):
        self.assertEqual(12 * PLANS["monthly"]["price_dollars"] - PLANS["yearly"]["price_dollars"], 50)

    def test_plan_price_text(self):
        self.assertIn("$10", plan_price_text("monthly"))
        self.assertIn("$70", plan_price_text("yearly"))
        self.assertIn("one-time", plan_price_text("lifetime"))

    def test_generate_promo_code_is_unguessable(self):
        from coupons import PROMO_CODE_ALPHABET, generate_promo_code
        self.assertGreaterEqual(len(generate_promo_code()), 12)
        codes = {generate_promo_code() for _ in range(20)}
        self.assertEqual(len(codes), 20)
        for code in codes:
            self.assertGreaterEqual(len(code), 12)
            self.assertTrue(all(ch in PROMO_CODE_ALPHABET for ch in code))
            self.assertNotIn("MEOWCHI", code)
            for lookalike in "01IOSZ":
                self.assertNotIn(lookalike, code)

    def test_archived_usd_price_ids_are_ignored(self):
        self.assertEqual(len(stripe_billing.ARCHIVED_PRICE_IDS), 3)
        for pid in stripe_billing.ARCHIVED_PRICE_IDS:
            self.assertTrue(pid.startswith("price_"))

    def test_currency_is_aud_and_trial_only_on_subscriptions(self):
        from premium import trial_available
        for key in ("monthly", "yearly", "lifetime"):
            self.assertEqual(PLANS[key]["currency"], "aud")
            self.assertTrue(PLANS[key]["lookup_key"].endswith("_aud"))
        self.assertTrue(trial_available("monthly"))
        self.assertTrue(trial_available("yearly"))
        self.assertFalse(trial_available("lifetime"))

    def test_pricing_page_is_fasthtml(self):
        import fasthtml.common as fh
        if not hasattr(fh, "to_xml") or not isinstance(fh.to_xml(fh.Div("x")), str):
            self.skipTest("FastHTML is stubbed in this runner")
        from dashboard import ui
        html = str(ui.pricing(plans=PLANS, payments_ready=True, trial_days=7, cancellation_policy="x", logged_in=True))
        for needle in ("$10", "$70", "$200", "AUD", "Start 7-day free trial", "/subscribe?plan=monthly&amp;trial=1",
                       "/subscribe?plan=yearly&amp;trial=1", "/subscribe?plan=lifetime"):
            self.assertIn(needle, html)
        self.assertNotIn("/subscribe?plan=lifetime&amp;trial=1", html)
        out = str(ui.pricing(plans=PLANS, payments_ready=True, trial_days=7, cancellation_policy="x", logged_in=False))
        self.assertIn("/login?next=", out)

    def test_pricing_heading_qa_and_redundant_text(self):
        import fasthtml.common as fh
        if not hasattr(fh, "to_xml") or not isinstance(fh.to_xml(fh.Div("x")), str):
            self.skipTest("FastHTML is stubbed in this runner")
        from dashboard import ui
        html = str(ui.pricing(plans=PLANS, payments_ready=True, trial_days=7,
                              cancellation_policy="7-day cancellation policy: cancel within 7 days for a full refund.",
                              logged_in=True, csrf_token="t"))
        # Heading rename + removed one-plan/trial line.
        self.assertIn("Pricings", html)
        self.assertNotIn("Simple pricing", html)
        self.assertNotIn("One plan per Discord server", html)
        # Redundant footer row is gone from the pricing page.
        self.assertNotIn("pc-links", html)
        self.assertNotIn("Made by Whiskey/WarRaven", html)
        # Q&A: stacked, collapsed-by-default <details> boxes, not the old 3-col grid.
        self.assertIn("How does the free trial work?", html)
        self.assertIn("How do payments work?", html)
        self.assertIn("How do I cancel? Will I get a refund?", html)
        self.assertIn("pc-faq-item", html)
        self.assertIn("<details", html)
        self.assertNotIn("<details open", html)
        # Bolding: key words stand out.
        self.assertIn("<strong>7 days free</strong>", html)
        self.assertIn("<strong>not charged</strong>", html)
        self.assertIn("<strong>pay nothing</strong>", html)
        self.assertIn("<strong>Stripe</strong>", html)
        self.assertIn("<strong>full refund</strong>", html)
        # Contact Us email submission form under the Q&A.
        self.assertIn('action="/contact"', html)
        self.assertIn('name="email"', html)
        self.assertIn('name="message"', html)
        self.assertIn('name="topic"', html)
        self.assertIn("Send message", html)
        self.assertIn('id="contact"', html)

    def test_topbar_shows_home_on_pricing(self):
        import fasthtml.common as fh
        if not hasattr(fh, "to_xml") or not isinstance(fh.to_xml(fh.Div("x")), str):
            self.skipTest("FastHTML is stubbed in this runner")
        from dashboard import ui
        on_pricing = str(ui.topbar(on_pricing=True))
        self.assertIn(">Home<", on_pricing)
        self.assertIn('href="/"', on_pricing)
        self.assertNotIn(">Pricing<", on_pricing)
        elsewhere = str(ui.topbar(on_pricing=False))
        self.assertIn(">Pricing<", elsewhere)
        self.assertIn('href="/pricing"', elsewhere)

    def test_footer_has_no_made_by_credit(self):
        import fasthtml.common as fh
        if not hasattr(fh, "to_xml") or not isinstance(fh.to_xml(fh.Div("x")), str):
            self.skipTest("FastHTML is stubbed in this runner")
        from dashboard import ui
        self.assertNotIn("Made by Whiskey/WarRaven", str(ui.footer()))

    def test_coupon_manager_is_fasthtml(self):
        import fasthtml.common as fh
        if not hasattr(fh, "to_xml") or not isinstance(fh.to_xml(fh.Div("x")), str):
            self.skipTest("FastHTML is stubbed in this runner")
        from dashboard import ui
        promos = [{"code": "MEOWCHI10", "percent_off": 10.0, "duration": "once", "max_redemptions": None, "times_redeemed": 0, "active": True}]
        html = str(ui.coupon_manager(promos=promos, csrf_token="t", default_code="7K4QX9M2PLRT33"))
        for needle in ("MEOWCHI10", "10%", "First payment", 'action="/admin/coupons"', 'name="max_redemptions"', 'name="duration"', "7K4QX9M2PLRT33"):
            self.assertIn(needle, html)

    def test_checkout_coupon_disables_promo_box(self):
        captured = {}

        class _Sess:
            url = "https://checkout.example"

        class _Stripe:
            class checkout:
                class Session:
                    @staticmethod
                    def create(**kw):
                        captured.update(kw)
                        return _Sess()

        orig = stripe_billing._stripe
        stripe_billing._stripe = lambda creds=None: _Stripe
        try:
            stripe_billing.create_checkout_session(price_id="p", plan="monthly", guild_id=1, payer_user_id=2,
                                                   success_url="s", cancel_url="c", coupon="MEOWCHI50",
                                                   promotion_code="promo_test50", trial=True)
            self.assertEqual(captured["discounts"], [{"promotion_code": "promo_test50"}])
            self.assertNotIn("allow_promotion_codes", captured)
            self.assertNotIn("coupon", str(captured.get("discounts")))
            self.assertEqual(captured["subscription_data"]["trial_period_days"], 7)
            captured.clear()
            for plan, expect_mode, expect_trial in (("monthly", "subscription", True),
                                                    ("yearly", "subscription", True),
                                                    ("lifetime", "payment", False)):
                captured.clear()
                stripe_billing.create_checkout_session(price_id="p", plan=plan, guild_id=1, payer_user_id=2,
                                                       success_url="s", cancel_url="c", trial=True)
                self.assertTrue(captured["allow_promotion_codes"], plan)
                self.assertEqual(captured["mode"], expect_mode, plan)
                self.assertNotIn("discounts", captured)
                if expect_trial:
                    self.assertEqual(captured["subscription_data"]["trial_period_days"], 7, plan)
                else:
                    self.assertNotIn("subscription_data", captured)
        finally:
            stripe_billing._stripe = orig

    def test_mask_never_reveals_full_secret(self):
        masked = stripe_billing.mask_secret("sk_live_abcdefgh1234")
        self.assertNotIn("abcdefgh", masked)
        self.assertTrue(masked.endswith("1234"))
        self.assertEqual(stripe_billing.mask_secret(""), "—")

    def test_no_old_prices_hardcoded_in_pricing_files(self):
        root = Path(__file__).resolve().parents[1]
        files = (
            "dashboard/templates/pricing.html",
            "dashboard/templates/subscribe.html",
            "dashboard/templates/cart.html",
            "dashboard/billing_routes.py",
            "dashboard/ui.py",
            "site_pages.py",
            "premium.py",
            "cogs/premium.py",
            "README.md",
        )
        for rel in files:
            text = (root / rel).read_text()
            for banned in ("($10 USD)", "($100 USD)", "Save ~17%", "US$30", "US$150",
                           "US$100", "$150", "3-year", "3 year", "bot_monthly_usd"):
                self.assertNotIn(banned, text, f"{banned} in {rel}")


class OwnerSettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = Database(self.path)
        await self.db.setup()

    async def asyncTearDown(self):
        await self.db.close()
        Path(self.path).unlink(missing_ok=True)

    async def test_owner_settings_roundtrip_and_delete(self):
        await self.db.set_owner_setting("stripe_secret_key", "sk_live_test1234")
        self.assertEqual(await self.db.get_owner_setting("stripe_secret_key"), "sk_live_test1234")
        self.assertEqual((await self.db.get_owner_settings())["stripe_secret_key"], "sk_live_test1234")
        await self.db.delete_owner_setting("stripe_secret_key")
        self.assertIsNone(await self.db.get_owner_setting("stripe_secret_key"))

    async def test_credentials_prefer_db_over_env(self):
        os.environ["STRIPE_SECRET_KEY"] = "sk_live_env_should_lose"
        try:
            await self.db.set_owner_setting("stripe_secret_key", "sk_live_db_wins")
            await self.db.set_owner_setting("stripe_webhook_secret", "whsec_db")
            creds = await stripe_billing.load_stripe_credentials(self.db)
            self.assertIsNotNone(creds)
            self.assertEqual(creds.secret_key, "sk_live_db_wins")
            self.assertEqual(creds.source, "owner_settings")
        finally:
            os.environ.pop("STRIPE_SECRET_KEY", None)

    async def test_lifetime_clears_old_period_end(self):
        await self.db.upsert_subscription(
            guild_id=1, payer_user_id=2, stripe_customer_id="cus_1",
            stripe_subscription_id="sub_1", plan="monthly", status="active",
            current_period_end=9_999_999_999.0,
        )
        await self.db.upsert_subscription(
            guild_id=1, payer_user_id=2, stripe_customer_id="cus_1",
            stripe_subscription_id="pi_lifetime", plan="lifetime", status="active",
            current_period_end=None, clear_current_period_end=True,
        )
        row = await self.db.get_subscription_for_guild(1)
        self.assertEqual(row["plan"], "lifetime")
        self.assertIsNone(row["current_period_end"])

    async def test_lifetime_checkout_event(self):
        event = {
            "type": "checkout.session.completed",
            "data": {"object": {
                "id": "cs_test",
                "customer": "cus_9",
                "payment_intent": "pi_9",
                "subscription": None,
                "metadata": {"guild_id": "42", "payer_user_id": "7", "plan": "lifetime"},
            }},
        }
        await stripe_billing.handle_stripe_event(self.db, event, prices={})
        row = await self.db.get_subscription_for_guild(42)
        self.assertIsNotNone(row)
        self.assertEqual(row["plan"], "lifetime")
        self.assertEqual(row["status"], "active")
        self.assertIsNone(row["current_period_end"])

    async def test_lifetime_refund_revokes(self):
        await self.db.upsert_subscription(
            guild_id=43, payer_user_id=7, stripe_customer_id="cus_9",
            stripe_subscription_id="pi_9", plan="lifetime", status="active",
            current_period_end=None, clear_current_period_end=True,
        )
        event = {"type": "charge.refunded", "data": {"object": {"payment_intent": "pi_9"}}}
        await stripe_billing.handle_stripe_event(self.db, event, prices={})
        row = await self.db.get_subscription_for_guild(43)
        self.assertEqual(row["status"], "canceled")


if __name__ == "__main__":
    unittest.main()
