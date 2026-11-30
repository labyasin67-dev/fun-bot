"""Reproduction / regression test for:
    "Couldn't post: 'NoneType' object is not iterable"
when sending an anonymous message (typing, modal button, or .anon)
with no attachment.

Root cause: ``_post_anonymous`` passed ``files=files or None`` to
``webhook.send``. In discord.py >= 2.4 ``Webhook.send`` forwards to the
shared ``handle_message_parameters``, which does::

    if attachments is MISSING:
        attachments = files          # <- files=None  =>  attachments=None
    if attachments is not MISSING:
        for attachment in attachments:   # <- TypeError: 'NoneType' not iterable

So every plain-text anonymous message (no attachment) crashed, while
messages WITH an attachment worked (``files`` was a non-empty list).
The fake webhook below reproduces that exact discord.py behaviour, so
this test fails on the buggy code and passes on the fixed code.
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

# --------------------------------------------------------------------------
# Minimal discord stub (only what cogs.anonymous needs at import time).
# --------------------------------------------------------------------------
discord_stub = types.ModuleType("discord")
discord_stub.__path__ = []


class _MISSING:
    def __bool__(self):
        return False

    def __repr__(self):
        return "MISSING"


MISSING = _MISSING()
discord_stub.MISSING = MISSING


class _Base:
    def __init__(self, *a, **k):
        for key, val in k.items():
            setattr(self, key, val)


class AllowedMentions(_Base):
    def __init__(self, *, everyone=True, users=True, roles=True, replied_user=True):
        self.everyone = everyone
        self.users = users
        self.roles = roles
        self.replied_user = replied_user


discord_stub.AllowedMentions = AllowedMentions


class File(_Base):
    def __init__(self, fp=None, filename=None, *, spoiler=False, description=None):
        self.fp = fp
        self.filename = filename
        self.spoiler = spoiler
        self.description = description


discord_stub.File = File


class TextChannel(_Base):
    pass


class Thread(_Base):
    pass


discord_stub.TextChannel = TextChannel
discord_stub.Thread = Thread


class ButtonStyle:
    primary = 1
    secondary = 2
    success = 3
    danger = 4
    link = 5


discord_stub.ButtonStyle = ButtonStyle


class TextStyle:
    short = 1
    paragraph = 2


discord_stub.TextStyle = TextStyle

ui = types.ModuleType("discord.ui")


class View:
    def __init__(self, *, timeout=None):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class Modal:
    def __init_subclass__(cls, title=None, **kw):
        super().__init_subclass__()
        cls._modal_title = title

    def __init__(self, *a, **k):
        self.children = []


class TextInput:
    def __init__(self, *, label=None, style=None, placeholder=None, default=None,
                 required=True, min_length=None, max_length=None, custom_id=None):
        self.label = label
        self.style = style
        self.placeholder = placeholder
        self.required = required
        self.value = default if default is not None else ""


def _decorator(*a, **k):
    def wrap(f):
        return f
    return wrap


ui.View = View
ui.Modal = Modal
ui.TextInput = TextInput
ui.button = _decorator
ui.select = _decorator
discord_stub.ui = ui

ext = types.ModuleType("discord.ext")
ext.__path__ = []
commands = types.ModuleType("discord.ext.commands")


class Cog:
    def __init__(self, bot=None, *a, **k):
        self.bot = bot

    @classmethod
    def listener(cls, name=None):
        def wrap(f):
            return f
        return wrap


commands.Cog = Cog
commands.command = _decorator
commands.group = _decorator
commands.hybrid_command = _decorator
commands.guild_only = _decorator
commands.has_permissions = _decorator
commands.has_guild_permissions = _decorator
commands.bot_has_permissions = _decorator
commands.check = _decorator
commands.cooldown = _decorator
ext.commands = commands

sys.modules["discord"] = discord_stub
sys.modules["discord.ui"] = ui
sys.modules["discord.ext"] = ext
sys.modules["discord.ext.commands"] = commands

utils_stub = types.ModuleType("utils")
utils_stub.COLOR = 0x5865F2
utils_stub.DANGER = 0xED4245
utils_stub.SUCCESS = 0x57F287


class _Embed:
    def __init__(self, *a, **k):
        pass

    def to_embed(self):
        return self

    def to_layout(self):
        return self

    def add_field(self, *a, **k):
        return self


utils_stub.embed = lambda *a, **k: _Embed()
sys.modules["utils"] = utils_stub

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs.anonymous import Anonymous, AnonymousModal, _SendAnotherView  # noqa: E402


# --------------------------------------------------------------------------
# Fake discord.py >= 2.4 webhook: reproduces handle_message_parameters.
# --------------------------------------------------------------------------
class FakeMessage:
    def __init__(self, message_id=123):
        self.id = message_id


class FakeWebhook:
    """Webhook whose send() behaves like real discord.py 2.4+.

    ``handle_message_parameters`` defaults ``attachments`` to MISSING,
    then sets ``attachments = files`` when it is MISSING, then iterates
    ``attachments``. Passing ``files=None`` therefore raises exactly::

        TypeError: 'NoneType' object is not iterable
    """

    def __init__(self):
        self.sent = []

    async def send(self, content=MISSING, *, files=MISSING, **kwargs):
        attachments = files  # attachments was MISSING, so attachments = files
        if attachments is not MISSING:
            for _attachment in attachments:  # <-- crashes when files is None
                pass
        self.sent.append({"content": content, "files": files, **kwargs})
        return FakeMessage(123)


class FakeDB:
    def __init__(self):
        self.logged = []
        self.marked = []
        self.settings = None

    async def get_anon_settings(self, guild_id, channel_id):
        return self.settings

    async def anon_slowmode_remaining(self, guild_id, channel_id, user_id, now=None):
        return 0.0

    async def get_or_create_anon_identity(self, guild_id, channel_id, user_id, now=None):
        return (4821, 0, 0.0)

    async def log_anon_message(self, guild_id, channel_id, message_id, user_id, anon_number, preview):
        self.logged.append((message_id, user_id, anon_number))

    async def mark_anon_posted(self, guild_id, channel_id, user_id, now=None):
        self.marked.append(user_id)

    async def get_anon_message_owner(self, guild_id, channel_id, message_id):
        return None


class FakeChannel(TextChannel):
    def __init__(self, channel_id=22):
        self.id = channel_id
        self.sent = []

    async def send(self, text, **kwargs):
        # Channel.send goes through the same handle_message_parameters,
        # so a files=None here would crash the same way.
        files = kwargs.get("files", MISSING)
        attachments = files
        if attachments is not MISSING:
            for _a in attachments:
                pass
        self.sent.append({"text": text, **kwargs})
        return FakeMessage(456)


class FakeThread(Thread):
    def __init__(self, thread_id=33, parent=None):
        self.id = thread_id
        self.parent = parent
        self.sent = []

    async def send(self, text, **kwargs):
        files = kwargs.get("files", MISSING)
        attachments = files
        if attachments is not MISSING:
            for _a in attachments:
                pass
        self.sent.append({"text": text, **kwargs})
        return FakeMessage(789)


class FakeGuild:
    def __init__(self, guild_id=11):
        self.id = guild_id
        self._channels = {}

    def add_channel(self, channel):
        self._channels[channel.id] = channel

    def get_channel(self, channel_id):
        return self._channels.get(channel_id)


class FakeAuthor:
    def __init__(self, user_id=99):
        self.id = user_id


class FakeAttachment:
    def __init__(self, content_type="image/png", filename="pic.png", data=b"fake-bytes"):
        self.content_type = content_type
        self.filename = filename
        self._data = data

    async def read(self):
        return self._data


class FakeInteractionResponse:
    def __init__(self):
        self.sent = []

    async def send_message(self, content, **kwargs):
        # Keep kwargs: the modal confirmation carries view= + ephemeral=,
        # and the test asserts the Send-another button is attached.
        self.sent.append((content, kwargs))

    async def send_modal(self, modal):
        self.sent.append(("modal", modal))


class FakeInteraction:
    def __init__(self, guild, channel, user):
        self.guild = guild
        self.channel = channel
        self.user = user
        self.response = FakeInteractionResponse()




# ---------------------------------------------------------------------------
# Control-message fakes.
#
# The discord stub's View does not populate .children from @button
# decorators, so FakeControlChannel.send() simulates what real Discord
# does: a message sent with a view carries that view's buttons in
# .components. That is the whole point under test -- _ensure must look at
# the button, not just the title.
# ---------------------------------------------------------------------------

def _button_components():
    return [SimpleNamespace(children=[
        SimpleNamespace(label="\u2709\ufe0f Send anonymously", custom_id="anon:send"),
    ])]


class FakeControlMessage:
    def __init__(self, message_id, *, author_id=999, with_button=True, channel=None):
        self.id = message_id
        self.author = SimpleNamespace(id=author_id, bot=(author_id == 999))
        self.embeds = [SimpleNamespace(title="\U0001f47b Anonymous channel")]
        self.content = ""
        self.components = _button_components() if with_button else []
        self.pinned = False
        self.channel = channel
        self.deleted = False
        self.edited = None
        self.edit_should_fail = False

    async def delete(self):
        self.deleted = True
        if self.channel is not None:
            self.channel._pins = [m for m in self.channel._pins if m is not self]
            self.channel._history = [m for m in self.channel._history if m is not self]

    async def edit(self, **kwargs):
        if self.edit_should_fail:
            raise RuntimeError("edit failed")
        self.edited = kwargs
        if "embed" in kwargs and kwargs["embed"] is not None:
            self.embeds = [kwargs["embed"]]
        if "view" in kwargs and kwargs["view"] is not None:
            self.components = _button_components()

    async def pin(self):
        self.pinned = True
        if self.channel is not None and self not in self.channel._pins:
            self.channel._pins.append(self)


class FakeControlChannel(TextChannel):
    """A channel that behaves like a real one for pins/history/send."""

    def __init__(self, channel_id=22, guild_id=11):
        self.id = channel_id
        self.guild = SimpleNamespace(id=guild_id)
        self._pins = []
        self._history = []
        self.sent = []
        self._next_id = 1000

    def add_existing(self, msg):
        msg.channel = self
        self._history.append(msg)
        return msg

    async def pins(self):
        return list(self._pins)

    def history(self, limit=50):
        async def _gen():
            for m in list(self._history)[-limit:]:
                yield m
        return _gen()

    async def send(self, text=None, **kwargs):
        self._next_id += 1
        msg = FakeControlMessage(self._next_id, channel=self)
        if "embed" in kwargs and kwargs["embed"] is not None:
            msg.embeds = [kwargs["embed"]]
        if "view" in kwargs and kwargs["view"] is not None:
            msg.components = _button_components()
        if text is not None:
            msg.content = text
        self.sent.append(msg)
        self._history.append(msg)
        return msg


class FakeControlDB:
    def __init__(self, *, bump_control=1):
        self.bump_control = bump_control
        self.logged = []
        self.marked = []

    async def get_anon_settings(self, guild_id, channel_id):
        return {"allow_links": 1, "allow_images": 1, "slowmode_seconds": 5,
                "modal_only": 0, "bump_control": self.bump_control}

    async def anon_slowmode_remaining(self, guild_id, channel_id, user_id, now=None):
        return 0.0

    async def get_or_create_anon_identity(self, guild_id, channel_id, user_id, now=None):
        return (4821, 0, 0.0)

    async def log_anon_message(self, guild_id, channel_id, message_id, user_id, anon_number, preview):
        self.logged.append((message_id, user_id, anon_number))

    async def mark_anon_posted(self, guild_id, channel_id, user_id, now=None):
        self.marked.append(user_id)

    async def get_anon_message_owner(self, guild_id, channel_id, message_id):
        return None


class AnonymousControlTests(unittest.IsolatedAsyncioTestCase):
    def _make_cog(self, *, bump_control=1, webhook=None):
        bot = SimpleNamespace(db=FakeControlDB(bump_control=bump_control), user=FakeAuthor(999))
        cog = Anonymous(bot)
        async def _fake_webhook(channel, _w=webhook):
            return _w
        cog._webhook_for = _fake_webhook  # type: ignore[assignment]
        return cog

    def _seed(self, channel, message_id, *, with_button=True, author_id=999, pinned=True):
        msg = FakeControlMessage(message_id, author_id=author_id, with_button=with_button, channel=channel)
        channel.add_existing(msg)
        if pinned:
            channel._pins.append(msg)
            msg.pinned = True
        return msg

    async def test_ensure_posts_exactly_one_when_none(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        await cog._ensure_control_message(channel)
        self.assertEqual(len(channel.sent), 1)
        self.assertEqual(len(channel._pins), 1)
        self.assertTrue(cog._control_message_has_button(channel.sent[0]))

    async def test_ensure_keeps_existing_with_button_no_duplicate(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        existing = self._seed(channel, 100, with_button=True)
        await cog._ensure_control_message(channel)
        self.assertEqual(channel.sent, [])
        self.assertFalse(existing.deleted)
        self.assertEqual(len(channel._pins), 1)

    async def test_ensure_dedups_keeps_newest(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        older = self._seed(channel, 100, with_button=True)
        newer = self._seed(channel, 200, with_button=True)
        await cog._ensure_control_message(channel)
        self.assertEqual(channel.sent, [])
        self.assertTrue(older.deleted)
        self.assertFalse(newer.deleted)
        self.assertEqual(channel._pins, [newer])

    async def test_ensure_repairs_buttonless_in_place_no_duplicate(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        existing = self._seed(channel, 100, with_button=False)
        await cog._ensure_control_message(channel)
        self.assertEqual(channel.sent, [], "repair must not post a duplicate")
        self.assertFalse(existing.deleted)
        self.assertIsNotNone(existing.edited)
        self.assertTrue(cog._control_message_has_button(existing))

    async def test_ensure_reposts_when_repair_fails(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        existing = self._seed(channel, 100, with_button=False)
        existing.edit_should_fail = True
        await cog._ensure_control_message(channel)
        self.assertTrue(existing.deleted)
        self.assertEqual(len(channel.sent), 1)
        self.assertTrue(cog._control_message_has_button(channel.sent[0]))

    async def test_ensure_ignores_user_lookalike(self):
        cog = self._make_cog()
        channel = FakeControlChannel()
        lookalike = self._seed(channel, 100, with_button=False, author_id=123, pinned=False)
        await cog._ensure_control_message(channel)
        self.assertFalse(lookalike.deleted, "must not delete a user's message")
        self.assertEqual(len(channel.sent), 1)

    async def test_has_button_checks_components_not_title(self):
        cog = self._make_cog()
        title_only = FakeControlMessage(1, with_button=False)
        self.assertFalse(cog._control_message_has_button(title_only))
        with_button = FakeControlMessage(2, with_button=True)
        self.assertTrue(cog._control_message_has_button(with_button))

    async def test_bump_moves_control_to_bottom_when_on(self):
        cog = self._make_cog(bump_control=1)
        channel = FakeControlChannel()
        guild = FakeGuild()
        old = self._seed(channel, 100, with_button=True)
        await cog._bump_control_message(guild, channel)
        self.assertEqual(len(channel.sent), 1)
        self.assertTrue(old.deleted)
        self.assertEqual(channel._pins, [channel.sent[0]])

    async def test_bump_does_nothing_when_off(self):
        cog = self._make_cog(bump_control=0)
        channel = FakeControlChannel()
        guild = FakeGuild()
        old = self._seed(channel, 100, with_button=True)
        await cog._bump_control_message(guild, channel)
        self.assertEqual(channel.sent, [])
        self.assertFalse(old.deleted)

    async def test_post_anonymous_bumps_control(self):
        webhook = FakeWebhook()
        cog = self._make_cog(bump_control=1, webhook=webhook)
        channel = FakeControlChannel()
        guild = FakeGuild()
        old = self._seed(channel, 100, with_button=True)
        ok, why = await cog._post_anonymous(guild, channel, FakeAuthor(), "hello", attachments=[])
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertEqual(len(webhook.sent), 1)
        self.assertTrue(old.deleted, "old control message must be replaced, not duplicated")
        self.assertEqual(len(channel.sent), 1)
        self.assertTrue(cog._control_message_has_button(channel.sent[0]))

    async def test_send_another_view_opens_modal(self):
        cog = self._make_cog()
        view = _SendAnotherView(cog=cog, guild_id=11, channel_id=22)
        interaction = FakeInteraction(FakeGuild(), FakeControlChannel(), FakeAuthor())
        await view.send_another(interaction, None)
        self.assertEqual(len(interaction.response.sent), 1)
        kind, modal = interaction.response.sent[0]
        self.assertEqual(kind, "modal")
        self.assertIsInstance(modal, AnonymousModal)
        self.assertEqual(modal.channel_id, 22)


if __name__ == "__main__":
    unittest.main()
