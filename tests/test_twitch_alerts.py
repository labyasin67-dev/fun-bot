"""Twitch alerts: input parsing, mentions, per-member isolation, de-dupe and the stream-ended switch (no Discord, no network)."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest

import discord

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cogs import twitch_alerts as ta  # noqa: E402
from cogs.creator_alerts import CreatorError  # noqa: E402
from database import Database  # noqa: E402


class FakeMessage:
    def __init__(self, mid, channel, content, embed):
        self.id, self.channel, self.content, self.embed = mid, channel, content, embed
        self.edits = []

    async def edit(self, *, content=None, embed=None, allowed_mentions=None):
        self.content, self.embed = content, embed
        self.edits.append((content, embed, allowed_mentions))


class FakeChannel(discord.TextChannel):
    def __init__(self, cid: int, name: str = "creator-integration") -> None:
        self.id = cid
        self.name = name
        self.messages: dict[int, FakeMessage] = {}
        self.sent: list[FakeMessage] = []
        self.mentions: list[discord.AllowedMentions] = []

    async def send(self, content=None, *, embed=None, allowed_mentions=None, **kw):  # type: ignore[override]
        msg = FakeMessage(1000 + len(self.sent), self, content, embed)
        self.messages[msg.id] = msg
        self.sent.append(msg)
        self.mentions.append(allowed_mentions)
        return msg

    async def fetch_message(self, mid):  # type: ignore[override]
        return self.messages[mid]


class FakeGuild:
    def __init__(self, gid, channels, members=(1, 2, 3)):
        self.id = gid
        self.text_channels = channels
        self.me = None
        self._members = set(members)

    def get_channel(self, i):
        return next((c for c in self.text_channels if c.id == i), None)

    def get_role(self, i):
        return types.SimpleNamespace(id=i, name="Streamers", mentionable=True) if i == 77 else None

    def get_member(self, i):
        return object() if i in self._members else None


class FakeAPI:
    def __init__(self):
        self.live: dict[str, ta.Stream] = {}
        self.users = {"alice": {"id": "11", "display_name": "Alice"}, "bob": {"id": "22", "display_name": "Bob"}}

    async def get_users(self, logins):
        return {l: self.users[l] for l in logins if l in self.users}

    async def get_streams(self, logins):
        return {l: s for l, s in self.live.items() if l in logins}


def stream(login="alice", sid="s1", title="Playing @everyone stuff"):
    return ta.Stream(sid, login, login.title(), title, "Minecraft", 42, "2026-12-03T00:00:00Z", "https://img/{width}x{height}.jpg")


class ParsingTests(unittest.TestCase):
    def test_usernames_and_links(self):
        for text in ["alice_1", "Alice_1", "@Alice_1", "twitch.tv/alice_1", "https://www.twitch.tv/Alice_1",
                     "https://twitch.tv/alice_1/", "https://m.twitch.tv/alice_1/videos?x=1", "<https://www.twitch.tv/alice_1>",
                     "http://go.twitch.tv/alice_1", "  alice_1  "]:
            self.assertEqual(ta.parse_twitch_input(text), "alice_1", text)

    def test_rejects(self):
        for text in ["", "   ", "ab", "a" * 26, "bad name", "https://evil.example/alice", "https://twitch.tv.evil.example/alice",
                     "https://www.twitch.tv/directory", "https://twitch.tv/", "https://youtube.com/alice", "alice!", "@", "twitch.tv/videos/123"]:
            self.assertIsNone(ta.parse_twitch_input(text), text)

    def test_creator_channel_lookup(self):
        names = ["general", "creator-chat", "🎥｜creator-integration", "creator integration"]
        g = types.SimpleNamespace(text_channels=[FakeChannel(i, n) for i, n in enumerate(names)])
        self.assertEqual(ta.find_creator_channel(g).name, "🎥｜creator-integration")
        g2 = types.SimpleNamespace(text_channels=[FakeChannel(1, "general"), FakeChannel(2, "creator-chat")])
        self.assertEqual(ta.find_creator_channel(g2).name, "creator-chat")
        self.assertIsNone(ta.find_creator_channel(types.SimpleNamespace(text_channels=[FakeChannel(1, "general")])))


class MentionTests(unittest.TestCase):
    kw = dict(name="Alice", title="T", game="G", url="https://twitch.tv/alice")

    def test_text(self):
        self.assertTrue(ta.format_message(None, ping_type="everyone", role_id=None, **self.kw).startswith("@everyone **Alice**"))
        self.assertTrue(ta.format_message(None, ping_type="here", role_id=None, **self.kw).startswith("@here "))
        self.assertTrue(ta.format_message(None, ping_type="role", role_id=77, **self.kw).startswith("<@&77> "))
        self.assertEqual(ta.format_message(None, ping_type="none", role_id=None, **self.kw), "**Alice** is live on Twitch!")
        self.assertEqual(ta.format_message("{title} {ping} {game}", ping_type="here", role_id=None, **self.kw), "T @here G")

    def test_allowed_mentions(self):
        from cogs.creator_alerts import allowed_mentions_for as am
        self.assertTrue(am("everyone", None).everyone)
        self.assertTrue(am("here", None).everyone)
        self.assertFalse(am("none", None).everyone)
        r = am("role", 77)
        self.assertFalse(r.everyone)
        self.assertEqual([x.id for x in r.roles], [77])

    def test_embeds(self):
        e = ta.live_embed(name="A", login="a", title="t", game="g", viewers=1234, thumbnail="u")
        self.assertEqual(e.url, "https://www.twitch.tv/a")
        self.assertEqual(e.image.url, "u")
        self.assertIn("1,234", e.fields[1].value)
        d = ta.ended_embed(name="A", login="a", title="t", game="g", started_at="2026-12-03T00:00:00Z", ended_at=ta.parse_twitch_time("2026-12-03T02:05:00Z").timestamp())
        self.assertIn("2h 5m", d.description)
        self.assertEqual(ta.thumbnail_url("https://x/{width}x{height}.jpg", 10, 5), "https://x/10x5.jpg")


class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = Database(os.path.join(self.tmp, "t.db"))
        await self.db.setup()
        self.chan = FakeChannel(10)
        self.guild = FakeGuild(5, [self.chan, FakeChannel(11, "general")])
        self.guilds = {5: self.guild}
        self.bot = types.SimpleNamespace(db=self.db, get_guild=lambda i: self.guilds.get(i))
        self.cog = ta.TwitchAlerts.__new__(ta.TwitchAlerts)
        self.cog.bot = self.bot
        self.cog.api = FakeAPI()
        await self.db.db.executescript(ta.SCHEMA)

    async def asyncTearDown(self):
        await self.db.db.close()

    async def poll(self):
        links = await (await self.db.db.execute("SELECT * FROM twitch_links")).fetchall()
        live = await self.cog.api.get_streams(sorted({l["login"] for l in links}))
        settings = await self.cog.get_settings(5)
        for link in links:
            await self.cog.process_link(link, settings, live.get(link["login"]))

    async def test_link_is_per_member(self):
        link = await self.cog.link_channel(self.guild, 1, "https://twitch.tv/Alice")
        self.assertEqual((link["login"], link["display_name"], link["end_update"]), ("alice", "Alice", 1))
        with self.assertRaises(CreatorError):
            await self.cog.link_channel(self.guild, 2, "alice")  # already taken by member 1
        with self.assertRaises(CreatorError):
            await self.cog.link_channel(self.guild, 2, "nobody_here")  # not a Twitch channel
        with self.assertRaises(CreatorError):
            await self.cog.link_channel(self.guild, 2, "not a link!")
        await self.cog.link_channel(self.guild, 2, "bob")
        # Re-linking replaces the member's own entry only.
        self.cog.api.users["carol"] = {"id": "33", "display_name": "Carol"}
        await self.cog.link_channel(self.guild, 1, "carol")
        self.assertEqual([r["login"] for r in await self.cog.list_links(5)], ["bob", "carol"])
        self.assertTrue(await self.cog.remove_link(5, 1))
        self.assertFalse(await self.cog.remove_link(5, 1))
        self.assertEqual([r["login"] for r in await self.cog.list_links(5)], ["bob"])
        with self.assertRaises(CreatorError):
            await self.cog.set_end_update(5, 1, False)  # no entry of their own

    async def test_posts_once_with_mention_and_default_channel(self):
        await self.cog.save_settings(self.guild, ping_type="everyone")
        await self.cog.link_channel(self.guild, 1, "alice")
        self.cog.api.live["alice"] = stream()
        await self.poll()
        await self.poll()
        await self.poll()
        self.assertEqual(len(self.chan.sent), 1)  # creator-integration found by name, posted once
        msg = self.chan.sent[0]
        self.assertTrue(msg.content.startswith("@everyone "))
        self.assertTrue(self.chan.mentions[0].everyone)
        self.assertEqual(msg.embed.url, "https://www.twitch.tv/alice")
        self.assertIn("img/1280x720.jpg", msg.embed.image.url)

    async def test_no_post_when_linked_while_live_or_disabled(self):
        self.cog.api.live["alice"] = stream()
        await self.cog.link_channel(self.guild, 1, "alice")
        await self.poll()
        self.assertEqual(self.chan.sent, [])
        await self.cog.save_settings(self.guild, enabled=0)
        await self.cog.link_channel(self.guild, 2, "bob")
        self.cog.api.live["bob"] = stream("bob", "b1")
        await self.poll()
        self.assertEqual(self.chan.sent, [])

    async def end_flow(self, end_update: bool):
        await self.cog.link_channel(self.guild, 1, "alice")
        if not end_update:
            await self.cog.set_end_update(5, 1, False)
        self.cog.api.live["alice"] = stream()
        await self.poll()
        self.cog.api.live.clear()
        await self.poll()  # first miss: could be a blip
        self.assertEqual(self.chan.sent[0].edits, [])
        await self.poll()
        return self.chan.sent[0]

    async def test_stream_ended_update_on(self):
        msg = await self.end_flow(True)
        self.assertEqual(len(msg.edits), 1)
        self.assertIn("ended", msg.embed.description)
        self.assertEqual(msg.edits[0][2].everyone, False)
        await self.poll()
        self.assertEqual(len(msg.edits), 1)  # not edited again
        # A new stream is announced again.
        self.cog.api.live["alice"] = stream(sid="s2")
        await self.poll()
        self.assertEqual(len(self.chan.sent), 2)

    async def test_stream_ended_update_off_leaves_alert(self):
        msg = await self.end_flow(False)
        self.assertEqual(msg.edits, [])
        self.assertIn("is live on Twitch", msg.embed.author.name)
        self.assertEqual(await self.cog.live_logins(5), set())

    async def test_test_alert_never_pings(self):
        await self.cog.save_settings(self.guild, ping_type="everyone")
        s = await self.cog.get_settings(5)
        msg = await self.cog.send_test(self.guild, s, who="tester")
        self.assertIn("TEST", msg.content)
        self.assertIn("@everyone", msg.content)  # the mention text shows...
        am = self.chan.mentions[-1]
        self.assertFalse(am.everyone)  # ...but cannot ping
        self.assertFalse(am.roles)
        self.assertFalse(am.users)

    async def test_settings_validation(self):
        with self.assertRaises(CreatorError):
            await self.cog.save_settings(self.guild, ping_type="role", ping_role_id=999)
        s = await self.cog.save_settings(self.guild, ping_type="role", ping_role_id=77, message="{ping} hi {name}")
        self.assertEqual((s["ping_type"], s["ping_role_id"], s["message"]), ("role", 77, "{ping} hi {name}"))
        s = await self.cog.save_settings(self.guild, ping_type="here")
        self.assertIsNone(s["ping_role_id"])


if __name__ == "__main__":
    unittest.main()
