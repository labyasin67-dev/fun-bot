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
from cogs.anonymous import Anonymous, AnonymousAgainView, AnonymousModal  # noqa: E402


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

    async def get_feature_channels(self, guild_id, feature):
        return [22] if feature == "anonymous" else []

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

    async def get_anon_identity(self, guild_id, channel_id, user_id, now=None):
        # Return an anon identity for user 424242424242424242 (mentioned user), None for others.
        if user_id == 424242424242424242:
            return (7777, 0, 0.0)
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
        self.sent_kwargs = []

    async def send_message(self, content, **kwargs):
        self.sent.append(content)
        self.sent_kwargs.append(kwargs)

    async def send_modal(self, modal):
        self.sent.append(("modal", modal))


class FakeInteraction:
    def __init__(self, guild, channel, user, client=None):
        self.guild = guild
        self.channel = channel
        self.user = user
        self.response = FakeInteractionResponse()
        self.client = client


class FakeMessageObj:
    async def delete(self):
        pass


class FakeCtx:
    def __init__(self, guild, channel, author):
        self.guild = guild
        self.channel = channel
        self.author = author
        self.message = FakeMessageObj()
        self.sent = []
        self.sent_kwargs = []

    async def send(self, content=None, **kwargs):
        self.sent.append(content)
        self.sent_kwargs.append(kwargs)
        return None


class AnonymousPostTests(unittest.IsolatedAsyncioTestCase):
    def _make_cog(self, webhook):
        bot = SimpleNamespace(db=FakeDB(), user=FakeAuthor(999))
        cog = Anonymous(bot)

        async def _fake_webhook_for(channel, _webhook=webhook):
            return _webhook

        cog._webhook_for = _fake_webhook_for  # type: ignore[assignment]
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
        # Omitted in the real call: the fake webhook records the MISSING
        # sentinel for an omitted kwarg, never None (which discord.py 2.4+
        # would iterate and crash on).
        self.assertIs(webhook.sent[0].get("files"), MISSING, "files must be omitted, never None")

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
        """No webhook perms: refuse to post rather than leak real author via bot.send."""
        cog = self._make_cog(None)
        channel = FakeChannel()
        ok, why = await cog._post_anonymous(
            FakeGuild(), channel, FakeAuthor(), "fallback", attachments=[]
        )
        self.assertFalse(ok, f"expected failure, got ok={ok!r}")
        self.assertIn("webhook permissions", why)

    async def test_mention_swapped_with_anon_nickname(self):
        """@mentions in anonymous posts are replaced with anonymous nicknames."""
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        guild = FakeGuild()
        channel = FakeChannel()
        guild.add_channel(channel)
        # User 424242424242424242 has anon identity #7777; user 999999999999999999
        # gets an identity created on demand so the ping stays valid.
        ok, why = await cog._post_anonymous(
            FakeGuild(), channel, FakeAuthor(),
            "Hi <@!424242424242424242> and <@999999999999999999>, check <@&123456789012345678> role and @everyone",
            attachments=[],
        )
        self.assertTrue(ok, f"expected success, got why={why!r}")
        text = webhook.sent[0]["content"]
        self.assertIn("@Anonymous User #7777", text)
        self.assertIn("@Anonymous User #4821", text)  # mentioned user gets identity on demand
        self.assertIn("@role", text)  # role mention stripped
        self.assertIn("@\u200beveryone", text)  # @everyone neutralised with zero-width space
        self.assertNotIn("<@!", text)  # no raw mention syntax left
        self.assertNotIn("<@&", text)

    async def test_modal_button_path(self):
        """Button -> modal submit: must reply 'Sent anonymously', not 'Couldn't post'."""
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
        self.assertEqual(interaction.response.sent, ["Sent anonymously. ✅"])
        self.assertEqual(len(webhook.sent), 1)
        # The ephemeral reply must carry the "Send another anonymously" view.
        view = interaction.response.sent_kwargs[0].get("view")
        self.assertIsInstance(view, AnonymousAgainView)
        self.assertEqual(view.timeout, 300)
        self.assertEqual((view.guild_id, view.channel_id), (guild.id, channel.id))
        self.assertTrue(interaction.response.sent_kwargs[0].get("ephemeral"))

    async def test_modal_failure_path_has_no_button(self):
        cog = self._make_cog(None)
        # Force _post_anonymous to fail by using a channel with no webhook
        # and a broken fallback: simplest is modal-only via settings.
        cog.bot.db.settings = {"allow_links": 1, "allow_images": 1, "slowmode_seconds": 5, "modal_only": 0}
        guild = FakeGuild()
        channel = FakeChannel()
        guild.add_channel(channel)
        modal = AnonymousModal(cog, guild_id=guild.id, channel_id=channel.id)
        modal.message_input = TextInput(label="Message")
        modal.message_input.value = "hello"
        # Break posting by making _post_anonymous return failure.
        async def _fail(*a, **k):
            return False, "boom"
        cog._post_anonymous = _fail  # type: ignore[assignment]
        interaction = FakeInteraction(guild, channel, FakeAuthor())
        await modal.on_submit(interaction)
        self.assertEqual(interaction.response.sent, ["Couldn't post: boom"])
        self.assertNotIn("view", interaction.response.sent_kwargs[0])

    async def test_dot_anon_path_has_send_another_button(self):
        webhook = FakeWebhook()
        cog = self._make_cog(webhook)
        guild = FakeGuild()
        channel = FakeChannel()
        guild.add_channel(channel)
        ctx = FakeCtx(guild, channel, FakeAuthor())
        # In the stub, .anon is the plain function (hybrid_command is a no-op decorator).
        await cog.anon(ctx, text="hello from .anon")
        self.assertEqual(ctx.sent, ["Sent anonymously. ✅"])
        self.assertEqual(len(webhook.sent), 1)
        view = ctx.sent_kwargs[0].get("view")
        self.assertIsInstance(view, AnonymousAgainView)
        self.assertEqual(view.timeout, 300)
        self.assertEqual((view.guild_id, view.channel_id), (guild.id, channel.id))
        self.assertTrue(ctx.sent_kwargs[0].get("ephemeral"))

    async def test_dot_anon_failure_path_has_no_button(self):
        cog = self._make_cog(None)
        guild = FakeGuild()
        channel = FakeChannel()
        guild.add_channel(channel)
        ctx = FakeCtx(guild, channel, FakeAuthor())
        async def _fail(*a, **k):
            return False, "boom"
        cog._post_anonymous = _fail  # type: ignore[assignment]
        await cog.anon(ctx, text="hello")
        self.assertEqual(ctx.sent, ["Couldn't post: boom"])
        self.assertNotIn("view", ctx.sent_kwargs[0])

    async def test_again_view_opens_fresh_modal(self):
        cog = self._make_cog(FakeWebhook())
        view = AnonymousAgainView(cog, guild_id=11, channel_id=22)
        self.assertEqual(view.timeout, 300)
        sent = []

        class _Resp:
            async def send_modal(self, modal):
                sent.append(modal)

            async def send_message(self, *a, **k):
                pass

        interaction = FakeInteraction(FakeGuild(), FakeChannel(), FakeAuthor())
        interaction.response = _Resp()
        # Under the stub, the @button decorator is a no-op, so call the method directly.
        await view.send_another(interaction, None)
        self.assertEqual(len(sent), 1)
        self.assertEqual((sent[0].guild_id, sent[0].channel_id), (11, 22))
        self.assertIs(sent[0].cog, cog)


if __name__ == "__main__":
    unittest.main()
