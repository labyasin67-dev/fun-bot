"""Coupons + site cart + trial/cancellation + game settings + payments ledger.

Run via tests/run_stub_tests.py (stubs discord / stripe / fastapi in-process).
"""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

os.environ.setdefault("PREMIUM_REQUIRED", "true")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import billing_email  # noqa: E402
import coupons  # noqa: E402
import stripe_billing  # noqa: E402
from database import Database  # noqa: E402
from premium import (  # noqa: E402
    ABN,
    BUSINESS_DISCLOSURE,
    CANCELLATION_POLICY,
    PLANS,
    TRIAL_DAYS,
    trial_available,
    trial_note,
)


class CouponTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(coupons.normalize_coupon_code("  meowchi100 "), "MEOWCHI100")
        self.assertEqual(coupons.normalize_coupon_code(None), "")

    def test_percent_discount(self):
        self.assertEqual(coupons.coupon_discount_cents(3000, {"percent_off": 100}), 3000)
        self.assertEqual(coupons.coupon_discount_cents(3000, {"percent_off": 10}), 300)
        self.assertEqual(coupons.coupon_discount_cents(3000, {"percent_off": 150}), 3000)  # capped at total

    def test_amount_discount(self):
        self.assertEqual(coupons.coupon_discount_cents(3000, {"amount_off": 500}), 500)
        self.assertEqual(coupons.coupon_discount_cents(3000, {"amount_off": 99999}), 3000)

    def test_meowchi100_is_100_percent(self):
        c = coupons.meowchi100_coupon()
        self.assertEqual(c["code"], "MEOWCHI100")
        self.assertEqual(c["percent_off"], 100)
        totals = coupons.cart_totals(
            [{"plan": "monthly", "price_cents": 3000, "quantity": 1}], c
        )
        self.assertEqual(totals["subtotal_cents"], 3000)
        self.assertEqual(totals["discount_cents"], 3000)
        self.assertEqual(totals["total_cents"], 0)

    def test_cart_totals_without_coupon(self):
        totals = coupons.cart_totals(
            [
                {"plan": "monthly", "price_cents": 3000, "quantity": 1},
                {"plan": "lifetime", "price_cents": 15000, "quantity": 1},
            ],
            None,
        )
        self.assertEqual(totals["subtotal_cents"], 18000)
        self.assertEqual(totals["total_cents"], 18000)

    def test_format_cents(self):
        self.assertEqual(coupons.format_cents(3000), "$30.00")


class BusinessIdentityTests(unittest.TestCase):
    def test_abn(self):
        self.assertEqual(ABN, "20 663 730 704")
        self.assertNotIn(ABN, BUSINESS_DISCLOSURE)
        self.assertIn("legal business in Australia", BUSINESS_DISCLOSURE)

    def test_trial(self):
        self.assertEqual(TRIAL_DAYS, 7)
        self.assertTrue(trial_available("monthly"))
        self.assertTrue(trial_available("yearly"))
        self.assertFalse(trial_available("lifetime"))
        self.assertIn("7-day", trial_note("monthly"))
        self.assertEqual(trial_note("lifetime"), "")

    def test_cancellation_policy(self):
        self.assertIn("7 days", CANCELLATION_POLICY)
        self.assertIn("full refund", CANCELLATION_POLICY)
        self.assertIn("Australian Consumer Law", CANCELLATION_POLICY)

    def test_legal_pages_state_business_and_abn(self):
        root = Path(__file__).resolve().parents[1]
        for rel in ("site_pages.py", "dashboard/templates/terms.html", "dashboard/templates/privacy.html"):
            text = (root / rel).read_text()
            self.assertNotIn(ABN, text, rel)
        terms = (root / "site_pages.py").read_text()
        self.assertNotIn("does not have an Australian Business Number", terms)
        self.assertNotIn("individual without an ABN", terms)

    def test_footer_shows_abn(self):
        text = (Path(__file__).resolve().parents[1] / "dashboard/ui.py").read_text()
        self.assertIn(ABN, text)


class SubscribedEmailTests(unittest.TestCase):
    def test_build_email_has_abn_cancellation_and_trial(self):
        msg = billing_email.build_subscribed_email(
            to_email="buyer@example.com", plan="monthly", guild_id=123, trial=True
        )
        body = msg.get_content()
        self.assertIn("subscribed", msg["Subject"].lower())
        self.assertIn(ABN, body)
        self.assertIn("7-day", body)
        self.assertIn("7-day free trial", body)
        self.assertIn("123", body)

    def test_send_is_noop_without_smtp(self):
        for key in ("SMTP_HOST", "SMTP_USER"):
            os.environ.pop(key, None)
        self.assertFalse(
            billing_email.send_subscribed_email(to_email="buyer@example.com", plan="monthly")
        )


class FakeStripeCheckout:
    """Minimal fake `stripe` module: records Checkout Session kwargs."""

    def __init__(self):
        self.created: dict | None = None

    def install(self):
        fake = types.ModuleType("stripe")
        fake.api_key = ""
        session_ns = types.SimpleNamespace()

        def create(**kwargs):
            self.created = kwargs
            return types.SimpleNamespace(url="https://checkout.stripe.test/session")

        session_ns.create = create
        fake.checkout = types.SimpleNamespace(Session=session_ns)
        sys.modules["stripe"] = fake
        return fake


class CheckoutSessionTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeStripeCheckout()
        self.fake.install()

    def tearDown(self):
        sys.modules.pop("stripe", None)

    def _creds(self):
        return stripe_billing.StripeCredentials(secret_key="sk_test_123")

    def test_promotion_codes_always_on(self):
        stripe_billing.create_checkout_session(
            creds=self._creds(), price_id="price_monthly", plan="monthly",
            guild_id=1, payer_user_id=2,
            success_url="https://x/success", cancel_url="https://x/cancel",
        )
        self.assertTrue(self.fake.created["allow_promotion_codes"])

    def test_trial_sets_trial_period_days(self):
        stripe_billing.create_checkout_session(
            creds=self._creds(), price_id="price_monthly", plan="monthly",
            guild_id=1, payer_user_id=2,
            success_url="https://x/success", cancel_url="https://x/cancel",
            trial=True,
        )
        self.assertEqual(self.fake.created["subscription_data"]["trial_period_days"], TRIAL_DAYS)
        self.assertEqual(self.fake.created["subscription_data"]["metadata"]["trial"], "1")

    def test_lifetime_never_gets_trial(self):
        stripe_billing.create_checkout_session(
            creds=self._creds(), price_id="price_lifetime", plan="lifetime",
            guild_id=1, payer_user_id=2,
            success_url="https://x/success", cancel_url="https://x/cancel",
            trial=True,
        )
        self.assertNotIn("subscription_data", self.fake.created)

    def test_coupon_is_pre_applied(self):
        stripe_billing.create_checkout_session(
            creds=self._creds(), price_id="price_monthly", plan="monthly",
            guild_id=1, payer_user_id=2,
            success_url="https://x/success", cancel_url="https://x/cancel",
            coupon="MEOWCHI100",
        )
        self.assertEqual(self.fake.created["discounts"], [{"coupon": "MEOWCHI100"}])
        self.assertEqual(self.fake.created["metadata"]["coupon_code"], "MEOWCHI100")


class FakeMember:
    def __init__(self, member_id, role_ids, *, admin=False, owner_id=None):
        self.id = member_id
        self.roles = [types.SimpleNamespace(id=r) for r in role_ids]
        self.guild_permissions = types.SimpleNamespace(administrator=admin)
        self.guild = types.SimpleNamespace(owner_id=owner_id)


class FakeGuild:
    def __init__(self, owner_id):
        self.owner_id = owner_id

    def get_role(self, role_id):
        return types.SimpleNamespace(id=role_id, mention=f"<@&{role_id}>")


class DatabaseGameAndPaymentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = Database(self.path)
        await self.db.setup()

    async def asyncTearDown(self):
        await self.db.close()
        Path(self.path).unlink(missing_ok=True)

    async def test_game_settings_defaults_and_update(self):
        defaults = await self.db.get_game_settings(42)
        self.assertIsNone(defaults["required_role_id"])
        self.assertEqual(defaults["win_xp"], 25)
        self.assertEqual(defaults["cooldown_seconds"], 0)
        updated = await self.db.set_game_settings(42, required_role_id=99, win_xp=50, cooldown_seconds=30)
        self.assertEqual(updated["required_role_id"], 99)
        self.assertEqual(updated["win_xp"], 50)
        self.assertEqual(updated["cooldown_seconds"], 30)
        cleared = await self.db.set_game_settings(42, clear_required_role=True)
        self.assertIsNone(cleared["required_role_id"])
        self.assertEqual(cleared["win_xp"], 50)  # other fields untouched

    async def test_member_has_games_role(self):
        await self.db.set_game_settings(7, required_role_id=99)
        member = FakeMember(1, [99])
        member.guild = FakeGuild(owner_id=999)
        self.assertTrue(await self.db.member_has_games_role(7, member))
        outsider = FakeMember(2, [5])
        outsider.guild = FakeGuild(owner_id=999)
        self.assertFalse(await self.db.member_has_games_role(7, outsider))
        admin = FakeMember(3, [], admin=True)
        admin.guild = FakeGuild(owner_id=999)
        self.assertTrue(await self.db.member_has_games_role(7, admin))
        owner = FakeMember(999, [])
        owner.guild = FakeGuild(owner_id=999)
        self.assertTrue(await self.db.member_has_games_role(7, owner))
        # No required role: everyone may play.
        await self.db.set_game_settings(7, clear_required_role=True)
        self.assertTrue(await self.db.member_has_games_role(7, outsider))

    async def test_game_plays_recorded(self):
        await self.db.record_game_play(11, 5, "scramble")
        await self.db.record_game_play(11, 6, "trivia")
        plays = await self.db.recent_game_plays(11)
        self.assertEqual(len(plays), 2)
        self.assertEqual(plays[0]["game_key"], "trivia")  # newest first

    async def test_payments_ledger_and_refund(self):
        await self.db.record_payment(
            guild_id=11, plan="monthly", status="paid",
            amount_cents=3000, amount_discount_cents=3000, coupon_code="MEOWCHI100",
            stripe_payment_intent_id="pi_1",
        )
        rows = await self.db.list_payments(guild_id=11)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "paid")
        # Refund updates the same row, no duplicate.
        await self.db.record_payment(stripe_payment_intent_id="pi_1", status="refunded")
        rows = await self.db.list_payments(guild_id=11)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "refunded")
        totals = await self.db.payments_totals()
        self.assertEqual(totals["count"], 1)
        self.assertEqual(totals["discount_cents"], 3000)

    async def test_webhook_checkout_records_payment(self):
        event = {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_1",
                    "metadata": {"guild_id": "21", "payer_user_id": "9", "plan": "monthly", "coupon_code": "MEOWCHI100"},
                    "customer": "cus_1",
                    "payment_intent": "pi_9",
                    "amount_total": 0,
                    "currency": "usd",
                    "total_details": {"amount_discount": 3000},
                    "customer_details": {},
                }
            },
        }
        await stripe_billing.handle_stripe_event(self.db, event)
        rows = await self.db.list_payments(guild_id=21)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "paid")
        self.assertEqual(rows[0]["coupon_code"], "MEOWCHI100")
        self.assertEqual(rows[0]["amount_discount_cents"], 3000)
        sub = await self.db.get_subscription_for_guild(21)
        self.assertIsNotNone(sub)
        self.assertEqual(sub["plan"], "monthly")


if __name__ == "__main__":
    unittest.main()
