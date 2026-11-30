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
  bar for a second. The bot cannot hide that, and no bot can.
* So every anonymous channel gets a pinned control message with a
  "✉️ Send anonymously" button -- exactly ONE such message per channel,
  kept at the bottom (see `_ensure_control_message` / `_bump_control_message`).
  Clicking it opens a modal — you type in the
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

import io
import re

import discord
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, embed as make_embed

# Discord's 5 default avatars (the grey/blue/pink/green/yellow ones).
DEFAULT_AVATARS = [f"https://cdn.discordapp.com/embed/avatars/{i}.png" for i in range(5)]

# Invite / link detection for the allow_links toggle.
_LINK_RE = re.compile(r"https?://\S+|discord\.gg/\S+|discord\.com/invite/\S+", re.I)

# Commands that should NOT be anonymised even in an anonymous channel.
COMMAND_PREFIXES = (".", "!", "/", "?")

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
            # The button MUST show up below this "Sent anonymously" message,
            # so the user can send another one without hunting for the pinned
            # control message. (Ephemeral, so it is per-user, not a duplicate
            # control message in the channel.)
            await interaction.response.send_message(
                "Sent anonymously ✅\n"
                "Your message is now posted as an Anonymous User -- nobody can see who sent it.",
                view=_SendAnotherView(cog=self.cog, guild_id=self.guild_id, channel_id=self.channel_id),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(f"Couldn't post: {why}", ephemeral=True)


class _SendAnotherView(discord.ui.View):
    """One button under the "Sent anonymously" confirmation: send another."""

    def __init__(self, *, cog, guild_id: int, channel_id: int) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild_id = guild_id
        self.channel_id = channel_id

    @discord.ui.button(label="✉️ Send another anonymously", style=discord.ButtonStyle.primary, custom_id="anon:send-another")
    async def send_another(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("This only works in a server.", ephemeral=True)
            return
        await interaction.response.send_modal(
            AnonymousModal(cog=self.cog, guild_id=interaction.guild.id, channel_id=interaction.channel.id)
        )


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
            return {"allow_links": 1, "allow_images": 1, "slowmode_seconds": 5, "modal_only": 0, "bump_control": 1}
        try:
            bump = int(row["bump_control"])
        except Exception:
            bump = 1
        return {
            "allow_links": int(row["allow_links"]),
            "allow_images": int(row["allow_images"]),
            "slowmode_seconds": int(row["slowmode_seconds"]),
            "modal_only": int(row["modal_only"]),
            "bump_control": bump,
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
            # Fallback: bot sends with fake name in content (no webhook perms).
            # The name is in the text, not a real profile — still no leak.
            text = f"**{name}**: {send_content}"
            try:
                target = thread or channel
                # Files: only if allowed (see below — never pass files=None).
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
                send_kwargs: dict = {"allowed_mentions": mentions}
                if files:
                    send_kwargs["files"] = files
                msg = await target.send(text, **send_kwargs)
            except Exception as e:
                return False, str(e)
            await db.log_anon_message(guild.id, channel.id, msg.id, author.id, anon_number, content)
            try:
                await db.mark_anon_posted(guild.id, channel.id, author.id)
            except Exception:
                pass
            await self._bump_control_message(guild, channel, thread=thread)
            return True, None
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
        await self._bump_control_message(guild, channel, thread=thread)
        return True, None

    # --- control message: exactly one, with a working button, at the bottom ---

    def _is_control_message(self, msg) -> bool:
        """True for our own pinned control message (not any lookalike)."""
        bot_id = getattr(getattr(self.bot, "user", None), "id", None)
        if bot_id is not None and getattr(getattr(msg, "author", None), "id", None) != bot_id:
            return False
        for e in getattr(msg, "embeds", None) or []:
            if "Anonymous channel" in (getattr(e, "title", None) or ""):
                return True
        return "Send anonymously" in (getattr(msg, "content", None) or "")

    def _control_message_has_button(self, msg) -> bool:
        """True only if the message actually carries the Send button.

        The old code only checked for a message with the right title --
        a control message whose button was lost (view expired, message
        edited, button never attached) still counted as "found", so no
        new message with a button was ever posted and the button simply
        never showed up.
        """
        stack = list(getattr(msg, "components", None) or [])
        while stack:
            item = stack.pop()
            stack.extend(getattr(item, "children", None) or [])
            label = getattr(item, "label", None) or ""
            custom_id = getattr(item, "custom_id", None) or ""
            if "send anonymously" in str(label).lower() or str(custom_id).startswith("anon:"):
                return True
        return False

    async def _find_control_messages(self, channel):
        """All existing control messages, oldest first.

        Pins first (reliable -- not limited to recent history), then recent
        history as a fallback in case the message was unpinned.
        """
        candidates: list = []
        try:
            pins = await channel.pins()
            candidates.extend(pins or [])
        except Exception:
            pass
        try:
            async for m in channel.history(limit=50):
                candidates.append(m)
        except Exception:
            pass
        found: dict = {}
        for m in candidates:
            try:
                if m.id in found:
                    continue
                if self._is_control_message(m):
                    found[m.id] = m
            except Exception:
                continue
        return sorted(found.values(), key=lambda m: getattr(m, "id", 0))

    async def _post_control_message(self, channel):
        """Post exactly one fresh control message (with button) and pin it."""
        view = AnonymousControlView(self, guild_id=channel.guild.id, channel_id=channel.id)
        e = make_embed(
            "👻 Anonymous channel",
            "Everyone in here posts as **Anonymous User #XXXX** -- no names, no roles, no badges.\nYour number + avatar stay the same for 24h, then refresh.\nClick **Send anonymously** below to post without any typing indicator showing.",
            color=COLOR,
        )
        msg = await channel.send(embed=e.to_embed(), view=view)
        try:
            await msg.pin()
        except Exception:
            pass
        return msg

    async def _ensure_control_message(self, channel: discord.TextChannel):
        """Guarantee exactly one control message with a working button.

        * 0 found -> post one.
        * 1 found with button -> keep it (do NOT post a duplicate).
        * 1 found without button -> repair it in place (edit the button back
          on); only if that fails, delete it and post one fresh.
        * 2+ found -> keep the newest, delete the rest (no duplicates).
        """
        try:
            existing = await self._find_control_messages(channel)
        except Exception:
            existing = []
        keep = existing[-1] if existing else None
        for dup in existing[:-1]:
            try:
                await dup.delete()
            except Exception:
                pass
        if keep is not None:
            if self._control_message_has_button(keep):
                if not getattr(keep, "pinned", False):
                    try:
                        await keep.pin()
                    except Exception:
                        pass
                return
            # Button is missing: repair in place instead of duplicating.
            try:
                view = AnonymousControlView(self, guild_id=channel.guild.id, channel_id=channel.id)
                e = make_embed(
                    "👻 Anonymous channel",
                    "Everyone in here posts as **Anonymous User #XXXX** -- no names, no roles, no badges.\nYour number + avatar stay the same for 24h, then refresh.\nClick **Send anonymously** below to post without any typing indicator showing.",
                    color=COLOR,
                )
                await keep.edit(embed=e.to_embed(), view=view)
                return
            except Exception:
                try:
                    await keep.delete()
                except Exception:
                    pass
        try:
            await self._post_control_message(channel)
        except Exception:
            pass

    async def _bump_control_message(self, guild, channel, *, thread=None) -> None:
        """Move the one control message to the bottom of the channel.

        Called after every successful anonymous post, when the channel's
        "Keep Send anonymously button at bottom" setting is on (default).
        Post the fresh message FIRST, then delete the old ones, so the
        button is never lost if posting fails. Best-effort: a bump must
        never fail the anonymous post itself.
        """
        try:
            control_channel = getattr(thread, "parent", None) or getattr(channel, "parent", None) or channel
            settings = await self._anon_settings(guild.id, control_channel.id)
            if int(settings.get("bump_control", 1)) == 0:
                return
            old = await self._find_control_messages(control_channel)
            new_msg = await self._post_control_message(control_channel)
            for m in old:
                if getattr(m, "id", None) == getattr(new_msg, "id", None):
                    continue
                try:
                    await m.delete()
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
        # Don't anonymise bot commands — let them run normally.
        content = message.content or ""
        if content.strip().startswith(COMMAND_PREFIXES):
            return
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
        if not ok:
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
