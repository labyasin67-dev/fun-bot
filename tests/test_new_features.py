"""Respect, Troll, multi-platform creator parsing, colour-first roles (no Discord, no network)."""
from __future__ import annotations
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cogs import respect as rs
from cogs import troll as tr
from cogs import creator_platforms as cp
from cogs.creator_alerts import _detect_platform_from_link, _split_platform_target
from cogs.customroles import paginate_custom_roles, parse_role_create_syntax
import random

class RespectTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(rs.parse_respect_command("+respect @x"), (1, "@x"))
        self.assertEqual(rs.parse_respect_command("-respect @x"), (-1, "@x"))
        self.assertEqual(rs.parse_respect_command("respect @x"), (None, None))
        self.assertEqual(rs.parse_respect_command("+respect"), (None, None))
    def test_cooldown(self):
        self.assertEqual(rs.cooldown_remaining(None, now=1000), 0.0)
        self.assertEqual(rs.cooldown_remaining(1000, now=1100), 500.0)
        self.assertEqual(rs.cooldown_remaining(1000, now=2000), 0.0)
    def test_paginate(self):
        items, total, page = rs.paginate(list(range(25)), 2)
        self.assertEqual((items, total, page), (list(range(10, 20)), 3, 2))
        items, total, page = rs.paginate(list(range(25)), 99)
        self.assertEqual(page, 3)
    def test_format(self):
        self.assertEqual(rs.format_score(3), "+3")
        self.assertEqual(rs.format_score(-2), "-2")
        self.assertEqual(rs.format_score(0), "0")

class TrollTests(unittest.TestCase):
    def test_atomic_kept_intact(self):
        out = tr.apply_troll("scrambled", "hello <@123456789012345678> world https://example.com/x", rng=random.Random(1))
        self.assertIn("<@123456789012345678>", out)
        self.assertIn("https://example.com/x", out)
    def test_reversed(self):
        self.assertEqual(tr.apply_troll("reversed", "hello <@123456789012345678> world", rng=random.Random(1)), "dlrow <@123456789012345678> olleh")
    def test_upsidedown(self):
        out = tr.apply_troll("upsidedown", "hello world", rng=random.Random(1))
        self.assertIn("pl", out)
    def test_invisible_rickroller(self):
        self.assertEqual(tr.apply_troll("invisible", "hi"), "||hi||")
        self.assertEqual(tr.apply_troll("rickroller", "anything", counter=0), "Never gonna give you up")
        self.assertEqual(tr.apply_troll("rickroller", "anything", counter=1), "Never gonna let you down")
    def test_unknown(self):
        with self.assertRaises(ValueError):
            tr.apply_troll("nope", "hi")
    def test_parse_args(self):
        self.assertEqual(tr.parse_troll_args("drunk 30"), ("drunk", 30))
        self.assertEqual(tr.parse_troll_args("drunk"), ("drunk", 60))
        self.assertEqual(tr.parse_troll_args("drunk 9999"), ("drunk", 1440))
        self.assertEqual(tr.parse_troll_args("off"), ("off", None))
        self.assertEqual(tr.parse_troll_args("nope"), (None, None))
        self.assertEqual(tr.parse_troll_args("drunk abc"), (None, None))
    def test_staff(self):
        class Perms: administrator=False; manage_guild=False; manage_roles=False; ban_members=False; kick_members=False; moderate_members=False; manage_channels=False; manage_messages=False
        class Member: guild_permissions=Perms(); id=1; guild=None
        self.assertFalse(tr.is_staff_member(Member()))
        Perms.manage_messages = True
        self.assertTrue(tr.is_staff_member(Member()))
        owner = Member(); owner.guild = type("G", (), {"owner_id": 1})(); owner.id = 1
        self.assertTrue(tr.is_staff_member(owner))

class CreatorPlatformTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(cp.normalize_platform("tt"), "tiktok")
        self.assertEqual(cp.normalize_platform("yt"), "youtube")
        self.assertEqual(cp.normalize_platform("google news"), "google")
        self.assertIsNone(cp.normalize_platform("nope"))
    def test_parse(self):
        self.assertEqual(cp.parse_creator_input("twitch", "https://twitch.tv/shroud")[0], "shroud")
        self.assertEqual(cp.parse_creator_input("twitch", "@shroud")[0], "shroud")
        self.assertIsNotNone(cp.parse_creator_input("twitch", "a")[1])
        self.assertEqual(cp.parse_creator_input("tiktok", "https://www.tiktok.com/@charli")[0], "charli")
        self.assertEqual(cp.parse_creator_input("dailymotion", "https://www.dailymotion.com/john")[0], "john")
        self.assertEqual(cp.parse_creator_input("spotify", "https://open.spotify.com/artist/1234567890123456789012")[0], "artist:1234567890123456789012")
        self.assertEqual(cp.parse_creator_input("google", "cats")[0], "cats")
        self.assertEqual(cp.parse_creator_input("youtube", "UC" + "a"*22)[0], "UC" + "a"*22)
    def test_source_url(self):
        self.assertEqual(cp.source_url("twitch", "shroud"), "https://www.twitch.tv/shroud")
        self.assertEqual(cp.source_url("spotify", "artist:abc"), "https://open.spotify.com/artist/abc")
        self.assertIn("q=cats", cp.source_url("google", "cats"))
    def test_split_and_detect(self):
        self.assertEqual(_split_platform_target("twitch #1"), ("twitch", "#1"))
        self.assertEqual(_split_platform_target("twitch: #1"), ("twitch", "#1"))
        self.assertEqual(_split_platform_target("twitch"), ("twitch", None))
        self.assertEqual(_split_platform_target("#1"), (None, "#1"))
        self.assertEqual(_split_platform_target("https://twitch.tv/shroud"), (None, "https://twitch.tv/shroud"))
        self.assertEqual(_detect_platform_from_link("https://twitch.tv/shroud"), "twitch")
        self.assertEqual(_detect_platform_from_link("https://www.tiktok.com/@x"), "tiktok")
        self.assertEqual(_detect_platform_from_link("https://open.spotify.com/artist/abc"), "spotify")
        self.assertEqual(_detect_platform_from_link("https://youtube.com/@x"), "youtube")

class CustomRoleSyntaxTests(unittest.TestCase):
    def test_colour_first(self):
        self.assertEqual(parse_role_create_syntax("gradient", "#ff0000", "#0000ff", "MyRole"), ("gradient", "MyRole", "#ff0000", "#0000ff"))
        self.assertEqual(parse_role_create_syntax("single", "#ff0000", None, "MyRole"), ("single", "MyRole", "#ff0000", None))
        self.assertEqual(parse_role_create_syntax("gradient", "#ff0000", "#0000ff", None), ("gradient", None, "#ff0000", "#0000ff"))
    def test_legacy(self):
        self.assertEqual(parse_role_create_syntax("MyRole", "#ff0000", None, None), (None, "MyRole", "#ff0000", None))
        self.assertEqual(parse_role_create_syntax(None, None, None, None), (None, None, None, None))
    def test_paginate(self):
        rows = list(range(60))
        page, total, clamped = paginate_custom_roles(rows, 2)
        self.assertEqual((page, total, clamped), (list(range(25, 50)), 3, 2))
        page, total, clamped = paginate_custom_roles(rows, 99)
        self.assertEqual(clamped, 3)

if __name__ == "__main__":
    unittest.main()
