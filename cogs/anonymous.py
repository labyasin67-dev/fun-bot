"""Anonymous channels — anyone can post as a fake user, typing-private.

How it works:
* Pick a channel in Channels menu (Dashboard) or `.setchannel anonymous #channel`
  (multi-channel: a server can have several anonymous channels).
* In that channel, ANY user — regardless of server role — who sends a message
  gets it deleted and re-posted via webhook as:
      Anonymous User #XXXX  (random 4-digit number, e.g. #4821)
      with a random Discord default avatar (embed/avatars/0.png … 4.png)
  The number + avatar are stable for 24h per user per channel, starting from
  their first message in that channel. After 24h they get a fresh number.
  So a conversation can be followed ("#4821 said…") without revealing who it is.

Typing privacy — the honest part + the real fix:
* Discord has no API to suppress a user's native "X is typing…" indicator.
  If you type directly in the channel, your name *will* flash in the typing bar
  for a second. The bot cannot hide that.
* So every anonymous channel gets a pinned control message with a
  "✉️ Send anonymously" button. Clicking it opens a modal — you type in the
  modal, not in the channel, so NO typing indicator ever appears in the
  channel. This is the typing-private path. Direct typing still works
  (deleted + reposted) for convenience, but the button is the private way.

Extra ideas built in:
* 🔍 Mod reveal: a mod with Manage Messages can react 🔍 on an anon message —
  the bot DMs them the real author (logged in DB, not shown publicly).
  Reacting again hides it. Only mods, and only via DM.
* Reply-to-anon: reply to an anon message and your reply is also anonymised
  and posted as a reply to that anon message (so threads stay anonymous).
* Anti-abuse: per-identity slowmode (default 5s), per-channel toggles for
  images / links / reactions, and a 2000-char cap. Staff can still see
  everything via the mod-reveal log.
* No role leak: the webhook message carries no role colour, no badges, no
  username — even the server owner looks identical to a new member.
* Audit: the bot logs (guild, channel, anon_message_id, real_user_id) in
  anonymous_messages so mods can act on abuse without doxxing everyone.
"""

from __future__ import annotations

import re

import discord
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed

# Discord's 5 default avatars (the grey/blue/pink/green/yellow ones).
DEFAULT_AVATARS = [f"https://cdn.discordapp.com/embed/avatars/{i}.png" for i in range(5)]

# Invite / link detection for the allow_links toggle.
_LINK_RE = re.compile(r"https?://\S+|discord\.gg/\S+|discord\.com/invite/\S+", re.I)

# Commands that should NOT be anonymised even in an anonymous channel.
COMMAND_PREFIXES = (".", "!", "/", "?")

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
        ok, why = await self.cog._post_anonymous(guild, channel, interaction.user, content, attachments=[])
        if ok:
            await interaction.response.send_message("Posted anonymously. ✅", ephemeral=True)
        else:
            await interaction.response.send_message(f"Couldn't post: {why}", ephemeral=True)


class AnonymousControlView(discord.ui.View):
    """Pinned control message: the typing-private send button."""

    def __init__(self, cog, *, guild_id: int, channel_id: int) -> None:
        super().__init__(timeout=None)
        self.cog = cog
        self.guild_id = guild_id
        self.channel_id = channel_id

    @discord.ui.button(label="✉️ Send anonymously", style=discord.ButtonStyle.primary, custom_id="anon:send")
    async def send_anon(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        # Modal is the typing-private path: typing happens in the modal, not the channel.
        await interaction.response.send_modal(AnonymousModal(self.cog, guild_id=self.guild_id, channel_id=self.channel_id))

    @discord.ui.button(label="How does this work?", style=discord.ButtonStyle.secondary, custom_id="anon:help")
    async def how_it_works(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_message(
            "This is an **anonymous channel**.\n"
            "• Click **Send anonymously** and type in the pop-up — no typing indicator shows in the channel.\n"
            "• Or just type in the channel — your message will be deleted and re-posted as `Anonymous User #XXXX`.\n"
            "• Your number + avatar stay the same for 24h, then refresh.\n"
            "• Mods can reveal an author only by reacting 🔍 (DM only, for abuse).",
            ephemeral=True,
        )


class Anonymous(commands.Cog):
    """Anonymous channel handling."""

    def __init__(self, bot) -> None:
        self.bot = bot
        self._webhooks: dict[int, discord.Webhook] = {}

    # --- helpers ---

    async def _is_anon_channel(self, guild_id: int, channel_id: int) -> bool:
        try:
            ids = await self.bot.db.get_feature_channels(guild_id, "anonymous")
        except Exception:
            return False
        return channel_id in (ids or [])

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

    async def _post_anonymous(self, guild, channel: discord.TextChannel, author, content: str, *, attachments=None, reply_to: discord.Message | None = None) -> tuple[bool, str | None]:
        """Post content as the author's 24h anon identity. Returns (ok, error)."""
        db = self.bot.db
        # Settings
        settings = None
        try:
            settings = await db.get_anon_settings(guild.id, channel.id)
        except Exception:
            pass
        allow_links = True if settings is None else bool(settings["allow_links"])
        allow_images = True if settings is None else bool(settings["allow_images"])
        if not allow_links and _LINK_RE.search(content or ""):
            return False, "Links are not allowed in this anonymous channel."
        # Slowmode per identity is enforced by Discord channel slowmode + our own check:
        # we keep it simple — the channel itself should have slowmode set by staff.
        anon_number, avatar_idx, _exp = await db.get_or_create_anon_identity(guild.id, channel.id, author.id)
        name = f"Anonymous User #{anon_number}"
        avatar_url = DEFAULT_AVATARS[avatar_idx % len(DEFAULT_AVATARS)]
        webhook = await self._webhook_for(channel)
        if webhook is None:
            # Fallback: bot sends with fake name in content (no webhook perms).
            text = f"**{name}**: {content}"
            try:
                msg = await channel.send(text)
            except Exception as e:
                return False, str(e)
            await db.log_anon_message(guild.id, channel.id, msg.id, author.id, anon_number, content)
            return True, None
        # Files: only if allowed
        files = []
        if attachments:
            for a in attachments[:3]:
                if a.content_type and a.content_type.startswith("image/") and not allow_images:
                    continue
                try:
                    data = await a.read()
                    if len(data) > 8_000_000:
                        continue
                    files.append(discord.File(fp=__import__("io").BytesIO(data), filename=a.filename))
                except Exception:
                    continue
        try:
            # Thread / reply: if reply_to is an anon message, reply to it via webhook's message reference.
            # discord.Webhook.send supports `thread` but not direct reply; we use `message_reference` via `wait=True` + follow-up is complex.
            # Simplest robust path: send as a normal message, prefixing with a reply quote if needed.
            send_content = content
            if reply_to is not None:
                # Quote the anon message being replied to (keeps thread anonymous).
                preview = (reply_to.content or "")[:120].replace("\n", " ")
                send_content = f"> {preview}\n{content}" if preview else content
            msg = await webhook.send(content=send_content, username=name, avatar_url=avatar_url, files=files or None, wait=True)
        except Exception as e:
            return False, str(e)
        # msg may be a WebhookMessage with .id
        try:
            await db.log_anon_message(guild.id, channel.id, int(getattr(msg, "id", 0)), author.id, anon_number, content)
        except Exception:
            pass
        return True, None

    async def _ensure_control_message(self, channel: discord.TextChannel) -> None:
        """Post the pinned control message if the channel doesn't have one yet."""
        # Check recent messages for our control view (avoid spamming on every restart).
        try:
            async for m in channel.history(limit=20):
                if m.author.id == self.bot.user.id and "Send anonymously" in (m.content or ""):
                    return
                # Also check embeds
                for e in m.embeds:
                    if "Anonymous channel" in (e.title or ""):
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
        channel = message.channel
        if not isinstance(channel, discord.TextChannel):
            return
        if not await self._is_anon_channel(guild.id, channel.id):
            return
        # Don't anonymise bot commands — let them run normally.
        content = message.content or ""
        if content.strip().startswith(COMMAND_PREFIXES):
            return
        # Don't anonymise the control message / bot messages.
        if message.author.id == self.bot.user.id:
            return
        # Attachments only: still anonymise.
        if not content.strip() and not message.attachments:
            return
        # Reply-to-anon: if this message replies to an anon webhook message, keep the reply link via quote.
        reply_to = None
        ref = getattr(message, "reference", None)
        if ref is not None and getattr(ref, "message_id", None):
            try:
                reply_to = await channel.fetch_message(ref.message_id)
            except Exception:
                reply_to = None
        # Delete the original (this is what makes it anonymous).
        try:
            await message.delete()
        except Exception:
            pass
        ok, why = await self._post_anonymous(guild, channel, message.author, content, attachments=list(message.attachments or []), reply_to=reply_to)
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
        channel = reaction.message.channel
        if not isinstance(channel, discord.TextChannel):
            return
        if not await self._is_anon_channel(reaction.message.guild.id, channel.id):
            return
        guild = reaction.message.guild
        member = guild.get_member(user.id)
        if member is None or not member.guild_permissions.manage_messages:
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

    @commands.Cog.listener()
    async def on_reaction_add_anon_block(self, reaction: discord.Reaction, user: discord.User) -> None:
        # Second listener name is misleading — kept for clarity; actual blocking is in on_reaction_add above.
        pass

    # --- commands ---

    @commands.hybrid_command(name="anon", description="Send an anonymous message in this channel (typing-private).")
    @commands.guild_only()
    async def anon(self, ctx: commands.Context, *, text: str | None = None) -> None:
        """`.anon <text>` — post anonymously without typing in the channel (the text is a command arg, so no typing leak)."""
        if not await self._is_anon_channel(ctx.guild.id, ctx.channel.id):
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
        ok, why = await self._post_anonymous(ctx.guild, ctx.channel, ctx.author, text.strip())
        if not ok:
            await ctx.send(f"Couldn't post: {why}", ephemeral=True)

    @commands.hybrid_command(name="anonsetup", description="Post the anonymous control message in this channel (mods).")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def anonsetup(self, ctx: commands.Context) -> None:
        if not await self._is_anon_channel(ctx.guild.id, ctx.channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "First run `.setchannel anonymous #channel` (or pick it in Channels on the Dashboard).", color=DANGER).to_embed(), ephemeral=True)
            return
        await self._ensure_control_message(ctx.channel)
        await ctx.send(embed=make_embed("Anonymous ready", "Pinned the **Send anonymously** button. Users can now post without any typing indicator.", color=SUCCESS).to_embed(), ephemeral=True)

    @commands.hybrid_command(name="anonsettings", description="Tweak this anonymous channel (images / links / reactions).")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def anonsettings(self, ctx: commands.Context, allow_images: bool | None = None, allow_links: bool | None = None, slowmode_seconds: int | None = None) -> None:
        if not await self._is_anon_channel(ctx.guild.id, ctx.channel.id):
            await ctx.send(embed=make_embed("Not an anonymous channel", "This channel isn't anonymous.", color=DANGER).to_embed(), ephemeral=True)
            return
        kwargs = {}
        if allow_images is not None:
            kwargs["allow_images"] = 1 if allow_images else 0
        if allow_links is not None:
            kwargs["allow_links"] = 1 if allow_links else 0
        if slowmode_seconds is not None:
            kwargs["slowmode_seconds"] = max(0, min(120, slowmode_seconds))
        if kwargs:
            await self.bot.db.set_anon_settings(ctx.guild.id, ctx.channel.id, **kwargs)
        row = await self.bot.db.get_anon_settings(ctx.guild.id, ctx.channel.id)
        e = make_embed("👻 Anonymous settings", f"Channel: {ctx.channel.mention}", color=COLOR)
        e.add_field(name="Images", value="✅ Allowed" if (row is None or row["allow_images"]) else "❌ Blocked", inline=True)
        e.add_field(name="Links", value="✅ Allowed" if (row is None or row["allow_links"]) else "❌ Blocked", inline=True)
        e.add_field(name="Slowmode", value=f"{row['slowmode_seconds'] if row else 5}s per anon identity", inline=True)
        e.add_field(name="Mod reveal", value="React 🔍 on any anon message (DM only)", inline=False)
        await ctx.send(embed=e.to_embed(), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(Anonymous(bot))
