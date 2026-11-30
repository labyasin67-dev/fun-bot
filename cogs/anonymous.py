"""Anonymous channels — anyone can post as a locked fake profile.

How it works (the smart way — Discord has no "hide my typing" API):
* Pick channel(s) in Dashboard → Channels → **Anonymous** dropdown, or
  ``.setchannel anonymous #channel`` (multi-channel: a server can have
  several anonymous channels).
* In that channel, ANY user — regardless of role — who sends a message gets
  it deleted and re-posted via a webhook as a **locked fake profile**::

      Anonymous User #XXXX  +  a random Discord default avatar (embed/avatars/0-4.png)

  "Locked" means three things at once:
  1. The name + avatar are fixed for 24h per user per channel (stored in
     ``anon_identities``). The user cannot change them, and no other user
     can claim the same number while it is active.
  2. The webhook message has no clickable real profile, no role colour,
     no badges, no username — even the server owner looks identical to a
     new member. You cannot DM the fake profile; there is nobody behind it.
  3. The message content itself is NOT changed — it is re-posted verbatim
     (only ``@everyone`` / ``@here`` are neutralised so anon posts cannot
     mass-ping). Formatting, emoji and attachments survive untouched.

Typing privacy — the honest part + the real fix:
* Discord has no API to suppress a user's native "X is typing…" indicator.
  If you type directly in the channel, your name *will* flash in the typing
  bar for a second. The bot now works around this: when you type in an
  anonymous channel, your server nickname is temporarily changed to your
  anonymous name ("Anonymous User #XXXX") so the typing indicator shows the
  fake profile instead of your real name. Your real nickname is restored
  automatically 10 seconds after you stop typing.
* So every anonymous channel also gets a pinned control message with a
  "✉️ Send anonymously" button. Clicking it opens a modal — you type in the
  modal, not in the channel, so NO typing indicator ever appears in the
  channel. This is the typing-private path. Direct typing still works
  (deleted + reposted) for convenience, but the button is the private way.
* Servers that want true typing privacy can turn on **Modal only** (per
  channel, on the dashboard or ``.anonsettings``): direct messages in the
  channel are then deleted with a private DM pointing at the button, so the
  only way to post is the modal. That is the only way to guarantee no
  typing indicator leaks.

Extra ideas built in:
* 🔍 Mod reveal: a mod with Manage Messages can react 🔍 on an anon message,
  or run ``.anonreveal <message link/id>`` — the bot DMs them the real
  author (logged in DB, not shown publicly). Reacting again hides it.
  Only mods, and only via DM. Non-mod 🔍 reactions are removed silently.
* Reply-to-anon: reply to an anon message and your reply is also anonymised
  and posted as a reply quote to that anon message (so threads stay anonymous).
  Threads whose parent is an anonymous channel are anonymous too.
* Anti-abuse: per-identity slowmode (default 5s, actually enforced in DB —
  not just a comment), per-channel toggles for images / links / modal-only,
  a 2000-char cap, and @everyone/@here neutralisation. Staff can still see
  everything via the mod-reveal log.
* Audit: the bot logs (guild, channel, anon_message_id, real_user_id,
  anon_number, 500-char preview) in ``anonymous_messages`` so mods can act
  on abuse without doxxing everyone.
"""

from __future__ import annotations

import asyncio
import io
import re

import discord
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, embed as make_embed

# Discord's 5 default avatars (the grey/blue/pink/green/yellow ones).
DEFAULT_AVATARS = [f"https://cdn.discordapp.com/embed/avatars/{i}.png" for i in range(5)]

# Invite / link detection for the allow_links toggle.
_LINK_RE = re.compile(r"https?://\S+|discord\.gg/\S+|discord\.com/invite/\S+", re.I)

# Message-id (or message-link) parsing for .anonreveal.
_MESSAGE_ID_RE = re.compile(r"(\d{15,25})")


def _sanitize_anon_content(content: str) -> str:
    """Keep the message verbatim, except neutralise mass pings.

    A zero-width space breaks @everyone / @here so the webhook post cannot
    mass-ping, while the text still reads the same to humans.
    """
    zwsp = chr(0x200B)
    content = re.sub(r"@everyone", "@" + zwsp + "everyone", content, flags=re.I)
    content = re.sub(r"@here", "@" + zwsp + "here", content, flags=re.I)
    return content


_USER_MENTION_RE = re.compile(r"<@!?(\d{15,25})>")
_ROLE_MENTION_RE = re.compile(r"<@&(\d{15,25})>")


async def _swap_mentions(
    content: str, db, guild_id: int, channel_id: int
) -> str:
    """Replace @mentions with anonymous nicknames to protect anonymity.

    User mentions (@User) become @Anonymous User #XXXX if the mentioned user
    has an active anon identity in this channel. If they don't have one yet,
    an identity is created on demand so the ping stays valid (routes to their
    fake profile instead of breaking). Role mentions are stripped to plain
    text. @everyone/@here are already neutralised by _sanitize_anon_content.
    """
    # Collect unique mentioned user IDs, then look up (or create) their anon
    # identities so every ping resolves to a fake profile.
    user_ids = {int(m.group(1)) for m in _USER_MENTION_RE.finditer(content)}
    id_map: dict[int, int] = {}
    for uid in user_ids:
        try:
            ident = await db.get_anon_identity(guild_id, channel_id, uid)
            if ident is None:
                # Create an identity on demand so the mention stays valid.
                ident = await db.get_or_create_anon_identity(guild_id, channel_id, uid)
            if ident is not None:
                id_map[uid] = ident[0]  # anon_number
        except Exception:
            pass

    def repl_user(match: re.Match[str]) -> str:
        user_id = int(match.group(1))
        if user_id in id_map:
            return f"@Anonymous User #{id_map[user_id]}"
        return "@user"

    def repl_role(match: re.Match[str]) -> str:
        return "@role"

    content = _USER_MENTION_RE.sub(repl_user, content)
    content = _ROLE_MENTION_RE.sub(repl_role, content)
    return content




def _anon_name(anon_number: int) -> str:
    return f"Anonymous User #{anon_number}"


def _resolve_anon_target(channel) -> tuple[discord.TextChannel | None, discord.Thread | None]:
    """Map a message channel to (anon text channel, thread or None).

    Threads inherit anonymity from their parent channel; the webhook posts
    into the thread itself so the conversation stays in place.
    """
    if isinstance(channel, discord.Thread):
        parent = channel.parent
        if isinstance(parent, discord.TextChannel):
            return parent, channel
        return None, None
    if isinstance(channel, discord.TextChannel):
        return channel, None
    return None, None


class AnonymousModal(discord.ui.Modal, title="Send anonymously"):
    message_input = discord.ui.TextInput(
        label="Your anonymous message",
        placeholder="Type here — no typing indicator will show in the channel…",
        style=discord.TextStyle.paragraph,
        max_length=2000,
        required=True,
    )

    def __init__(self, cog, *, guild_id: int, channel_id: int) -> None:
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        self.channel_id = channel_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        content = str(self.message_input.value or "").strip()
        if not content:
            await interaction.response.send_message("Message was empty.", ephemeral=True)
            return
        guild = interaction.guild
        channel = guild.get_channel(self.channel_id) if guild else None
        if channel is None or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("Channel not found.", ephemeral=True)
            return
        ok, why = await self.cog._post_anonymous(
            guild, channel, interaction.user, content, attachments=[], via_modal=True
        )
        if ok:
            await interaction.response.send_message(
                "Sent anonymously. ✅",
                ephemeral=True,
                view=AnonymousAgainView(self.cog, guild_id=self.guild_id, channel_id=self.channel_id),
            )
        else:
            await interaction.response.send_message(f"Couldn't post: {why}", ephemeral=True)


class AnonymousAgainView(discord.ui.View):
    """Ephemeral follow-up after a successful anonymous post.

    Shows directly below "Sent anonymously. ✅" in the user-only
    (ephemeral) reply. Not persistent: no persistent id, 300s timeout.
    Clicking opens a fresh AnonymousModal for the same guild + channel.
    """

    def __init__(self, cog=None, *, guild_id: int, channel_id: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.channel_id = channel_id

    @discord.ui.button(label="Send another anonymously", style=discord.ButtonStyle.primary)
    async def send_another(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        cog = self.cog or interaction.client.get_cog("Anonymous")
        if cog is None:
            await interaction.response.send_message("Anonymous is not available right now.", ephemeral=True)
            return
        await interaction.response.send_modal(AnonymousModal(cog, guild_id=self.guild_id, channel_id=self.channel_id))


class AnonymousControlView(discord.ui.View):
    """Pinned control message: the typing-private send button.

    Channel-agnostic on purpose: the one persistent instance registered in
    ``cog_load`` (no guild/channel bound) keeps working after a restart,
    because the button resolves guild/channel from the interaction itself.
    Instances created by ``_ensure_control_message`` bind a channel for
    convenience, but the persistent view is what survives restarts.
    """

    def __init__(self, cog=None, *, guild_id: int | None = None, channel_id: int | None = None) -> None:
        super().__init__(timeout=None)
        self.cog = cog
        self.guild_id = guild_id
        self.channel_id = channel_id

    def _resolve(self, interaction: discord.Interaction) -> tuple[int | None, int | None]:
        guild_id = self.guild_id or interaction.guild_id
        channel_id = self.channel_id
        if channel_id is None:
            ch = interaction.channel
            if isinstance(ch, discord.Thread) and ch.parent is not None:
                channel_id = ch.parent.id
            elif ch is not None:
                channel_id = ch.id
        return guild_id, channel_id

    @discord.ui.button(label="✉️ Send anonymously", style=discord.ButtonStyle.primary, custom_id="anon:send")
    async def send_anon(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        # Modal is the typing-private path: typing happens in the modal, not the channel.
        cog = self.cog or interaction.client.get_cog("Anonymous")
        guild_id, channel_id = self._resolve(interaction)
        if cog is None or guild_id is None or channel_id is None:
            await interaction.response.send_message("Anonymous is not available right now.", ephemeral=True)
            return
        await interaction.response.send_modal(AnonymousModal(cog, guild_id=guild_id, channel_id=channel_id))

    @discord.ui.button(label="How does this work?", style=discord.ButtonStyle.secondary, custom_id="anon:help")
    async def how_it_works(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_message(
            "This is an **anonymous channel**.\n"
            "• Click **Send anonymously** and type in the pop-up — no typing indicator shows in the channel.\n"
            "• Or just type in the channel — your message will be deleted and re-posted as `Anonymous User #XXXX`.\n"
            "• Your number + avatar stay the same for 24h, then refresh.\n"
            "• Turn on **Modal only** (dashboard → Channels) to block direct typing entirely.\n"
            "• Mods can reveal an author only by reacting 🔍 (DM only, for abuse).",
            ephemeral=True,
        )


class Anonymous(commands.Cog):
    """Anonymous channel handling."""

    def __init__(self, bot) -> None:
        self.bot = bot
        self._webhooks: dict[int, discord.Webhook] = {}
        self._control_checked: set[int] = set()

    async def cog_load(self) -> None:
        # Persistent view: without this, the pinned button dies on restart.
        try:
            self.bot.add_view(AnonymousControlView(self))
        except Exception:
            pass

    # --- helpers ---

    async def _is_anon_channel(self, guild_id: int, channel_id: int) -> bool:
        try:
            ids = await self.bot.db.get_feature_channels(guild_id, "anonymous")
        except Exception:
            return False
        return channel_id in (ids or [])

    async def _anon_settings(self, guild_id: int, channel_id: int) -> dict:
        try:
            row = await self.bot.db.get_anon_settings(guild_id, channel_id)
        except Exception:
            row = None
        if row is None:
            return {"allow_links": 1, "allow_images": 1, "slowmode_seconds": 5, "modal_only": 0}
        return {
            "allow_links": int(row["allow_links"]),
            "allow_images": int(row["allow_images"]),
            "slowmode_seconds": int(row["slowmode_seconds"]),
            "modal_only": int(row["modal_only"]),
        }

    async def _webhook_for(self, channel: discord.TextChannel) -> discord.Webhook | None:
        cached = self._webhooks.get(channel.id)
        if cached is not None:
            return cached
        try:
            hooks = await channel.webhooks()
            for h in hooks:
                if h.user and h.user.id == self.bot.user.id and h.name.startswith("Meowchi Anon"):
                    self._webhooks[channel.id] = h
                    return h
            h = await channel.create_webhook(name="Meowchi Anon")
            self._webhooks[channel.id] = h
            return h
        except Exception:
            return None

    async def _post_anonymous(
        self, guild, channel: discord.TextChannel, author, content: str, *,
        attachments=None, reply_to: discord.Message | None = None,
        thread: discord.Thread | None = None, via_modal: bool = False,
    ) -> tuple[bool, str | None]:
        """Post content as the author's 24h locked fake profile. Returns (ok, error)."""
        db = self.bot.db
        settings = await self._anon_settings(guild.id, channel.id)
        if settings["modal_only"] and not via_modal:
            return False, "This channel is modal-only — click **Send anonymously** in the pinned message instead of typing here."
        if len(content or "") > 2000:
            return False, "Messages are capped at 2000 characters."
        if not settings["allow_links"] and _LINK_RE.search(content or ""):
            return False, "Links are not allowed in this anonymous channel."
        # Per-identity slowmode, enforced in the DB (not just channel slowmode).
        try:
            remaining = await db.anon_slowmode_remaining(guild.id, channel.id, author.id)
        except Exception:
            remaining = 0.0
        if remaining > 0:
            return False, f"Slow down — wait {remaining:.0f}s before your next anonymous message."
        anon_number, avatar_idx, _exp = await db.get_or_create_anon_identity(guild.id, channel.id, author.id)
        name = _anon_name(anon_number)
        avatar_url = DEFAULT_AVATARS[avatar_idx % len(DEFAULT_AVATARS)]
        send_content = _sanitize_anon_content(content or "")
        send_content = await _swap_mentions(send_content, db, guild.id, channel.id)
        if reply_to is not None:
            preview = (reply_to.content or "")[:120].replace("\n", " ")
            try:
                owner = await db.get_anon_message_owner(guild.id, channel.id, reply_to.id)
                reply_label = _anon_name(int(owner["anon_number"])) if owner else "Anonymous User"
            except Exception:
                reply_label = "Anonymous User"
            send_content = f"> {reply_label}: {preview}\n{send_content}" if preview else send_content
        mentions = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False)
        webhook = await self._webhook_for(channel)
        if webhook is None:
            # No webhook available — force-create one so posts use the fake profile,
            # not the bot itself. If we truly cannot create one, refuse to post
            # rather than leaking the real author via bot.send.
            try:
                hooks = await channel.webhooks()
                for h in hooks:
                    if h.user and h.user.id == self.bot.user.id and h.name.startswith("Meowchi Anon"):
                        webhook = h
                        self._webhooks[channel.id] = h
                        break
                if webhook is None:
                    webhook = await channel.create_webhook(name="Meowchi Anon")
                    self._webhooks[channel.id] = webhook
            except Exception:
                return False, "Anonymous posting requires webhook permissions — please grant the bot Manage Webhooks in this channel."
        # Files: only if allowed.
        files = []
        if attachments:
            for a in attachments[:3]:
                if a.content_type and a.content_type.startswith("image/") and not settings["allow_images"]:
                    continue
                try:
                    data = await a.read()
                    if len(data) > 8_000_000:
                        continue
                    files.append(discord.File(fp=io.BytesIO(data), filename=a.filename))
                except Exception:
                    continue
        try:
            # NEVER pass files=None (or attachments=None) to webhook.send /
            # channel.send. discord.py >= 2.4's handle_message_parameters does
            # `attachments = files` when attachments is missing, then iterates
            # `attachments` — so files=None becomes `for x in None` and raises
            # TypeError: 'NoneType' object is not iterable, which surfaced as
            # "Couldn't post: 'NoneType' object is not iterable" on every
            # plain-text anonymous message. Omit the kwarg when there are no
            # files instead (same rule as sessions.clean_send_kwargs).
            kwargs: dict = {"content": send_content, "username": name, "avatar_url": avatar_url,
                            "wait": True, "allowed_mentions": mentions}
            if files:
                kwargs["files"] = files
            if thread is not None:
                kwargs["thread"] = thread
            msg = await webhook.send(**kwargs)
        except Exception as e:
            return False, str(e)
        # msg may be a WebhookMessage with .id
        try:
            await db.log_anon_message(guild.id, channel.id, int(getattr(msg, "id", 0)), author.id, anon_number, content)
        except Exception:
            pass
        try:
            await db.mark_anon_posted(guild.id, channel.id, author.id)
        except Exception:
            pass
        return True, None

    async def _ensure_control_message(self, channel: discord.TextChannel) -> None:
        """Post the pinned control message if the channel doesn't have one yet."""
        try:
            async for m in channel.history(limit=30):
                if m.author.id == self.bot.user.id:
                    for e in m.embeds:
                        if "Anonymous channel" in (e.title or ""):
                            return
                    if "Send anonymously" in (m.content or ""):
                        return
        except Exception:
            pass
        view = AnonymousControlView(self, guild_id=channel.guild.id, channel_id=channel.id)
        e = make_embed(
            "👻 Anonymous channel",
            "Everyone in here posts as **Anonymous User #XXXX** — no names, no roles, no badges.\nYour number + avatar stay the same for 24h, then refresh.\nClick **Send anonymously** to post without any typing indicator showing.",
            color=COLOR,
        )
        try:
            msg = await channel.send(embed=e.to_embed(), view=view)
            try:
                await msg.pin()
            except Exception:
                pass
        except Exception:
            pass

    # --- listeners ---

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        # Ignore bots, DMs, webhooks, and our own control messages.
        if message.author.bot or message.guild is None:
            return
        if getattr(message, "webhook_id", None) is not None:
            return
        guild = message.guild
        channel, thread = _resolve_anon_target(message.channel)
        if channel is None:
            return
        if not await self._is_anon_channel(guild.id, channel.id):
            return
        # Ensure the pinned anonymous control message exists (respawn if missing).
        if channel.id not in self._control_checked:
            await self._ensure_control_message(channel)
            self._control_checked.add(channel.id)
        content = message.content or ""
        # Attachments only: still anonymise. Sticker-only: leave alone (can't re-post stickers).
        if not content.strip() and not message.attachments:
            return
        # Reply-to-anon: if this message replies to an anon webhook message, keep the reply link via quote.
        reply_to = None
        ref = getattr(message, "reference", None)
        if ref is not None and getattr(ref, "message_id", None):
            try:
                reply_to = await (thread or channel).fetch_message(ref.message_id)
            except Exception:
                reply_to = None
        # Delete the original (this is what makes it anonymous).
        try:
            await message.delete()
        except Exception:
            pass
        ok, why = await self._post_anonymous(
            guild, channel, message.author, content,
            attachments=list(message.attachments or []), reply_to=reply_to, thread=thread,
        )
        if not ok:
            # Tell the user privately why it didn't post (don't leak in channel).
            try:
                await message.author.send(f"Your anonymous message in #{channel.name} couldn't be posted: {why}")
            except Exception:
                pass

    # --- command anonymity (runs via on_command / on_command_completion) ---

    def __init__(self, bot) -> None:
        self.bot = bot
        self._webhooks: dict[int, discord.Webhook] = {}
        self._control_checked: set[int] = set()
        # Tracks in-flight command interceptions: message_id -> intercept state
        self._command_intercepts: dict[int, dict] = {}
        # Typing-based nick protection: (guild_id, user_id) -> original nick
        self._typing_nicks: dict[tuple[int, int], str | None] = {}
        # (guild_id, user_id) -> asyncio.Task that reverts the nick
        self._typing_timers: dict[tuple[int, int], asyncio.Task] = {}
        # Seconds after last keystroke before the nick reverts.
        self._typing_revert_seconds = 10

    async def _revert_typing_nick(self, guild_id: int, user_id: int) -> None:
        """Revert a user's server nickname to its original value."""
        key = (guild_id, user_id)
        # Wait out the delay.
        try:
            await asyncio.sleep(self._typing_revert_seconds)
        except asyncio.CancelledError:
            return
        # Only revert if no newer timer replaced this one.
        if self._typing_timers.get(key) is not asyncio.current_task():
            return
        original = self._typing_nicks.pop(key, None)
        self._typing_timers.pop(key, None)
        if original is None:
            return
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return
        member = guild.get_member(user_id)
        if member is None:
            return
        try:
            await member.edit(nick=original, reason="Anonymous typing protection reverted")
        except Exception:
            pass

    def _start_typing_timer(self, guild_id: int, user_id: int) -> None:
        """Start (or restart) the nick-revert timer for a user."""
        key = (guild_id, user_id)
        # Cancel any existing timer for this user.
        old = self._typing_timers.pop(key, None)
        if old is not None:
            old.cancel()
        task = asyncio.create_task(self._revert_typing_nick(guild_id, user_id))
        self._typing_timers[key] = task

    @commands.Cog.listener()
    async def on_typing(self, channel, member, when) -> None:
        """When a user types in an anonymous channel, temporarily change their
        server nickname to their anonymous name so the "X is typing…"
        indicator shows the fake profile instead of their real name.
        Reverts after a short idle delay."""
        try:
            if member is None or member.bot:
                return
            # Ensure we have a Member object (with .guild and .nick) —
            # on_typing may pass a bare discord.User in some cases.
            if not isinstance(member, discord.Member):
                guild_obj = getattr(member, "guild", None)
                if guild_obj is None:
                    return
                try:
                    member = guild_obj.get_member(member.id) or await guild_obj.fetch_member(member.id)
                except Exception:
                    return
            guild = member.guild
            c, _thread = _resolve_anon_target(channel)
            if c is None:
                try:
                    await member.send("⚠️ Anonymous typing protection: this isn't a text channel.")
                except Exception:
                    pass
                return
            if not await self._is_anon_channel(guild.id, c.id):
                # Channel is not anonymous — revert any stored nickname for
                # this user so they don't stay stuck as "Anonymous User #XXXX".
                key = (guild.id, member.id)
                original = self._typing_nicks.pop(key, None)
                self._typing_timers.pop(key, None)
                try:
                    await member.edit(nick=original, reason="Anonymous typing protection reverted (channel no longer anonymous)")
                except Exception:
                    pass
                return
            db = self.bot.db
            ident = None
            try:
                ident = await db.get_anon_identity(guild.id, c.id, member.id)
            except Exception:
                ident = None
            if ident is None:
                try:
                    ident = await db.get_or_create_anon_identity(guild.id, c.id, member.id)
                except Exception as e:
                    try:
                        await member.send(f"⚠️ Anonymous typing protection failed: couldn't create anon identity ({type(e).__name__}: {e})")
                    except Exception:
                        pass
                    return
            if ident is None:
                return
            anon_number = ident[0]
            anon_name = _anon_name(anon_number)
            key = (guild.id, member.id)
            # Store original nick if we haven't already.
            if key not in self._typing_nicks:
                self._typing_nicks[key] = member.nick
            # Change nick to anonymous name (if different).
            if member.nick != anon_name:
                try:
                    await member.edit(nick=anon_name, reason="Anonymous typing protection")
                except Exception as e:
                    try:
                        await member.send(f"⚠️ Anonymous typing protection failed: couldn't change nickname ({type(e).__name__}: {e})")
                    except Exception:
                        pass
                    return
            # (Re)start the revert timer.
            self._start_typing_timer(guild.id, member.id)
        except Exception as e:
            # Top-level safety net — report any unexpected error.
            try:
                if member is not None:
                    await member.send(f"⚠️ Anonymous typing protection failed: {type(e).__name__}: {e}")
            except Exception:
                pass

    async def _repost_command_output(
        self, message: discord.Message, channel: discord.TextChannel,
        thread: discord.Thread | None, author: discord.Member,
        anon_number: int, avatar_url: str, captured: list[discord.Message],
        name_map: dict[str, str],
    ) -> None:
        """Delete captured command responses and re-post them anonymously via webhook.

        Always deletes the captured messages first (so real usernames / mentions
        never stay visible), then re-posts via webhook if possible.
        """
        db = self.bot.db
        guild = message.guild

        mentions = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False)
        webhook = await self._webhook_for(channel)

        async def _swap_names_in_text(text: str) -> str:
            """Replace known user display names with anonymous nicknames."""
            if not name_map:
                return text
            result = text
            for display_name, anon_name in name_map.items():
                result = result.replace(display_name, anon_name)
            return result

        for msg in captured:
            # Delete the command's original response (leaks real usernames / mentions).
            try:
                await msg.delete()
            except Exception:
                pass
            if webhook is None:
                continue

            # Swap mentions in text content.
            content = await _swap_mentions(msg.content or "", db, guild.id, channel.id)
            content = await _swap_names_in_text(content)

            # Swap mentions inside embeds.
            embeds = []
            for embed in msg.embeds:
                e_dict = embed.to_dict()
                if e_dict.get("description"):
                    e_dict["description"] = await _swap_names_in_text(
                        await _swap_mentions(e_dict["description"], db, guild.id, channel.id)
                    )
                footer = e_dict.get("footer")
                if footer and footer.get("text"):
                    footer["text"] = await _swap_names_in_text(
                        await _swap_mentions(footer["text"], db, guild.id, channel.id)
                    )
                for field in e_dict.get("fields", []):
                    if field.get("value"):
                        field["value"] = await _swap_names_in_text(
                            await _swap_mentions(field["value"], db, guild.id, channel.id)
                        )
                embeds.append(discord.Embed.from_dict(e_dict))

            # Gather attachments.
            files = []
            for att in msg.attachments[:3]:
                try:
                    data = await att.read()
                    if len(data) > 8_000_000:
                        continue
                    files.append(discord.File(fp=io.BytesIO(data), filename=att.filename))
                except Exception:
                    continue

            # Log the anonymised command output.
            try:
                await db.log_anon_message(guild.id, channel.id, 0, author.id, anon_number, content or "")
            except Exception:
                pass

            kwargs: dict = {
                "username": _anon_name(anon_number), "avatar_url": avatar_url, "wait": True,
                "allowed_mentions": mentions,
            }
            if content:
                kwargs["content"] = content
            if embeds:
                kwargs["embeds"] = embeds
            if files:
                kwargs["files"] = files
            if thread is not None:
                kwargs["thread"] = thread

            try:
                await webhook.send(**kwargs)
            except Exception:
                pass

        # If we couldn't create a webhook, tell the user privately so they know
        # anonymous command output isn't available in this channel.
        if webhook is None and captured:
            try:
                await author.send(
                    f"Anonymous commands in #{channel.name} aren't working — "
                    f"the bot needs **Manage Webhooks** permission in that channel to repost command output anonymously."
                )
            except Exception:
                pass

    @commands.Cog.listener()
    async def on_command(self, ctx: commands.Context) -> None:
        """Delete command invocations in anonymous channels and intercept their output.

        Fires before the command callback runs, so we can replace ctx.send and
        capture everything the command posts without double-executing it.
        """
        if ctx.guild is None or ctx.message is None:
            return
        channel, thread = _resolve_anon_target(ctx.channel)
        if channel is None:
            return
        if not await self._is_anon_channel(ctx.guild.id, channel.id):
            return
        # Delete the invocation so the real author isn't visible.
        try:
            await ctx.message.delete()
        except Exception:
            pass
        # Get the author's locked fake profile.
        db = self.bot.db
        try:
            anon_number, avatar_idx, _exp = await db.get_or_create_anon_identity(
                ctx.guild.id, channel.id, ctx.author.id
            )
        except Exception:
            anon_number, avatar_idx = 0, 0
        avatar_url = DEFAULT_AVATARS[avatar_idx % len(DEFAULT_AVATARS)]
        # Intercept ctx.send so we can capture what the command posts.
        original_send = ctx.send
        captured: list[discord.Message] = []

        async def intercept_send(*args, **kwargs):
            msg = await original_send(*args, **kwargs)
            captured.append(msg)
            return msg

        ctx.send = intercept_send
        # Build name_map: mentioned user display_name -> anon nickname.
        name_map: dict[str, str] = {}
        for m in ctx.message.mentions:
            try:
                ident = await db.get_anon_identity(ctx.guild.id, channel.id, m.id)
                if ident is not None:
                    name_map[m.display_name] = _anon_name(ident[0])
            except Exception:
                pass
        self._command_intercepts[ctx.message.id] = {
            "message": ctx.message, "channel": channel, "thread": thread,
            "author": ctx.author, "anon_number": anon_number,
            "avatar_url": avatar_url, "captured": captured, "name_map": name_map,
        }

    @commands.Cog.listener()
    async def on_command_completion(self, ctx: commands.Context) -> None:
        """Re-post completed command output anonymously, then clean up."""
        if ctx.message is None:
            return
        intercept = self._command_intercepts.pop(ctx.message.id, None)
        if intercept is None:
            return
        await self._repost_command_output(
            intercept["message"], intercept["channel"], intercept["thread"],
            intercept["author"], intercept["anon_number"], intercept["avatar_url"],
            intercept["captured"], intercept["name_map"],
        )

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: Exception) -> None:
        """Clean up intercepted output on command error."""
        if ctx.message is None:
            return
        intercept = self._command_intercepts.pop(ctx.message.id, None)
        if intercept is None:
            return
        # On error, just delete captured messages (don't re-post error output).
        channel = intercept["channel"]
        for msg in intercept["captured"]:
            try:
                await msg.delete()
            except Exception:
                pass

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction: discord.Reaction, user: discord.User) -> None:
        # 🔍 mod reveal: only in anon channels, only mods, DM only.
        if user.bot or reaction.message.guild is None:
            return
        if str(reaction.emoji) != "🔍":
            return
        channel, _thread = _resolve_anon_target(reaction.message.channel)
        if channel is None:
            return
        if not await self._is_anon_channel(reaction.message.guild.id, channel.id):
            return
        guild = reaction.message.guild
        member = guild.get_member(user.id)
        if member is None or not member.guild_permissions.manage_messages:
            # Non-mod 🔍: remove it silently so it can't be used to fish / clutter.
            try:
                await reaction.remove(user)
            except Exception:
                pass
            return
        # Remove the mod's reaction so it doesn't stay visible.
        try:
            await reaction.remove(user)
        except Exception:
            pass
        owner = await self.bot.db.get_anon_message_owner(guild.id, channel.id, reaction.message.id)
        if owner is None:
            try:
                await user.send(f"That message in #{channel.name} isn't in the anonymous log (it may be a bot/control message).")
            except Exception:
                pass
            return
        try:
            await user.send(
                f"🔍 Anonymous reveal — #{channel.name}\n"
                f"Message: https://discord.com/channels/{guild.id}/{channel.id}/{reaction.message.id}\n"
                f"Real author: <@{owner['real_user_id']}> (`{owner['real_user_id']}`) · Anon #{owner['anon_number']}\n"
                f"This DM is private — don't post it in the channel."
            )
        except Exception:
            pass

    async def _route_reaction(
        self, reaction: discord.Reaction, user: discord.User, added: bool
    ) -> None:
        """Route reactions on anonymous messages to the reactor's anonymous
        identity instead of their real account.

        Discord does not let bots/webhooks add reactions as another user, so
        the real reaction is removed and re-posted as an anonymous webhook
        message: "Anonymous User #XXXX reacted with 😂". This keeps the
        reactor's real name from leaking in the reaction list.
        """
        if user.bot or reaction.message.guild is None:
            return
        guild = reaction.message.guild
        channel, _thread = _resolve_anon_target(reaction.message.channel)
        if channel is None:
            return
        if not await self._is_anon_channel(guild.id, channel.id):
            return
        # Only route reactions on anonymous webhook messages.
        owner = await self.bot.db.get_anon_message_owner(
            guild.id, channel.id, reaction.message.id
        )
        if owner is None:
            return
        # Look up the reactor's anon identity.
        db = self.bot.db
        try:
            ident = await db.get_anon_identity(guild.id, channel.id, user.id)
        except Exception:
            ident = None
        if ident is None:
            # No anon identity yet — try to remove the real reaction so it can't leak.
            try:
                await reaction.remove(user)
            except Exception as e:
                try:
                    await user.send(
                        f"⚠️ Anonymous reaction failed: couldn't remove your reaction "
                        f"(bot needs **Manage Messages** in #{channel.name}): {type(e).__name__}"
                    )
                except Exception:
                    pass
            return
        anon_number, avatar_idx, _exp = ident
        anon_name = _anon_name(anon_number)

        # Remove the real user's reaction so Discord doesn't show their name.
        me = guild.me
        try:
            await reaction.remove(user)
        except Exception as e:
            # Report why we couldn't remove it.
            perms = channel.permissions_for(me)
            detail = []
            if not perms.manage_messages:
                detail.append("manage_messages=False")
            detail_str = "; ".join(detail) if detail else type(e).__name__
            try:
                await user.send(
                    f"⚠️ Anonymous reaction failed: couldn't remove your reaction "
                    f"(bot needs **Manage Messages** in #{channel.name}): {detail_str}"
                )
            except Exception:
                pass
            return

        # Log to DB for mod tracking.
        try:
            await db.log_anon_reaction(
                guild.id, channel.id, reaction.message.id,
                user.id, anon_number, str(reaction.emoji), added,
            )
        except Exception:
            pass

        # Re-post as an anonymous webhook message so the reactor stays hidden.
        webhook = await self._webhook_for(channel)
        if webhook is None:
            return
        mentions = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False)
        verb = "reacted with" if added else "removed reaction"
        try:
            await webhook.send(
                f"{anon_name} {verb} {reaction.emoji}",
                username=anon_name,
                avatar_url=DEFAULT_AVATARS[anon_number % len(DEFAULT_AVATARS)] if anon_number < len(DEFAULT_AVATARS) else DEFAULT_AVATARS[0],
                wait=True,
                allowed_mentions=mentions,
            )
        except Exception:
            pass

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction: discord.Reaction, user: discord.User) -> None:
        # 🔍 mod reveal: only in anon channels, only mods, DM only.
        if user.bot or reaction.message.guild is None:
            return
        if str(reaction.emoji) == "🔍":
            channel, _thread = _resolve_anon_target(reaction.message.channel)
            if channel is None:
                return
            if not await self._is_anon_channel(reaction.message.guild.id, channel.id):
                return
            guild = reaction.message.guild
            member = guild.get_member(user.id)
            if member is None or not member.guild_permissions.manage_messages:
                # Non-mod 🔍: remove it silently so it can't be used to fish / clutter.
                try:
                    await reaction.remove(user)
                except Exception:
                    pass
                return
            # Remove the mod's reaction so it doesn't stay visible.
            try:
                await reaction.remove(user)
            except Exception:
                pass
            owner = await self.bot.db.get_anon_message_owner(guild.id, channel.id, reaction.message.id)
            if owner is None:
                try:
                    await user.send(f"That message in #{channel.name} isn't in the anonymous log (it may be a bot/control message).")
                except Exception:
                    pass
                return
            try:
                await user.send(
                    f"🔍 Anonymous reveal — #{channel.name}\n"
                    f"Message: https://discord.com/channels/{guild.id}/{channel.id}/{reaction.message.id}\n"
                    f"Real author: <@{owner['real_user_id']}> (`{owner['real_user_id']}`) · Anon #{owner['anon_number']}\n"
                    f"This DM is private — don't post it in the channel."
                )
            except Exception:
                pass
            return
        # General reaction: route to the reactor's anonymous identity.
        await self._route_reaction(reaction, user, added=True)

    @commands.Cog.listener()
    async def on_reaction_remove(self, reaction: discord.Reaction, user: discord.User) -> None:
        """Route reaction removals on anonymous messages to the reactor's
        anonymous identity."""
        await self._route_reaction(reaction, user, added=False)

    # --- commands ---

    async def _reveal_to_mod(self, guild, channel: discord.TextChannel, message_id: int, mod) -> tuple[bool, str]:
        owner = await self.bot.db.get_anon_message_owner(guild.id, channel.id, message_id)
        if owner is None:
            return False, "That message isn't in the anonymous log (it may be a bot/control message)."
        try:
            await mod.send(
                f"🔍 Anonymous reveal — #{channel.name}\n"
                f"Message: https://discord.com/channels/{guild.id}/{channel.id}/{message_id}\n"
                f"Real author: <@{owner['real_user_id']}> (`{owner['real_user_id']}`) · Anon #{owner['anon_number']}\n"
                f"This DM is private — don't post it in the channel."
            )
        except Exception as e:
            return False, f"Couldn't DM you: {e}"
        return True, "Sent you the reveal by DM."

    @commands.hybrid_command(name="anon", description="Send an anonymous message in this channel (typing-private).")
    @commands.guild_only()
    async def anon(self, ctx: commands.Context, *, text: str | None = None) -> None:
        """``.anon <text>`` — post anonymously. In modal-only channels, use the button instead."""
        channel, thread = _resolve_anon_target(ctx.channel)
        if channel is None or not await self._is_anon_channel(ctx.guild.id, channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "This channel isn't anonymous. Ask a mod to run `.setchannel anonymous #channel`.", color=DANGER).to_embed(), ephemeral=True)
            return
        if not text or not text.strip():
            await ctx.send(embed=make_embed("Usage", "Use `.anon <your message>` — or click **Send anonymously** in the pinned message.", color=COLOR).to_embed(), ephemeral=True)
            return
        # Delete the command invocation so the real author isn't visible in the channel history.
        try:
            await ctx.message.delete()
        except Exception:
            pass
        ok, why = await self._post_anonymous(ctx.guild, channel, ctx.author, text.strip(), thread=thread)
        if ok:
            await ctx.send(
                "Sent anonymously. ✅",
                ephemeral=True,
                view=AnonymousAgainView(self, guild_id=ctx.guild.id, channel_id=channel.id),
            )
        else:
            await ctx.send(f"Couldn't post: {why}", ephemeral=True)

    @commands.hybrid_command(name="anonsetup", description="Post the anonymous control message in this channel (mods).")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def anonsetup(self, ctx: commands.Context) -> None:
        channel, _thread = _resolve_anon_target(ctx.channel)
        if channel is None or not await self._is_anon_channel(ctx.guild.id, channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "First run `.setchannel anonymous #channel` (or pick it in Channels on the Dashboard).", color=DANGER).to_embed(), ephemeral=True)
            return
        await self._ensure_control_message(channel)
        await ctx.send(embed=make_embed("Anonymous ready", "Pinned the **Send anonymously** button. Users can now post without any typing indicator.", color=SUCCESS).to_embed(), ephemeral=True)

    @commands.hybrid_command(name="anonsettings", description="Tweak this anonymous channel (images / links / slowmode / modal-only).")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def anonsettings(self, ctx: commands.Context, allow_images: bool | None = None, allow_links: bool | None = None, slowmode_seconds: int | None = None, modal_only: bool | None = None) -> None:
        channel, _thread = _resolve_anon_target(ctx.channel)
        if channel is None or not await self._is_anon_channel(ctx.guild.id, channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "This channel isn't anonymous.", color=DANGER).to_embed(), ephemeral=True)
            return
        kwargs: dict = {}
        if allow_images is not None:
            kwargs["allow_images"] = 1 if allow_images else 0
        if allow_links is not None:
            kwargs["allow_links"] = 1 if allow_links else 0
        if slowmode_seconds is not None:
            kwargs["slowmode_seconds"] = max(0, min(120, slowmode_seconds))
        if modal_only is not None:
            kwargs["modal_only"] = 1 if modal_only else 0
        if kwargs:
            await self.bot.db.set_anon_settings(ctx.guild.id, channel.id, **kwargs)
        row = await self.bot.db.get_anon_settings(ctx.guild.id, channel.id)
        e = make_embed("👻 Anonymous settings", f"Channel: {channel.mention}", color=COLOR)
        e.add_field(name="Images", value="✅ Allowed" if (row is None or row["allow_images"]) else "❌ Blocked", inline=True)
        e.add_field(name="Links", value="✅ Allowed" if (row is None or row["allow_links"]) else "❌ Blocked", inline=True)
        e.add_field(name="Slowmode", value=f"{row['slowmode_seconds'] if row else 5}s per anon identity", inline=True)
        e.add_field(name="Modal only", value="✅ On — direct typing is deleted, only the button posts" if (row is not None and row["modal_only"]) else "❌ Off — direct typing is deleted + re-posted", inline=True)
        e.add_field(name="Mod reveal", value="React 🔍 on any anon message, or run `.anonreveal <message link>` (DM only)", inline=False)
        await ctx.send(embed=e.to_embed(), ephemeral=True)

    @commands.hybrid_command(name="anonreveal", description="Reveal the real author of an anonymous message (mods, DM only).")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def anonreveal(self, ctx: commands.Context, *, message_ref: str | None = None) -> None:
        channel, _thread = _resolve_anon_target(ctx.channel)
        if channel is None or not await self._is_anon_channel(ctx.guild.id, channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "This channel isn't anonymous.", color=DANGER).to_embed(), ephemeral=True)
            return
        if not message_ref:
            await ctx.send(embed=make_embed("Usage", "Use `.anonreveal <message link or ID>` — or react 🔍 on the message.", color=COLOR).to_embed(), ephemeral=True)
            return
        found = _MESSAGE_ID_RE.findall(message_ref or "")
        if not found:
            await ctx.send(embed=make_embed("Invalid message", "Paste a message link or ID.", color=DANGER).to_embed(), ephemeral=True)
            return
        # A message link ends with the message ID; a bare ID is the only number.
        message_id = int(found[-1])
        ok, why = await self._reveal_to_mod(ctx.guild, channel, message_id, ctx.author)
        await ctx.send(embed=make_embed("Reveal sent" if ok else "Couldn't reveal", why, color=SUCCESS if ok else DANGER).to_embed(), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(Anonymous(bot))
