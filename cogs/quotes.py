"""Per-server quote book: save a message as a styled card and recall it later."""

from __future__ import annotations

import asyncio
import logging
import re
from io import BytesIO

import aiohttp
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from cogs.quote_image import render_quote_image
from utils import (
    COLOR,
    DANGER,
    NO_MENTIONS,
    SUCCESS,
    WARNING,
    embed as make_embed,
)

if TYPE_CHECKING:
    from main import SocializeBot

log = logging.getLogger("socialize.quotes")

MESSAGE_LINK_RE = re.compile(
    r"(?:https?://)?(?:ptb\.|canary\.)?discord(?:app)?\.com/channels/(\d+|@me)/(\d+)/(\d+)",
    re.IGNORECASE,
)
SNOWFLAKE_RE = re.compile(r"^\d{15,25}$")
USER_MENTION_RE = re.compile(r"^(?:<@!?(\d{15,25})>|(\d{15,25}))$")
PAGE_SIZE = 8
USAGE = (
    "Save a message to this server's quote book, or look one up.\n"
    "• Reply to a message with `.quote`, or use `.quote <message link or id>`\n"
    "• Right-click a message → Apps → Quote Message\n"
    "• `.quote random` — a random saved quote\n"
    "• `.quote list [page] [@user]` — browse the book\n"
    "• `.quote @user` — a random quote from that member\n"
    "• `.quote show <id>` — show quote #id\n"
    "• `.quote delete <id>` — remove one (you, the original author, or a mod)"
)


def parse_message_link(text: str) -> tuple[str, int, int] | None:
    """Return (guild_id or '@me', channel_id, message_id) from a Discord message link."""
    match = MESSAGE_LINK_RE.search((text or "").strip())
    if not match:
        return None
    return match.group(1), int(match.group(2)), int(match.group(3))


def parse_quote_number(raw: str) -> int | None:
    text = (raw or "").strip().lstrip("#")
    if text.isdigit():
        number = int(text)
        if 1 <= number <= 1_000_000:
            return number
    return None


def parse_member_id(raw: str) -> int | None:
    match = USER_MENTION_RE.fullmatch((raw or "").strip())
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def parse_list_query(query: str | None) -> tuple[int | None, int]:
    """Pull an optional user id and page number out of a free-form list query."""
    user_id: int | None = None
    page = 1
    for token in (query or "").split():
        uid = parse_member_id(token)
        if uid is not None:
            if user_id is None:
                user_id = uid
            continue
        if token.isdigit() and int(token) < 10_000:
            page = max(1, int(token))
    return user_id, page


def is_image_attachment(attachment: Any) -> bool:
    content_type = (getattr(attachment, "content_type", None) or "").lower()
    if content_type.startswith("image/"):
        return True
    name = (getattr(attachment, "filename", None) or "").lower()
    return name.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp"))


def extract_quote_payload(message: discord.Message) -> tuple[str, str | None]:
    """Return (content, first_image_url) from a Discord message."""
    content = (message.content or "").strip()
    image_url = None
    attachments = list(getattr(message, "attachments", None) or [])
    for att in attachments:
        url = getattr(att, "url", None)
        if image_url is None and url and is_image_attachment(att):
            image_url = url
    if not content:
        stickers = list(getattr(message, "stickers", None) or [])
        if stickers:
            content = f"(sticker: {stickers[0].name})"
    if not content:
        embeds = list(getattr(message, "embeds", None) or [])
        if embeds:
            emb = embeds[0]
            content = (getattr(emb, "description", None) or getattr(emb, "title", None) or "").strip()
            if image_url is None:
                image = getattr(emb, "image", None)
                image_url = getattr(image, "url", None) if image is not None else None
                if not image_url:
                    thumb = getattr(emb, "thumbnail", None)
                    image_url = getattr(thumb, "url", None) if thumb is not None else None
    if not content and attachments and image_url is None:
        names = ", ".join(att.filename for att in attachments[:3] if getattr(att, "filename", None))
        content = f"(attachment: {names})" if names else "(attachment)"
    return content[:2000], image_url


def as_blockquote(text: str) -> str:
    lines = (text or "").splitlines() or [""]
    return "\n".join(f"> {line}" if line else ">" for line in lines)


def preview_text(content: str, limit: int = 80) -> str:
    text = " ".join((content or "").split())
    if not text:
        return "…"
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def can_delete_quote(row: Any, user_id: int, *, manage_messages: bool = False, manage_guild: bool = False, administrator: bool = False) -> bool:
    if user_id == int(row["saved_by"]) or user_id == int(row["author_id"]):
        return True
    return bool(manage_messages or manage_guild or administrator)


def quote_card(row: Any, *, already_saved: bool = False):
    number = int(row["guild_quote_id"])
    author = row["author_name"] or "Unknown"
    content = row["content"] or ""
    jump = row["jump_url"] or ""
    body_parts = []
    if content:
        body_parts.append(as_blockquote(content))
    if jump:
        body_parts.append(f"[Jump to message]({jump})")
    card = make_embed(
        f"Quote #{number}",
        "\n".join(body_parts) or "*(no text)*",
        color=COLOR,
    )
    card.set_author(name=author)
    avatar = row["author_avatar"]
    if avatar:
        card.set_thumbnail(url=avatar)
    image_url = row["attachment_url"]
    if image_url:
        card.set_image(url=image_url)
    created = int(float(row["created_at"] or 0))
    footer_bits = []
    if created:
        footer_bits.append(f"<t:{created}:f>")
    if already_saved:
        footer_bits.append("already in the quote book")
    if footer_bits:
        card.set_footer(text=" · ".join(footer_bits))
    return card


class Quotes(commands.Cog):
    """Save messages to a per-server quote book and show them as cards."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot
        self._session: aiohttp.ClientSession | None = None
        self._ctx_menu = app_commands.ContextMenu(name="Quote Message", callback=self.context_quote)
        bot.tree.add_command(self._ctx_menu)

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "image/*, */*",
                    "Referer": "https://discord.com/",
                }
            )
        return self._session

    async def cog_unload(self) -> None:
        self.bot.tree.remove_command(self._ctx_menu.name, type=self._ctx_menu.type)
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def context_quote(self, interaction: discord.Interaction, message: discord.Message) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                view=make_embed("Quotes", "This only works in a server.", color=DANGER).to_layout(),
                ephemeral=True,
            )
            return
        row, created, error = await self._save_and_build(interaction.guild, message, saved_by=interaction.user.id)
        if error:
            await interaction.response.send_message(
                view=make_embed("Quotes", error, color=DANGER).to_layout(),
                ephemeral=True,
                allowed_mentions=NO_MENTIONS,
            )
            return
        await self._send_quote_image(None, row, already_saved=not created, interaction=interaction)

    async def _reply(
        self,
        ctx: commands.Context,
        title: str,
        body: str,
        *,
        color: int = COLOR,
        ephemeral: bool = False,
    ) -> None:
        await ctx.send(
            view=make_embed(title, body, color=color).to_layout(),
            ephemeral=ephemeral,
            allowed_mentions=NO_MENTIONS,
        )

    async def _send_card(self, ctx: commands.Context, card, *, ephemeral: bool = False) -> None:
        await ctx.send(view=card.to_layout(), ephemeral=ephemeral, allowed_mentions=NO_MENTIONS)

    def _avatar_url(self, url: str | None) -> str | None:
        if not url:
            return None
        url = re.sub(r"\.(webp|gif|jpg|jpeg)(?=\?|$)", ".png", url)
        if "size=" in url:
            return re.sub(r"size=\d+", "size=512", url)
        return url + ("&size=512" if "?" in url else "?size=512")

    async def _fetch_avatar(self, url: str | None) -> bytes | None:
        """Fetch the author's avatar for the quote card.

        Bounded so a slow Discord CDN cannot stall the command: 5s
        total, and at most 2 MiB (a size=512 avatar is far smaller).
        A failure is not fatal -- the card renders on black instead --
        but it is logged instead of swallowed silently.
        """
        url = self._avatar_url(url)
        if not url:
            return None
        try:
            timeout = aiohttp.ClientTimeout(total=5, connect=3)
            async with self.session.get(url, timeout=timeout) as resp:
                if resp.status != 200:
                    log.debug("quote avatar: %s returned HTTP %s", url, resp.status)
                    return None
                data = await resp.content.read(2_000_000)
                return data or None
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.debug("quote avatar: fetch failed for %s: %s", url, exc)
            return None
        except Exception:
            log.debug("quote avatar: unexpected fetch failure", exc_info=True)
            return None

    async def _render_row(self, row: Any) -> BytesIO:
        avatar = await self._fetch_avatar(row["author_avatar"] if row else None)
        try:
            username = row["author_username"]
        except (KeyError, IndexError):
            username = None
        try:
            number = int(row["guild_quote_id"]) if row is not None else None
        except (KeyError, IndexError, TypeError, ValueError):
            number = None
        # Pillow is CPU-bound: run it in a thread so a render never
        # blocks the bot's event loop while other commands run.
        return await asyncio.to_thread(
            render_quote_image,
            text=row["content"] or "",
            display_name=row["author_name"] or "Unknown",
            username=username,
            avatar_bytes=avatar,
            quote_number=number,
        )

    def _jump_view(self, jump_url: str | None) -> discord.ui.View | None:
        if not jump_url:
            return None
        view = discord.ui.View(timeout=None)
        view.add_item(discord.ui.Button(label="Jump to message", style=discord.ButtonStyle.link, url=jump_url))
        return view

    async def _send_quote_image(
        self,
        dest,
        row: Any,
        *,
        already_saved: bool = False,
        ephemeral: bool = False,
        interaction: discord.Interaction | None = None,
    ) -> None:
        png = await self._render_row(row)
        number = int(row["guild_quote_id"])
        file = discord.File(png, filename=f"quote-{number}.png")
        content = f"Quote #{number}"
        if already_saved:
            content += " — already in the quote book"
        view = self._jump_view(row["jump_url"] if row else None)
        kwargs: dict[str, Any] = {"content": content, "file": file, "allowed_mentions": NO_MENTIONS}
        if view is not None:
            kwargs["view"] = view
        if interaction is not None:
            if interaction.response.is_done():
                await interaction.followup.send(ephemeral=ephemeral, **kwargs)
            else:
                await interaction.response.send_message(ephemeral=ephemeral, **kwargs)
            return
        await dest.send(ephemeral=ephemeral, **kwargs)

    async def _save_and_build(
        self, guild: discord.Guild, message: discord.Message, *, saved_by: int
    ) -> tuple[Any, bool, str | None]:
        if message.guild is None or message.guild.id != guild.id:
            return None, False, "That message isn't from this server."
        content, image_url = extract_quote_payload(message)
        if not content and not image_url:
            return None, False, "That message has nothing to quote."
        author = message.author
        avatar = None
        try:
            avatar = str(author.display_avatar.with_size(512).url)
        except Exception:
            try:
                avatar = str(author.display_avatar.url)
            except Exception:
                avatar = None
        row, created = await self.bot.db.add_quote(
            guild_id=guild.id,
            message_id=message.id,
            channel_id=message.channel.id,
            author_id=author.id,
            author_name=getattr(author, "display_name", None) or str(author),
            author_username=getattr(author, "name", None),
            author_avatar=avatar,
            content=content,
            attachment_url=image_url,
            jump_url=message.jump_url,
            created_at=message.created_at.timestamp(),
            saved_by=saved_by,
        )
        return row, created, None

    async def _fetch_from_link(self, guild: discord.Guild, target: str) -> tuple[discord.Message | None, str | None]:
        parsed = parse_message_link(target)
        if parsed is None:
            return None, None
        raw_guild, channel_id, message_id = parsed
        if raw_guild == "@me" or raw_guild != str(guild.id):
            return None, "That message isn't from this server."
        channel = guild.get_channel(channel_id) or guild.get_thread(channel_id)
        if channel is None:
            try:
                fetched = await self.bot.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                return None, "I can't see that channel. I need access and Read Message History."
            channel = fetched
        if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.VoiceChannel)):
            return None, "I can only quote messages from text channels or threads."
        if getattr(channel, "guild", None) is None or channel.guild.id != guild.id:
            return None, "That message isn't from this server."
        try:
            message = await channel.fetch_message(message_id)
        except discord.NotFound:
            return None, "I couldn't find that message."
        except discord.Forbidden:
            return None, "I need Read Message History in that channel to quote it."
        except discord.HTTPException:
            return None, "I couldn't fetch that message."
        return message, None

    async def _fetch_from_id(self, channel: discord.abc.Messageable, message_id: int) -> discord.Message | None:
        try:
            return await channel.fetch_message(message_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return None

    def _usage_ephemeral(self, ctx: commands.Context) -> bool:
        return ctx.interaction is not None

    @commands.hybrid_group(name="quote", description="Save a message to the quote book, or look one up.", invoke_without_command=True)
    @commands.guild_only()
    @app_commands.describe(target="A message link, message ID, or @member for a random quote from them.")
    async def quote(self, ctx: commands.Context, *, target: str | None = None) -> None:
        if ctx.invoked_subcommand is not None:
            return
        assert ctx.guild
        reference = getattr(ctx.message, "reference", None) if ctx.message else None
        replied = None
        if reference is not None:
            replied = getattr(reference, "resolved", None)
            if not isinstance(replied, discord.Message):
                msg_id = getattr(reference, "message_id", None)
                if msg_id and ctx.channel:
                    replied = await self._fetch_from_id(ctx.channel, int(msg_id))

        raw = (target or "").strip()
        if raw:
            linked, error = await self._fetch_from_link(ctx.guild, raw)
            if error:
                await self._reply(ctx, "Quotes", error, color=DANGER, ephemeral=self._usage_ephemeral(ctx))
                return
            if linked is not None:
                row, created, err = await self._save_and_build(ctx.guild, linked, saved_by=ctx.author.id)

                if err:
                    await self._reply(ctx, "Quotes", err, color=DANGER, ephemeral=self._usage_ephemeral(ctx))

                    return

                await self._send_quote_image(ctx, row, already_saved=not created)
                return
            if SNOWFLAKE_RE.fullmatch(raw):
                message = await self._fetch_from_id(ctx.channel, int(raw))
                if message is not None:
                    row, created, err = await self._save_and_build(ctx.guild, message, saved_by=ctx.author.id)

                    if err:
                        await self._reply(ctx, "Quotes", err, color=DANGER, ephemeral=self._usage_ephemeral(ctx))

                        return

                    await self._send_quote_image(ctx, row, already_saved=not created)
                    return
            user_id = parse_member_id(raw)
            member = None
            if user_id is not None:
                member = ctx.guild.get_member(user_id)
            if member is None and not SNOWFLAKE_RE.fullmatch(raw):
                needle = raw.lstrip("@").lower()
                matches = [m for m in ctx.guild.members if m.display_name.lower() == needle or m.name.lower() == needle]
                if len(matches) == 1:
                    member = matches[0]
            if member is not None:
                await self._send_random(ctx, member)
                return
            if SNOWFLAKE_RE.fullmatch(raw):
                await self._reply(
                    ctx,
                    "Quotes",
                    "I couldn't find that message in this channel, and it isn't a member of this server.",
                    color=DANGER,
                    ephemeral=self._usage_ephemeral(ctx),
                )
                return
            await self._reply(ctx, "Quotes", USAGE, color=WARNING, ephemeral=self._usage_ephemeral(ctx))
            return

        if replied is not None:
            row, created, err = await self._save_and_build(ctx.guild, replied, saved_by=ctx.author.id)

            if err:
                await self._reply(ctx, "Quotes", err, color=DANGER, ephemeral=self._usage_ephemeral(ctx))

                return

            await self._send_quote_image(ctx, row, already_saved=not created)
            return

        await self._reply(ctx, "Quotes", USAGE, color=WARNING, ephemeral=True)

    async def _send_random(self, ctx: commands.Context, member: discord.Member | None = None) -> None:
        assert ctx.guild
        row = await self.bot.db.random_quote(ctx.guild.id, None if member is None else member.id)
        if row is None:
            who = f" from {member.display_name}" if member is not None else ""
            await self._reply(
                ctx,
                "Quotes",
                f"No quotes{who} in this server yet. Reply to a message with `.quote` to save one.",
                color=WARNING,
                ephemeral=self._usage_ephemeral(ctx),
            )
            return
        await self._send_quote_image(ctx, row)

    @quote.command(name="random", description="Show a random quote from this server's book.")
    @commands.guild_only()
    @app_commands.describe(member="Optional: only quotes from this member.")
    async def quote_random(self, ctx: commands.Context, member: discord.Member | None = None) -> None:
        await self._send_random(ctx, member)

    @quote.command(name="list", description="Browse this server's saved quotes.")
    @commands.guild_only()
    @app_commands.describe(query="Optional @member and/or page number, e.g. @Sam 2")
    async def quote_list(self, ctx: commands.Context, *, query: str | None = None) -> None:
        assert ctx.guild
        user_id, page = parse_list_query(query)
        if user_id is None and ctx.message is not None:
            mentions = [m for m in ctx.message.mentions if not m.bot]
            if mentions:
                user_id = mentions[0].id
        total = await self.bot.db.count_quotes(ctx.guild.id, user_id)
        if total == 0:
            who = ""
            if user_id is not None:
                member = ctx.guild.get_member(user_id)
                who = f" from {member.display_name}" if member else " from that member"
            await self._reply(
                ctx,
                "Quotes",
                f"No quotes{who} in this server yet. Reply to a message with `.quote` to save one.",
                color=WARNING,
                ephemeral=self._usage_ephemeral(ctx),
            )
            return
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        rows = await self.bot.db.list_quotes(
            ctx.guild.id, author_id=user_id, offset=(page - 1) * PAGE_SIZE, limit=PAGE_SIZE
        )
        lines = []
        for row in rows:
            lines.append(f"**#{row['guild_quote_id']}** {row['author_name']} — {preview_text(row['content'])}")
        title = "Quote book"
        if user_id is not None:
            member = ctx.guild.get_member(user_id)
            title = f"Quotes from {member.display_name}" if member else "Quotes"
        card = make_embed(f"{title} (page {page}/{pages})", "\n".join(lines), color=COLOR)
        card.set_footer(text=f"{total} saved · .quote show <id> to view one")
        await self._send_card(ctx, card)

    @quote.command(name="show", description="Show a saved quote by its number.")
    @commands.guild_only()
    @app_commands.describe(number="Quote number, e.g. 12")
    async def quote_show(self, ctx: commands.Context, number: str) -> None:
        assert ctx.guild
        parsed = parse_quote_number(number)
        if parsed is None:
            await self._reply(ctx, "Quotes", "Use a quote number, like `12`.", color=DANGER, ephemeral=True)
            return
        row = await self.bot.db.get_quote(ctx.guild.id, parsed)
        if row is None:
            await self._reply(ctx, "Quotes", f"There's no quote #{parsed} in this server.", color=DANGER, ephemeral=True)
            return
        await self._send_quote_image(ctx, row)

    @quote.command(name="delete", description="Remove a quote. The saver, the original author, or a mod can do this.")
    @commands.guild_only()
    @app_commands.describe(number="Quote number to delete")
    async def quote_delete(self, ctx: commands.Context, number: str) -> None:
        assert ctx.guild
        parsed = parse_quote_number(number)
        if parsed is None:
            await self._reply(ctx, "Quotes", "Use a quote number, like `12`.", color=DANGER, ephemeral=True)
            return
        row = await self.bot.db.get_quote(ctx.guild.id, parsed)
        if row is None:
            await self._reply(ctx, "Quotes", f"There's no quote #{parsed} in this server.", color=DANGER, ephemeral=True)
            return
        perms = getattr(getattr(ctx, "author", None), "guild_permissions", None)
        allowed = can_delete_quote(
            row,
            ctx.author.id,
            manage_messages=bool(getattr(perms, "manage_messages", False)),
            manage_guild=bool(getattr(perms, "manage_guild", False)),
            administrator=bool(getattr(perms, "administrator", False)),
        )
        if not allowed:
            await self._reply(
                ctx,
                "Quotes",
                "Only the person who saved it, the original author, or a moderator can delete this quote.",
                color=DANGER,
                ephemeral=True,
            )
            return
        deleted = await self.bot.db.delete_quote(ctx.guild.id, parsed)
        if deleted is None:
            await self._reply(ctx, "Quotes", f"There's no quote #{parsed} in this server.", color=DANGER, ephemeral=True)
            return
        await self._reply(ctx, "Quote deleted", f"Removed quote #{parsed}.", color=SUCCESS)

    @quote.command(name="user", description="Show a random saved quote from a member.")
    @commands.guild_only()
    @app_commands.describe(member="The member whose quotes to pick from.")
    async def quote_user(self, ctx: commands.Context, member: discord.Member) -> None:
        await self._send_random(ctx, member)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(Quotes(bot))
