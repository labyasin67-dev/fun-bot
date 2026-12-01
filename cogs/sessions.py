"""One active channel game at a time, answer matching, and XP awards."""

from __future__ import annotations

import asyncio
import time
import difflib
import re
import unicodedata
from typing import TYPE_CHECKING, Any

import discord

from cogs.game_ui import clear_countdown
from utils import text_layout

if TYPE_CHECKING:
    from main import SocializeBot

DEFAULT_WIN_XP = 25


def normalize_answer(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text.startswith("the "):
        text = text[4:]
    return text


def answers_match(guess: str, answers: list[str], *, threshold: float = 0.8) -> bool:
    guess_n = normalize_answer(guess)
    if not guess_n:
        return False
    for raw in answers:
        name = normalize_answer(raw)
        if not name:
            continue
        if guess_n == name:
            return True
        if difflib.SequenceMatcher(None, guess_n, name).ratio() >= threshold:
            return True
    return False


class ChannelGame:
    """A drop-in game occupying a text channel until it ends."""

    key: str = "game"
    # Seconds a game may occupy a channel before the lock is treated as stale.
    # GameManager adds a further 30s grace period on top of this.
    max_duration: int = 180

    def __init__(self, bot: SocializeBot, channel: discord.abc.Messageable, host_id: int) -> None:
        self.bot = bot
        self.channel = channel
        self.channel_id = getattr(channel, "id", 0)
        self.host_id = host_id
        self.finished = False
        self.task: asyncio.Task[Any] | None = None
        self.started_at: float = time.monotonic()
        self.message: discord.Message | None = None
        self.menu_message: discord.Message | None = None
        self._cleaned = False

    def is_stale(self) -> bool:
        return time.monotonic() - self.started_at > (self.max_duration + 30)

    async def on_message(self, message: discord.Message) -> bool:
        """Return True if the message was consumed as a winning (or otherwise final) guess."""
        return False

    async def cancel(self, reason: str | None = None) -> None:
        await self.finish()

    async def finish(self, result: str | None = None) -> None:
        """Release the channel lock, even if this game already marked itself finished."""
        self.finished = True
        # Always drop the lock first so a later exception cannot leave the channel stuck.
        self.bot.game_sessions.end(self.channel_id)
        if self.task and not self.task.done() and asyncio.current_task() is not self.task:
            self.task.cancel()
        if getattr(self, "_cleaned", False):
            return
        self._cleaned = True


class GameManager:
    def __init__(self) -> None:
        self._games: dict[int, ChannelGame] = {}
        self.menus: dict[int, discord.Message] = {}

    def remember_menu(self, channel_id: int, message: discord.Message | None) -> None:
        if message is not None:
            self.menus[channel_id] = message

    def take_menu(self, channel_id: int) -> discord.Message | None:
        return self.menus.pop(channel_id, None)

    def peek(self, channel_id: int) -> ChannelGame | None:
        """Return the occupying game, including finished or stale ones."""
        return self._games.get(channel_id)

    def get(self, channel_id: int) -> ChannelGame | None:
        game = self._games.get(channel_id)
        if game is None:
            return None
        if game.finished or game.is_stale():
            self._games.pop(channel_id, None)
            return None
        return game

    def start(self, game: ChannelGame) -> bool:
        existing = self._games.get(game.channel_id)
        if existing is not None and not existing.finished and not existing.is_stale():
            return False
        if existing is not None:
            self._games.pop(game.channel_id, None)
        game.started_at = time.monotonic()
        self._games[game.channel_id] = game
        return True

    def end(self, channel_id: int) -> None:
        self._games.pop(channel_id, None)


async def game_win_xp(bot: SocializeBot, guild_id: int) -> int:
    """XP a win is worth in this server (Games page setting; default 25)."""
    get_settings = getattr(getattr(bot, "db", None), "get_game_settings", None)
    if callable(get_settings):
        try:
            return int((await get_settings(int(guild_id))).get("win_xp") or 0)
        except Exception:
            pass
    return DEFAULT_WIN_XP


async def award_xp(bot: SocializeBot, user: discord.abc.User, channel: discord.abc.Messageable, amount: int) -> int:
    """Award game XP. Returns the amount actually added (0 when the danger level is off).

    A caller passing DEFAULT_WIN_XP means "a normal win": the server's own
    XP-per-win (Games page) is used instead. Callers passing any other amount
    (e.g. UNO's 50, HiLo's 10-per-streak) keep that exact amount.
    """
    guild = getattr(channel, "guild", None) or getattr(user, "guild", None)
    if guild is None:
        return 0
    if int(guild.id) in getattr(bot, "levels_off_guilds", set()):
        return 0
    if amount == DEFAULT_WIN_XP:
        amount = await game_win_xp(bot, int(guild.id))
    old_xp, new_xp = await bot.db.add_xp(guild.id, user.id, amount)
    leveling = bot.get_cog("Leveling")
    if leveling is not None:
        await leveling._handle_level_up(guild, user, channel, old_xp, new_xp)
    return amount


async def refuse_if_busy(ctx: discord.Interaction | Any, bot: SocializeBot) -> bool:
    """If a game is already running in this channel, tell the user and return True."""
    from utils import DANGER, embed as make_embed
    from cogs.components_v2 import disable_all_buttons, merge_card_and_view, merge_cards, merge_content_and_card, merge_content_into_layout

    channel = ctx.channel
    channel_id = getattr(channel, "id", None)
    if channel_id is None:
        return False
    existing = bot.game_sessions.get(channel_id)
    if existing is None:
        return False
    msg = "There's already a game running in this channel. Finish it or wait for it to end."
    if isinstance(ctx, discord.Interaction):
        if ctx.response.is_done():
            await ctx.followup.send(view=text_layout(msg), ephemeral=True)
        else:
            await ctx.response.send_message(view=text_layout(msg), ephemeral=True)
    else:
        await ctx.send(view=(make_embed("Game in progress", msg, color=DANGER)).to_layout(), ephemeral=True)
    return True



def dest_user(dest: discord.Interaction | Any) -> discord.abc.User:
    return dest.user if isinstance(dest, discord.Interaction) else dest.author


async def end_game_message(message, result_card, view=None, *, v1=False) -> None:
    """Disable the game's controls, then post the result as a separate message.

    V2 (default): result as a V2 card (view=...).
    V1 (flag / landmark / celebrity): result as a real discord.Embed (embed=...).
    """
    if view is not None:
        from cogs.components_v2 import disable_all_buttons
        disable_all_buttons(view)
        try:
            await message.edit(view=view)
        except Exception:
            pass
    try:
        image_url = getattr(getattr(result_card, "image", None), "url", None)
        if image_url and (image_url.startswith("attachment://") or "cdn.discordapp.com" in image_url):
            try:
                result_card.set_image(url=None)
            except Exception:
                pass
        if v1:
            embed = result_card.to_embed() if hasattr(result_card, "to_embed") else result_card
            await message.channel.send(embed=embed)
        else:
            await message.channel.send(view=result_card.to_layout() if hasattr(result_card, "to_layout") else result_card)
    except Exception:
        pass




def clean_send_kwargs(kwargs: dict) -> dict:
    """Drop file/files/attachments=None, and convert V1 embed/embeds/content to V2 view."""
    if kwargs.get("file", ...) is None:
        kwargs.pop("file", None)
    if kwargs.get("files", ...) is None:
        kwargs.pop("files", None)
    attachments = kwargs.get("attachments", ...)
    if attachments is None:
        kwargs.pop("attachments", None)
    elif attachments is not ...:
        kwargs["attachments"] = [item for item in attachments if item is not None]
    embed_val = kwargs.pop("embed", None)
    embeds_val = kwargs.pop("embeds", None)
    content_val = kwargs.pop("content", None)
    view_val = kwargs.pop("view", None)
    if embed_val is not None or embeds_val is not None:
        from cogs.components_v2 import merge_card_and_view, merge_cards, merge_content_into_layout
        card = merge_cards(list(embeds_val)) if embeds_val is not None else embed_val
        if view_val is not None:
            view = merge_card_and_view(card, view_val)
        else:
            view = card.to_layout() if hasattr(card, "to_layout") else card
        if content_val is not None:
            view = merge_content_into_layout(content_val, view)
        kwargs["view"] = view
    elif view_val is not None:
        if content_val is not None:
            from cogs.components_v2 import merge_content_into_layout
            kwargs["view"] = merge_content_into_layout(content_val, view_val)
        else:
            kwargs["view"] = view_val
    elif content_val is not None:
        from utils import text_layout
        kwargs["view"] = text_layout(str(content_val))
    return kwargs


async def send_dest(dest: discord.Interaction | Any, **kwargs) -> discord.Message | None:
    v1 = kwargs.pop("v1", False)
    if v1:
        # V1: convert any V2Card to a real discord.Embed and pass
        # embed / view / files through untouched (no V2 conversion).
        embed_val = kwargs.pop("embed", None)
        if embed_val is not None:
            kwargs["embed"] = embed_val.to_embed() if hasattr(embed_val, "to_embed") else embed_val
        embeds_val = kwargs.pop("embeds", None)
        if embeds_val is not None:
            kwargs["embeds"] = [e.to_embed() if hasattr(e, "to_embed") else e for e in embeds_val]
        for key in ("file", "files", "attachments"):
            if kwargs.get(key, ...) is None:
                kwargs.pop(key, None)
    else:
        kwargs = clean_send_kwargs(kwargs)
    view = kwargs.pop("view", None)
    embed = kwargs.pop("embed", None)
    embeds = kwargs.pop("embeds", None)
    send_kwargs = dict(kwargs)
    if view is not None:
        send_kwargs["view"] = view
    if embed is not None:
        send_kwargs["embed"] = embed
    if embeds is not None:
        send_kwargs["embeds"] = embeds
    if isinstance(dest, discord.Interaction):
        if dest.response.is_done():
            msg = await dest.followup.send(**send_kwargs)
            return msg  # type: ignore[return-value]
        await dest.response.send_message(**send_kwargs)
        return await dest.original_response()
    send_kwargs.pop("ephemeral", None)
    return await dest.send(**send_kwargs)


async def send_file_message(dest, file):
    if isinstance(dest, discord.Interaction):
        if dest.response.is_done():
            m = await dest.followup.send(file=file)
            return m
        await dest.response.send_message(file=file)
        return await dest.original_response()
    return await dest.send(file=file)


async def launch_channel_game(dest: discord.Interaction | Any, bot: Any, factory) -> ChannelGame | None:
    """Create and register a channel game, or refuse if one is already running."""
    if await refuse_if_busy(dest, bot):
        return None
    channel = dest.channel
    user = dest_user(dest)
    game = factory(bot, channel, user.id)
    game.menu_message = bot.game_sessions.take_menu(getattr(channel, "id", 0))
    if not bot.game_sessions.start(game):
        # Race: another game started in between.
        if isinstance(dest, discord.Interaction) and not dest.response.is_done():
            await dest.response.send_message(view=text_layout("There's already a game running in this channel."), ephemeral=True)
        elif not isinstance(dest, discord.Interaction):
            from utils import DANGER, embed as make_embed
            await dest.send(view=(make_embed("Game in progress", "There's already a game running in this channel.", color=DANGER)).to_layout(), ephemeral=True)
        return None
    return game
