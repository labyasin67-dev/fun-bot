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
from cogs.anonymous import Anonymous, AnonymousModal  # noqa: E402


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


class AnonymousPostTests(unittest.IsolatedAsyncioTestCase):
    def _make_cog(self, webhook):
        bot = SimpleNamespace(db=FakeDB(), user=FakeAuthor(999))
        cog = Anonymous(bot)
        async def _fake_webhook(channel, _w=webhook):
            return _w
        cog._webhook_for = _fake_webhook  # type: ignore[assignment]
        return cog

    async def test_plain_text_no_attachments_typing_path(self):
        """Typing path: attachments=[] -> must post, not 'NoneType' error."""
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        ok, why = await cog._post_anonymous(
            FakeGuild(), FakeChannel(), FakeAuthor(), "hello world", attachments=[]
        )
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertIsNone(why)
        self.assertEqual(len(webhook.sent), 1)
        self.assertEqual(webhook.sent[0]["content"], "hello world")
        # FakeWebhook always records a "files" key; omitted means MISSING, never None.
        self.assertIs(webhook.sent[0]["files"], MISSING, "files must be omitted, never None")

    async def test_plain_text_attachments_none_dot_anon_path(self):
        """.anon path: attachments defaults to None -> must post."""
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        ok, why = await cog._post_anonymous(FakeGuild(), FakeChannel(), FakeAuthor(), "hello")
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertIsNone(why)
        self.assertEqual(len(webhook.sent), 1)

    async def test_with_image_attachment_still_sends_file(self):
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        ok, why = await cog._post_anonymous(
            FakeGuild(), FakeChannel(), FakeAuthor(), "look",
            attachments=[FakeAttachment()],
        )
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertEqual(len(webhook.sent), 1)
        files = webhook.sent[0]["files"]
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].filename, "pic.png")

    async def test_thread_plain_text(self):
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        channel = FakeChannel()
        thread = FakeThread(parent=channel)
        ok, why = await cog._post_anonymous(
            FakeGuild(), channel, FakeAuthor(), "in thread",
            attachments=[], thread=thread,
        )
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertIs(thread, webhook.sent[0]["thread"])

    async def test_fallback_without_webhook_plain_text(self):
        """No webhook perms: channel.send fallback must also not crash."""
        cog = self._make_cog(None)
        channel = FakeChannel()
        ok, why = await cog._post_anonymous(
            FakeGuild(), channel, FakeAuthor(), "fallback", attachments=[]
        )
        self.assertTrue(ok, f"expected success, got why={why!r}")
        self.assertEqual(len(channel.sent), 1)
        self.assertIn("Anonymous User #4821", channel.sent[0]["text"])

    async def test_modal_button_path(self):
        """Button -> modal submit: must reply 'Sent anonymously', not 'Couldn't post'.

        The confirmation must also carry a Send-another button (as its view),
        so the user can send another anonymous message without hunting for
        the pinned control message.
        """
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        guild = FakeGuild()
        channel = FakeChannel()
        guild.add_channel(channel)
        modal = AnonymousModal(cog, guild_id=guild.id, channel_id=channel.id)
        modal.message_input = TextInput(label="Message")
        modal.message_input.value = "hello from modal"
        interaction = FakeInteraction(guild, channel, FakeAuthor())
        await modal.on_submit(interaction)
        self.assertEqual(len(interaction.response.sent), 1)
        content, kwargs = interaction.response.sent[0]
        self.assertTrue(content.startswith("Sent anonymously ✅"), content)
        self.assertIn("nobody can see who sent it", content)
        view = kwargs.get("view")
        self.assertIsNotNone(view, "confirmation must carry a Send-another view")
        self.assertTrue(kwargs.get("ephemeral"))
        self.assertEqual(len(webhook.sent), 1)


if __name__ == "__main__":
    unittest.main()
