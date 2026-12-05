"""Rep, Troll, multi-platform creator parsing, colour-first roles (no Discord, no network)."""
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
        # New names: +rep / -rep. Old +respect / -respect no longer trigger.
        self.assertEqual(rs.parse_rep_command("+rep @x"), (1, "@x"))
        self.assertEqual(rs.parse_rep_command("-rep @x"), (-1, "@x"))
        self.assertEqual(rs.parse_rep_command("rep @x"), (None, None))
        self.assertEqual(rs.parse_rep_command("+rep"), (None, None))
        self.assertEqual(rs.parse_rep_command("+respect @x"), (None, None))
        self.assertEqual(rs.parse_rep_command("-respect @x"), (None, None))
        self.assertEqual(rs.parse_respect_command("+rep @x"), (1, "@x"))
    def test_daily(self):
        self.assertEqual(rs.DAILY_LIMIT, 3)
        self.assertEqual(rs.reps_left_today(0), 3)
        self.assertEqual(rs.reps_left_today(1), 2)
        self.assertEqual(rs.reps_left_today(3), 0)
        self.assertEqual(rs.reps_left_today(9), 0)
        self.assertEqual(rs.start_of_day_utc(0), 0)
        self.assertEqual(rs.start_of_day_utc(86400 + 3600), 86400)
        self.assertEqual(rs.start_of_day_utc(86400 - 1), 0)
    def test_rep_card_matches_screenshot(self):
        card = rs.build_rep_card("<@111>", "https://x/avatar.png", 1, 2)
        self.assertEqual(card.title, "New Reputation")
        self.assertIn("1 positive rep from <@111>", card.description)
        self.assertIn("Use .rep to check your reputation | You have 2 reps left today", card.description)
        self.assertEqual(card.thumbnail.url, "https://x/avatar.png")
        neg = rs.build_rep_card("<@111>", None, -1, 1)
        self.assertIn("1 negative rep from <@111>", neg.description)
        self.assertIn("You have 1 rep left today", neg.description)
        self.assertNotEqual(card.color, neg.color)
    def test_rep_back_buttons(self):
        card = rs.build_rep_card("<@111>", None, 1, 2)
        view = rs.build_rep_view(None, 1, 111, 222, card)
        labels = [b.label for row in view.children for b in getattr(row, "children", []) if hasattr(b, "label")]
        self.assertEqual(labels, ["+Rep Back", "-Rep Back"])
    def test_rep_group_renamed(self):
        self.assertTrue(hasattr(rs.Rep, "rep"))
        self.assertEqual(rs.Rep.rep.name, "rep")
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

    def test_troll_channel_gate(self):
        self.assertTrue(tr.troll_applies_in_channel([], 111))
        self.assertTrue(tr.troll_applies_in_channel(None, 111))
        self.assertTrue(tr.troll_applies_in_channel([111], 111))
        self.assertFalse(tr.troll_applies_in_channel([111], 222))
        self.assertTrue(tr.troll_applies_in_channel([111], 999, parent_id=111))
        self.assertFalse(tr.troll_applies_in_channel([111], 999, parent_id=222))
    def test_troll_webhook_kwargs_never_none(self):
        kw = tr.build_troll_webhook_kwargs("hello", "SomeUser", "https://x/avatar.png", [], None)
        self.assertEqual(kw["content"], "hello")
        self.assertNotIn("files", kw)
        self.assertNotIn("thread", kw)
        kw2 = tr.build_troll_webhook_kwargs("", "SomeUser", None, ["f"], "thread-obj")
        self.assertNotIn("content", kw2)
        self.assertEqual(kw2["files"], ["f"])
    def test_troll_is_channel_feature(self):
        from cogs.channels import FEATURES, MULTI_FEATURES
        self.assertIn("troll", FEATURES)
        self.assertIn("troll", MULTI_FEATURES)
    def test_troll_has_channel_commands(self):
        self.assertTrue(hasattr(tr.Troll, "troll_channels"))
        self.assertTrue(hasattr(tr.Troll, "troll_check"))

class TrollOnMessageTests(unittest.TestCase):
    def _make(self, troll_channels):
        import time
        class Cursor:
            def __init__(self, row=None):
                self._row = row; self.rowcount = 1
            async def fetchone(self):
                return self._row
            async def fetchall(self):
                return []
        class Conn:
            async def execute(self, sql, params=()):
                if "SELECT * FROM troll_effects" in sql:
                    return Cursor({"effect": "uwu", "message_count": 0, "expires_at": time.time() + 3600})
                return Cursor()
            async def commit(self):
                pass
        class DB:
            def __init__(self):
                self.db = Conn(); self._ch = troll_channels
            async def get_feature_channels(self, gid, feature):
                return list(self._ch)
        class BotUser:
            id = 999
        class Bot:
            def __init__(self):
                self.db = DB(); self.user = BotUser()
        class Avatar:
            url = "https://x/avatar.png"
        class Author:
            bot = False; display_name = "SomeUser"; display_avatar = Avatar(); id = 123
        class Webhook:
            def __init__(self):
                self.sent = []; self.user = BotUser(); self.name = "Troll"
            async def send(self, **kwargs):
                self.sent.append(kwargs)
        class Channel:
            id = 111; name = "general"; parent = None
            def __init__(self, webhook):
                self._wh = webhook
            async def webhooks(self):
                return [self._wh]
            async def create_webhook(self, name=None, reason=None):
                return self._wh
        class Message:
            def __init__(self, channel):
                self.author = Author(); self.guild = type("G", (), {"id": 1})()
                self.channel = channel; self.content = "hello there"; self.attachments = []
                self.reference = None; self.webhook_id = None; self.deleted = False
            async def delete(self):
                self.deleted = True
        wh = Webhook(); ch = Channel(wh); msg = Message(ch)
        return tr.Troll(Bot()), msg, wh
    def test_plain_text_reposted_then_deleted(self):
        import asyncio
        cog, msg, wh = self._make([])
        asyncio.run(cog.on_message(msg))
        self.assertEqual(len(wh.sent), 1)
        self.assertNotIn("files", wh.sent[0])
        self.assertTrue(msg.deleted)
    def test_gated_channel_leaves_message_alone(self):
        import asyncio
        cog, msg, wh = self._make([222])
        asyncio.run(cog.on_message(msg))
        self.assertEqual(len(wh.sent), 0)
        self.assertFalse(msg.deleted)

class RepOnMessageTests(unittest.TestCase):
    """Drive Rep.on_message with fakes: +rep pings the target with the
    New Reputation card + Rep Back buttons; +respect is ignored."""

    def _make(self, given_today=0):
        class Cursor:
            def __init__(self, row=None):
                self._row = row
            async def fetchone(self):
                return self._row
            async def fetchall(self):
                return []
        class Conn:
            async def execute(self, sql, params=()):
                if "COUNT(*)" in sql:
                    return Cursor((given_today,))
                return Cursor(None)
            async def commit(self):
                pass
            async def executescript(self, sql):
                pass
        class DB:
            def __init__(self):
                self.db = Conn()
        class Bot:
            def __init__(self):
                self.db = DB()
        class Avatar:
            url = "https://x/avatar.png"
        class Member:
            def __init__(self, uid):
                self.id = uid; self.bot = False; self.name = f"User{uid}"
                self.display_name = f"User{uid}"; self.mention = f"<@{uid}>"
                self.display_avatar = Avatar()
        class Guild:
            id = 1
            def __init__(self):
                self._m = {111111111111111111: Member(111111111111111111), 222222222222222222: Member(222222222222222222)}
                self.members = list(self._m.values())
            def get_member(self, uid):
                return self._m.get(uid)
        class Channel:
            def __init__(self):
                self.sent = []
            async def send(self, **kwargs):
                self.sent.append(kwargs)
        class Message:
            def __init__(self, guild, channel, content):
                self.author = guild.get_member(111111111111111111); self.guild = guild
                self.channel = channel; self.content = content
        guild = Guild(); ch = Channel()
        return rs.Rep(Bot()), guild, ch, Message

    @staticmethod
    def _view_text(view):
        texts = []
        def walk(node):
            if hasattr(node, "content") and isinstance(node.content, str):
                texts.append(node.content)
            for child in getattr(node, "children", []) or []:
                walk(child)
        walk(view)
        return "\n".join(texts)

    def test_plus_rep_sends_screenshot_layout(self):
        import asyncio
        cog, guild, ch, mk = self._make()
        asyncio.run(cog.on_message(mk(guild, ch, "+rep <@222222222222222222>")))
        self.assertEqual(len(ch.sent), 1)
        sent = ch.sent[0]
        # Discord rejects `content` on IS_COMPONENTS_V2 messages (400),
        # so the ping is a TextDisplay inside the view, not `content=`.
        # The old assertion below expected `content=` and contradicted
        # that API rule; the ping is asserted in the view instead.
        self.assertIsNone(sent.get("content"))
        text = self._view_text(sent["view"])
        self.assertIn("<@222222222222222222>", text)
        self.assertIn("New Reputation", text)
        self.assertIn("1 positive rep from <@111111111111111111>", text)
        self.assertIn("Use .rep to check your reputation | You have 3 reps left today", text)
        labels = [b.label for row in sent["view"].children for b in getattr(row, "children", []) if hasattr(b, "label")]
        self.assertEqual(labels, ["+Rep Back", "-Rep Back"])

    def test_old_respect_command_ignored(self):
        import asyncio
        cog, guild, ch, mk = self._make()
        asyncio.run(cog.on_message(mk(guild, ch, "+respect <@222222222222222222>")))
        self.assertEqual(len(ch.sent), 0)

    def test_daily_limit_blocks_fourth_rep(self):
        import asyncio
        cog, guild, ch, mk = self._make(given_today=3)
        asyncio.run(cog.on_message(mk(guild, ch, "+rep <@222222222222222222>")))
        self.assertEqual(len(ch.sent), 1)
        self.assertIn("Out of reps", self._view_text(ch.sent[0]["view"]))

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
