"""Tests for anonymous channels: DB identities/settings/audit + wiring."""

from __future__ import annotations

import os
import random
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import Database


class AnonymousDbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = Database(self.path)
        await self.db.setup()

    async def asyncTearDown(self) -> None:
        await self.db.close()
        Path(self.path).unlink(missing_ok=True)

    async def test_identity_is_locked_for_24h_then_rotates(self):
        random.seed(1)
        num1, av1, exp1 = await self.db.get_or_create_anon_identity(11, 22, 33, now=1_000_000.0)
        self.assertTrue(1000 <= num1 <= 9999)
        self.assertTrue(0 <= av1 <= 4)
        self.assertEqual(exp1, 1_000_000.0 + 86400)
        # Same user, same channel, still inside the window: identical locked identity.
        num2, av2, exp2 = await self.db.get_or_create_anon_identity(11, 22, 33, now=1_000_100.0)
        self.assertEqual((num1, av1, exp1), (num2, av2, exp2))
        # After expiry: a fresh window starts (new expiry), and a different
        # user in the same channel never shares the active number.
        num3, av3, exp3 = await self.db.get_or_create_anon_identity(11, 22, 33, now=1_000_000.0 + 86401)
        self.assertEqual(exp3, 1_000_000.0 + 86401 + 86400)
        other_num, _av, _exp = await self.db.get_or_create_anon_identity(11, 22, 44, now=1_000_000.0 + 86401)
        self.assertNotEqual(num3, other_num)

    async def test_settings_roundtrip_and_defaults(self):
        self.assertIsNone(await self.db.get_anon_settings(11, 22))
        row = await self.db.set_anon_settings(11, 22, allow_images=0, modal_only=1, slowmode_seconds=10)
        self.assertEqual(int(row["allow_images"]), 0)
        self.assertEqual(int(row["allow_links"]), 1)
        self.assertEqual(int(row["modal_only"]), 1)
        self.assertEqual(int(row["bump_control"]), 1)
        row = await self.db.set_anon_settings(11, 22, bump_control=0)
        self.assertEqual(int(row["bump_control"]), 0)
        self.assertEqual(int(row["slowmode_seconds"]), 10)
        row = await self.db.set_anon_settings(11, 22, slowmode_seconds=500)
        self.assertEqual(int(row["slowmode_seconds"]), 120)
        all_rows = await self.db.get_all_anon_settings(11)
        self.assertIn(22, all_rows)
        self.assertEqual(await self.db.get_all_anon_settings(12), {})

    async def test_slowmode_and_audit_log(self):
        await self.db.set_anon_settings(11, 22, slowmode_seconds=5)
        await self.db.get_or_create_anon_identity(11, 22, 33, now=1_000_000.0)
        self.assertEqual(await self.db.anon_slowmode_remaining(11, 22, 33, now=1_000_000.0), 0.0)
        await self.db.mark_anon_posted(11, 22, 33, now=1_000_000.0)
        remaining = await self.db.anon_slowmode_remaining(11, 22, 33, now=1_000_002.0)
        self.assertAlmostEqual(remaining, 3.0)
        self.assertEqual(await self.db.anon_slowmode_remaining(11, 22, 33, now=1_000_006.0), 0.0)
        # Audit log: mods can resolve an anon message back to its real author.
        await self.db.log_anon_message(11, 22, 777, 33, 4821, "hello world")
        owner = await self.db.get_anon_message_owner(11, 22, 777)
        self.assertIsNotNone(owner)
        assert owner is not None
        self.assertEqual(int(owner["real_user_id"]), 33)
        self.assertEqual(int(owner["anon_number"]), 4821)
        self.assertIsNone(await self.db.get_anon_message_owner(11, 22, 778))

    async def test_anonymous_is_a_known_feature_channel(self):
        await self.db.set_feature_channels(11, "anonymous", [22, 23])
        self.assertEqual(await self.db.get_feature_channels(11, "anonymous"), [22, 23])
        listed = await self.db.list_feature_channels(11)
        self.assertEqual(listed["anonymous"], [22, 23])


class AnonymousWiringTests(unittest.TestCase):
    def test_channels_feature_includes_anonymous(self):
        from cogs.channels import FEATURES, MULTI_FEATURES, ALIASES

        self.assertIn("anonymous", FEATURES)
        self.assertIn("anonymous", MULTI_FEATURES)
        self.assertEqual(ALIASES["anon"], "anonymous")

    def test_dashboard_channels_page_has_anonymous_dropdown(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "dashboard" / "templates" / "channels.html").read_text(encoding="utf-8")
        self.assertIn("anonymous", html)
        self.assertIn("anon_allow_images_", html)
        self.assertIn("anon_allow_links_", html)
        self.assertIn("anon_modal_only_", html)
        self.assertIn("anon_bump_control_", html)
        self.assertIn("anon_slowmode_", html)
        self.assertIn("Send anonymously", html)

    def test_sanitize_neutralises_mass_pings_but_keeps_text(self):
        from cogs.anonymous import DEFAULT_AVATARS, _sanitize_anon_content

        self.assertEqual(len(DEFAULT_AVATARS), 5)
        out = _sanitize_anon_content("hey @everyone look @here")
        self.assertNotIn("@everyone", out)
        self.assertNotIn("@here", out)
        self.assertIn(chr(0x200B), out)
        self.assertIn("hey", out)
        self.assertIn("look", out)

    def test_dashboard_routes_handle_anonymous(self):
        root = Path(__file__).resolve().parents[1]
        src = (root / "dashboard" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('key == "anonymous"', src)
        self.assertIn("get_all_anon_settings", src)
        self.assertIn("_ensure_control_message", src)


if __name__ == "__main__":
    unittest.main()
