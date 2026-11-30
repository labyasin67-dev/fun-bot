"""Danger level: confirmed on/off/reset, games reward 0 XP when off, reset wipes XP."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest

import discord

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cogs.danger_level import DangerConfirmView, DangerLevel  # noqa: E402
from cogs.leveling import Leveling  # noqa: E402
from cogs.levels_switch import LevelsSwitch  # noqa: E402
from cogs.sessions import award_xp  # noqa: E402
from database import Database  # noqa: E402


class FakeMessage:
    def __init__(self):
        self.edits = []

    async def edit(self, **kw):
        self.edits.append(kw)


class FakeCtx:
    def __init__(self, gid, author_id=9):
        self.guild = types.SimpleNamespace(id=gid)
        self.author = types.SimpleNamespace(id=author_id)
        self.sent = []

    async def send(self, embed=None, *, view=None, **kw):
        self.sent.append({"embed": embed, "view": view, "ephemeral": kw.get("ephemeral")})
        return FakeMessage()


class FakeResponse:
    def __init__(self):
        self.edits = []
        self.sent = []

    async def edit_message(self, **kw):
        self.edits.append(kw)

    async def send_message(self, **kw):
        self.sent.append(kw)


class FakeInteraction:
    def __init__(self, user_id):
        self.user = types.SimpleNamespace(id=user_id)
        self.response = FakeResponse()


class FakeChannel:
    def __init__(self, guild):
        self.guild = guild
        self.id = 5
        self.sent = []

    async def send(self, **kw):
        self.sent.append(kw)


def make_message(gid, chan_id=5):
    return types.SimpleNamespace(
        author=types.SimpleNamespace(bot=False, id=77, mention="<@77>"),
        guild=types.SimpleNamespace(id=gid),
        content="hello",
        channel=types.SimpleNamespace(id=chan_id),
    )


class DangerLevelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "t.db"))
        await self.db.setup()
        self.bot = types.SimpleNamespace(db=self.db)
        self.switch = LevelsSwitch(self.bot)
        await self.switch.cog_load()
        self.leveling = Leveling(self.bot)
        self.danger = DangerLevel(self.bot)
        self.bot.get_cog = lambda name: {"LevelsSwitch": self.switch, "Leveling": self.leveling}.get(name)

    async def asyncTearDown(self):
        await self.db.db.close()
        self.tmp.cleanup()

    def _view_for(self, action, yes_style):
        return DangerConfirmView(author_id=9, action=action, cog=self.danger, guild_id=1, yes_style=yes_style)

    async def test_off_confirm_yes_is_red_no_is_green(self):
        view = self._view_for("off", discord.ButtonStyle.danger)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, pause levelling", discord.ButtonStyle.danger))
        self.assertEqual((no.label, no.style), ("No, keep levelling on", discord.ButtonStyle.success))

    async def test_on_confirm_yes_is_green_no_is_red(self):
        view = self._view_for("on", discord.ButtonStyle.success)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, turn levelling on", discord.ButtonStyle.success))
        self.assertEqual((no.label, no.style), ("No, keep it paused", discord.ButtonStyle.danger))

    async def test_reset_confirm_yes_is_red_no_is_green(self):
        view = self._view_for("reset", discord.ButtonStyle.danger)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, delete all XP", discord.ButtonStyle.danger))
        self.assertEqual((no.label, no.style), ("No, keep everyone's XP", discord.ButtonStyle.success))

    async def test_off_flow_turns_off_and_blocks_chat_xp(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        self.assertEqual(len(ctx.sent), 1)
        self.assertTrue(ctx.sent[0]["ephemeral"])
        view = ctx.sent[0]["view"]
        self.assertEqual(view.action, "off")
        inter = FakeInteraction(9)
        await view.children[0].callback(inter)
        self.assertFalse(self.switch.is_enabled(1))
        self.assertIn("paused", inter.response.edits[0]["embed"].title.lower())
        await self.leveling.on_message(make_message(1))
        self.assertEqual(int((await self.db.ensure_member(1, 77))["xp"]), 0)

    async def test_off_no_keeps_on(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        view = ctx.sent[0]["view"]
        inter = FakeInteraction(9)
        await view.children[1].callback(inter)
        self.assertTrue(self.switch.is_enabled(1))
        self.assertIn("cancelled", inter.response.edits[0]["embed"].title.lower())

    async def test_only_invoker_can_confirm(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        view = ctx.sent[0]["view"]
        inter = FakeInteraction(10)  # someone else
        await view.children[0].callback(inter)
        self.assertTrue(self.switch.is_enabled(1))
        self.assertFalse(view.done)
        self.assertIn("not yours", inter.response.sent[0]["embed"].title.lower())

    async def test_already_off_skips_confirmation(self):
        await self.switch.set_enabled(1, False)
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        self.assertEqual(len(ctx.sent), 1)
        self.assertIsNone(ctx.sent[0]["view"])
        self.assertIn("already paused", ctx.sent[0]["embed"].title.lower())

    async def test_on_flow_turns_back_on(self):
        await self.switch.set_enabled(1, False)
        ctx = FakeCtx(1)
        await self.danger.dangerlvlon.callback(self.danger, ctx)
        view = ctx.sent[0]["view"]
        self.assertEqual(view.action, "on")
        await view.children[0].callback(FakeInteraction(9))
        self.assertTrue(self.switch.is_enabled(1))

    async def test_off_makes_game_rewards_zero(self):
        guild = types.SimpleNamespace(id=1, get_member=lambda i: None, get_channel=lambda i: None)
        channel = FakeChannel(guild)
        user = types.SimpleNamespace(id=77, mention="<@77>")
        await self.switch.set_enabled(1, False)
        self.assertEqual(await award_xp(self.bot, user, channel, 25), 0)
        self.assertEqual(int((await self.db.ensure_member(1, 77))["xp"]), 0)
        await self.switch.set_enabled(1, True)
        self.assertEqual(await award_xp(self.bot, user, channel, 25), 25)
        self.assertEqual(int((await self.db.ensure_member(1, 77))["xp"]), 25)

    async def test_reset_wipes_xp_but_keeps_voice_time(self):
        await self.db.add_xp(1, 77, 100)
        await self.db.add_xp(1, 78, 50)
        await self.db.add_voice_seconds(1, 77, 3600)
        ctx = FakeCtx(1)
        await self.danger.dangerlvlreset.callback(self.danger, ctx)
        self.assertEqual(len(ctx.sent), 1)
        embed = ctx.sent[0]["embed"]
        self.assertIn("delete", embed.title.lower())
        self.assertIn("150", embed.description)  # total XP shown in the confirmation
        view = ctx.sent[0]["view"]
        self.assertEqual(view.action, "reset")
        await view.children[0].callback(FakeInteraction(9))
        self.assertEqual(int((await self.db.ensure_member(1, 77))["xp"]), 0)
        self.assertEqual(int((await self.db.ensure_member(1, 78))["xp"]), 0)
        self.assertEqual(int((await self.db.ensure_member(1, 77))["voice_seconds"]), 3600)
        # Rows stay (voice_seconds lives on them); only the XP total is 0.
        self.assertEqual(await self.db.xp_totals(1), (2, 0))

    async def test_confirm_text_says_what_changes_and_what_stays(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        embed = ctx.sent[0]["embed"]
        self.assertIn("0 XP", embed.description)
        self.assertIn("keeps", embed.description.lower())
        self.assertIn("Yes, pause levelling", embed.description)

    async def test_reset_text_says_it_does_not_toggle_levelling(self):
        await self.db.add_xp(1, 77, 10)
        ctx = FakeCtx(1)
        await self.danger.dangerlvlreset.callback(self.danger, ctx)
        embed = ctx.sent[0]["embed"]
        self.assertIn("does NOT turn levelling on or off", embed.description)
        self.assertIn("Yes, delete all XP", embed.description)

    async def test_reset_with_no_xp_skips_confirmation(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvlreset.callback(self.danger, ctx)
        self.assertEqual(len(ctx.sent), 1)
        self.assertIsNone(ctx.sent[0]["view"])
        self.assertIn("nothing to delete", ctx.sent[0]["embed"].title.lower())


if __name__ == "__main__":
    unittest.main()
