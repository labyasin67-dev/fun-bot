"""Levelling \u2014 XP and levels: confirmed pause/resume/reset, games reward 0 XP when paused, reset wipes XP."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest

import discord

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cogs.danger_level import OFF_TEXT, ON_TEXT, RESET_TEXT, DangerConfirmView, DangerLevel  # noqa: E402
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

    async def test_off_confirm_yes_is_green_pause_no_is_red_keep_on(self):
        view = self._view_for("off", discord.ButtonStyle.success)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, pause levelling", discord.ButtonStyle.success))
        self.assertEqual((no.label, no.style), ("No, keep levelling on", discord.ButtonStyle.danger))

    async def test_view_defaults_come_from_action(self):
        # No explicit labels/styles: the action alone determines the buttons.
        view = DangerConfirmView(author_id=9, action="off", cog=self.danger, guild_id=1)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, pause levelling", discord.ButtonStyle.success))
        self.assertEqual((no.label, no.style), ("No, keep levelling on", discord.ButtonStyle.danger))

    async def test_on_confirm_yes_is_green_no_is_red(self):
        view = self._view_for("on", discord.ButtonStyle.success)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, resume levelling", discord.ButtonStyle.success))
        self.assertEqual((no.label, no.style), ("No, keep it paused", discord.ButtonStyle.danger))

    async def test_reset_confirm_yes_is_red_no_is_green(self):
        view = self._view_for("reset", discord.ButtonStyle.danger)
        yes, no = view.children
        self.assertEqual((yes.label, yes.style), ("Yes, delete everything", discord.ButtonStyle.danger))
        self.assertEqual((no.label, no.style), ("No, keep everything", discord.ButtonStyle.success))

    def test_plain_wording(self):
        # "Pause levelling" is the button label (covered above); the
        # constants themselves say "Levelling will be paused".
        self.assertIn("Levelling will be paused", OFF_TEXT)
        self.assertIn("Levelling will be paused. Nobody will earn XP from chatting, voice chat, or games.", OFF_TEXT)
        self.assertIn("Games will give 0 XP", OFF_TEXT)
        self.assertIn("Everyone KEEPS the XP and levels they already have. Nothing is deleted.", OFF_TEXT)
        self.assertIn("Resume levelling? Members will earn XP from chatting, voice chat, and games again", ON_TEXT)
        self.assertIn("Delete everyone's XP and levels?", RESET_TEXT)
        self.assertIn("This will delete ALL XP for EVERY member", RESET_TEXT)
        self.assertIn("everyone goes back to 0. This can't be undone.", RESET_TEXT)
        self.assertIn("Voice-time totals are kept", RESET_TEXT)
        self.assertIn("level roles already given are not removed", RESET_TEXT)
        self.assertIn("Levelling stays on", RESET_TEXT)

    def test_dashboard_levels_page_wording(self):
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1]
        html = (root / "dashboard" / "templates" / "levels.html").read_text(encoding="utf-8")
        routes = (root / "dashboard" / "routes.py").read_text(encoding="utf-8")
        cog_src = (root / "cogs" / "danger_level.py").read_text(encoding="utf-8")
        for src in (html, routes, cog_src):
            self.assertNotIn("Danger level", src)
        self.assertIn("Levelling \u2014 XP and levels", html)
        self.assertIn("Resume levelling", html)
        self.assertIn("Pause levelling", html)
        self.assertIn("Delete all XP", html)
        self.assertIn("Delete everyone's XP and levels?", html)
        # Pill text is rendered via a Jinja conditional, not a literal >Paused<.
        self.assertIn("{% else %}Paused{% endif %}", html)
        self.assertIn("Paused", html)
        self.assertNotIn(">Off<", html)
        self.assertIn("{{ xp_total }}", html)
        self.assertIn("{{ xp_members }}", html)
        self.assertIn("danger_on", html)
        self.assertIn("danger_off", html)
        self.assertIn("danger_reset", html)
        self.assertIn("Levelling paused", routes)
        self.assertIn("Levelling is back on", routes)
        self.assertIn("everyone is back to 0", routes)

    async def test_off_flow_turns_off_and_blocks_chat_xp(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvloff.callback(self.danger, ctx)
        self.assertEqual(ctx.sent[0]["embed"].title, "Pause levelling?")
        self.assertIn("Levelling will be paused", ctx.sent[0]["embed"].description)
        self.assertEqual(len(ctx.sent), 1)
        self.assertTrue(ctx.sent[0]["ephemeral"])
        view = ctx.sent[0]["view"]
        self.assertEqual(view.action, "off")
        inter = FakeInteraction(9)
        await view.children[0].callback(inter)
        self.assertFalse(self.switch.is_enabled(1))
        self.assertIn("paused", inter.response.edits[0]["embed"].title.lower())
        self.assertIn("Levelling paused", inter.response.edits[0]["embed"].description)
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
        self.assertEqual(ctx.sent[0]["embed"].title, "Resume levelling?")
        self.assertIn("Resume levelling?", ctx.sent[0]["embed"].description)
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
        self.assertEqual(embed.title, "Delete everyone's XP and levels?")
        self.assertIn("delete", embed.title.lower())
        self.assertIn("150", embed.description)  # total XP shown in the confirmation
        view = ctx.sent[0]["view"]
        self.assertEqual(view.action, "reset")
        await view.children[0].callback(FakeInteraction(9))
        self.assertEqual(int((await self.db.ensure_member(1, 77))["xp"]), 0)
        self.assertEqual(int((await self.db.ensure_member(1, 78))["xp"]), 0)
        self.assertEqual(int((await self.db.ensure_member(1, 77))["voice_seconds"]), 3600)
        # xp_totals is (members_with_rows, total_xp): reset zeroes XP but
        # keeps the rows (and voice_seconds), so it is (2, 0), not (0, 0).
        self.assertEqual(await self.db.xp_totals(1), (2, 0))

    async def test_reset_with_no_xp_skips_confirmation(self):
        ctx = FakeCtx(1)
        await self.danger.dangerlvlreset.callback(self.danger, ctx)
        self.assertEqual(len(ctx.sent), 1)
        self.assertIsNone(ctx.sent[0]["view"])
        self.assertIn("nothing to delete", ctx.sent[0]["embed"].title.lower())


if __name__ == "__main__":
    unittest.main()
