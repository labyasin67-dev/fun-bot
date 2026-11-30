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
        self.assertEqual(PLANS["monthly"]["price_cents"], 3000)
        self.assertEqual(PLANS["monthly"]["price_dollars"], 30)
        self.assertEqual(PLANS["yearly"]["price_cents"], 10000)
        self.assertEqual(PLANS["yearly"]["price_dollars"], 100)
        self.assertEqual(PLANS["lifetime"]["price_cents"], 15000)
        self.assertEqual(PLANS["lifetime"]["price_dollars"], 150)

    def test_modes(self):
        self.assertEqual(PLANS["monthly"]["mode"], "subscription")
        self.assertEqual(PLANS["yearly"]["mode"], "subscription")
        self.assertEqual(PLANS["lifetime"]["mode"], "payment")
        self.assertIsNone(PLANS["lifetime"]["interval"])
        self.assertTrue(is_lifetime_plan("lifetime"))
        self.assertFalse(is_lifetime_plan("monthly"))

    def test_yearly_saving_math(self):
        self.assertEqual(12 * PLANS["monthly"]["price_dollars"] - PLANS["yearly"]["price_dollars"], 260)

    def test_plan_price_text(self):
        self.assertIn("$30", plan_price_text("monthly"))
        self.assertIn("$100", plan_price_text("yearly"))
        self.assertIn("one-time", plan_price_text("lifetime"))

    def test_mask_never_reveals_full_secret(self):
        masked = stripe_billing.mask_secret("sk_live_abcdefgh1234")
        self.assertNotIn("abcdefgh", masked)
        self.assertTrue(masked.endswith("1234"))
        self.assertEqual(stripe_billing.mask_secret(""), "—")

    def test_no_old_prices_hardcoded_in_pricing_files(self):
        root = Path(__file__).resolve().parents[1]
        for rel in ("dashboard/templates/pricing.html", "dashboard/billing_routes.py", "site_pages.py"):
            text = (root / rel).read_text()
            self.assertNotIn("($10 USD)", text, rel)
            self.assertNotIn("($100 USD)", text, rel)
            self.assertNotIn("Save ~17%", text, rel)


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
