"""Regression tests for the production crash in cogs/sessions.py send_dest.

2026-11-28 deploy log:
    File "/app/cogs/sessions.py", line 232, in send_dest
      return await dest.send(view=text_layout(**kwargs))
    NameError: name 'text_layout' is not defined

send_dest (and refuse_if_busy) used bare `text_layout` with only a
function-local import inside clean_send_kwargs, so any game menu / game
start crashed. These tests exercise every send_dest branch with fakes.
Runs under tests/run_stub_tests.py (discord is stubbed there).
"""

import asyncio
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import V2Card  # noqa: E402

from cogs import sessions  # noqa: E402


def view_text(view) -> str:
    parts: list[str] = []

    def walk(item):
        txt = getattr(item, "content", None)
        if isinstance(txt, str):
            parts.append(txt)
        for child in getattr(item, "children", []) or []:
            walk(child)

    walk(view)
    return "\n".join(parts)


class FakeDest:
    """A Context-like dest (not an Interaction): has .send and .channel."""

    def __init__(self):
        self.channel = types.SimpleNamespace(id=1)
        self.sent: list[dict] = []

    async def send(self, *args, **kwargs):
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=99)


class FakeResponse:
    def __init__(self, done: bool):
        self._done = done
        self.sent: list[dict] = []

    def is_done(self):
        return self._done

    async def send_message(self, *args, **kwargs):
        self.sent.append(kwargs)


class FakeFollowup:
    def __init__(self):
        self.sent: list[dict] = []

    async def send(self, *args, **kwargs):
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=98)


class FakeInteraction:
    """Interaction-like dest. sessions.send_dest checks isinstance(dest, discord.Interaction)."""

    def __init__(self, done: bool):
        import discord

        # sessions.py does isinstance(dest, discord.Interaction); the stub
        # Interaction is a plain class, so subclass it for the fake.
        class _Ix(discord.Interaction):
            async def original_response(self):
                return types.SimpleNamespace(id=97)

        self.__class__ = _Ix
        self.response = FakeResponse(done)
        self.followup = FakeFollowup()
        self.channel = types.SimpleNamespace(id=1)



class FakeSessions:
    def __init__(self, existing):
        self._existing = existing

    def get(self, channel_id):
        return self._existing


class SendDestTests(unittest.IsolatedAsyncioTestCase):
    async def test_plain_dest_sends_card_as_view(self):
        dest = FakeDest()
        card = V2Card(title="Games", description="Pick a game")
        await sessions.send_dest(dest, embed=card)
        self.assertEqual(len(dest.sent), 1)
        text = view_text(dest.sent[0]["view"])
        self.assertIn("Games", text)
        self.assertIn("Pick a game", text)

    async def test_interaction_not_done_uses_response(self):
        dest = FakeInteraction(done=False)
        card = V2Card(title="Games", description="Pick a game")
        msg = await sessions.send_dest(dest, embed=card)
        self.assertEqual(len(dest.response.sent), 1)
        self.assertEqual(len(dest.followup.sent), 0)
        self.assertIn("Pick a game", view_text(dest.response.sent[0]["view"]))
        self.assertEqual(msg.id, 97)

    async def test_interaction_done_uses_followup(self):
        dest = FakeInteraction(done=True)
        card = V2Card(title="Games", description="Pick a game")
        await sessions.send_dest(dest, embed=card)
        self.assertEqual(len(dest.response.sent), 0)
        self.assertEqual(len(dest.followup.sent), 1)
        self.assertIn("Pick a game", view_text(dest.followup.sent[0]["view"]))

    async def test_content_only_sends_text_layout(self):
        dest = FakeDest()
        await sessions.send_dest(dest, content="Hello there")
        self.assertEqual(len(dest.sent), 1)
        self.assertIn("Hello there", view_text(dest.sent[0]["view"]))


class RefuseIfBusyTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_existing_game_returns_false(self):
        ctx = FakeDest()
        bot = types.SimpleNamespace(game_sessions=FakeSessions(None))
        self.assertFalse(await sessions.refuse_if_busy(ctx, bot))
        self.assertEqual(ctx.sent, [])

    async def test_existing_game_interaction_done_uses_followup(self):
        ctx = FakeInteraction(done=True)
        bot = types.SimpleNamespace(game_sessions=FakeSessions(object()))
        self.assertTrue(await sessions.refuse_if_busy(ctx, bot))
        self.assertEqual(len(ctx.followup.sent), 1)
        self.assertIn("already a game running", view_text(ctx.followup.sent[0]["view"]))



class SendDestFileTests(unittest.IsolatedAsyncioTestCase):
    async def test_ephemeral_dropped_for_plain_dest(self):
        dest = FakeDest()
        card = V2Card(title="Hi", description="there")
        await sessions.send_dest(dest, embed=card, ephemeral=True)
        self.assertNotIn("ephemeral", dest.sent[0])
    async def test_file_passes_through(self):
        dest = FakeDest()
        card = V2Card(title="Hi", description="there")
        marker = object()
        await sessions.send_dest(dest, embed=card, file=marker)
        self.assertIs(dest.sent[0].get("file"), marker)


class SendFileMessageTests(unittest.IsolatedAsyncioTestCase):
    async def test_plain_dest_sends_bare_file(self):
        dest = FakeDest()
        marker = object()
        await sessions.send_file_message(dest, marker)
        self.assertIs(dest.sent[0].get("file"), marker)
        self.assertNotIn("view", dest.sent[0])
    async def test_interaction_not_done_uses_response(self):
        dest = FakeInteraction(done=False)
        marker = object()
        await sessions.send_file_message(dest, marker)
        self.assertIs(dest.response.sent[0].get("file"), marker)
    async def test_interaction_done_uses_followup(self):
        dest = FakeInteraction(done=True)
        marker = object()
        await sessions.send_file_message(dest, marker)
        self.assertIs(dest.followup.sent[0].get("file"), marker)


class ToEmbedTests(unittest.TestCase):
    def test_to_embed_copies_content(self):
        card = V2Card(title="Flag", description="Which country?", color=0x123456)
        card.set_footer(text="Started by Host")
        card.set_image(url="attachment://bd.png")
        card.add_field(name="Hint", value="Starts with B.", inline=False)
        card.set_author(name="Host", icon_url="https://example.com/a.png")
        emb = card.to_embed()
        self.assertEqual(emb.title, "Flag")
        self.assertEqual(emb.description, "Which country?")
        self.assertEqual(emb.footer.text, "Started by Host")
        self.assertEqual(emb.image.url, "attachment://bd.png")
        self.assertEqual(len(emb.fields), 1)
        self.assertEqual(emb.fields[0].name, "Hint")
        self.assertEqual(emb.author.name, "Host")


class SendDestV1Tests(unittest.IsolatedAsyncioTestCase):
    async def test_v1_sends_embed_not_view(self):
        dest = FakeDest()
        card = V2Card(title="Flag", description="Which country?")
        await sessions.send_dest(dest, embed=card, v1=True)
        self.assertEqual(len(dest.sent), 1)
        self.assertIn("embed", dest.sent[0])
        self.assertNotIn("view", dest.sent[0])
        self.assertEqual(dest.sent[0]["embed"].title, "Flag")

    async def test_v1_passes_files_through(self):
        dest = FakeDest()
        card = V2Card(title="Flag", description="Which country?")
        marker = object()
        await sessions.send_dest(dest, embed=card, files=[marker], v1=True)
        self.assertIs(dest.sent[0].get("files")[0], marker)
        self.assertIn("embed", dest.sent[0])

    async def test_v2_still_sends_view(self):
        dest = FakeDest()
        card = V2Card(title="Games", description="Pick a game")
        await sessions.send_dest(dest, embed=card)
        self.assertIn("view", dest.sent[0])
        self.assertNotIn("embed", dest.sent[0])


class EndGameMessageV1Tests(unittest.IsolatedAsyncioTestCase):
    async def test_v1_posts_result_as_embed(self):
        class FakeChannel:
            def __init__(self):
                self.sent = []
            async def send(self, *a, **k):
                self.sent.append(k)
        class FakeMessage:
            def __init__(self, channel):
                self.channel = channel
            async def edit(self, *a, **k):
                pass
        channel = FakeChannel()
        message = FakeMessage(channel)
        card = V2Card(title="Flag", description="Nobody got it.")
        await sessions.end_game_message(message, card, v1=True)
        self.assertEqual(len(channel.sent), 1)
        self.assertIn("embed", channel.sent[0])
        self.assertNotIn("view", channel.sent[0])
        self.assertEqual(channel.sent[0]["embed"].title, "Flag")

if __name__ == "__main__":
    unittest.main()
