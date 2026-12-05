"""Troll: staff-only, timed message transforms for one member.

`.troll @user <effect> [minutes]` (default 60, max 1440). Staff only.
While active, the member's messages are deleted and re-posted via a
webhook as themselves with the effect applied. Mentions, URLs and custom
emoji are kept intact. `.troll list` shows active trolls, `.troll off`
clears one. Effects expire automatically.

Channel gating: `.troll channels` / `.setchannel troll #ch` / dashboard
Channels page pick where effects apply. No troll channels set = effects
apply everywhere (old behaviour). Once any are set, a trolled member's
messages are only transformed in those channels (threads count as their
parent channel); everywhere else their messages stay untouched.

Delete/re-post: the original is only deleted AFTER the webhook re-post
succeeds, so a failed re-post never eats the message. The webhook call
never passes files=None / content=None / thread=None (discord.py >= 2.4
raises TypeError on files=None, which used to kill every plain-text
trolled message before the delete ever ran).
"""
from __future__ import annotations
import io, logging, random, re, time
from typing import TYPE_CHECKING
import discord
from discord import app_commands
from discord.ext import commands
from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed, NO_MENTIONS
if TYPE_CHECKING:
    from main import SocializeBot
log = logging.getLogger("socialize.troll")
SCHEMA = """
CREATE TABLE IF NOT EXISTS troll_effects (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, effect TEXT NOT NULL,
    expires_at REAL NOT NULL, set_by INTEGER, message_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id));
"""
EFFECTS = ("drunk", "uwu", "farter", "weirdcaps", "scrambled", "reversed", "upsidedown", "invisible", "wubba", "rickroller")
EFFECT_DESCRIPTIONS = {
    "drunk": "Slurred, stumbling text.", "uwu": "Uwu-ified text.", "farter": "Adds *fart* noises.",
    "weirdcaps": "rAnDoM CaPs.", "scrambled": "Shuffles the middle of words.",
    "reversed": "Reverses the message.", "upsidedown": "Flips the message upside down.",
    "invisible": "Hides the message in a spoiler.", "wubba": "Wubba lubba dub dub.",
    "rickroller": "Replaces the message with a Rick Astley line.",
}
_ATOMIC_RE = re.compile(r"(<@!?\d+>|<@&\d+>|<#\d+>|<a?:[A-Za-z0-9_]+:\d+>|https?://\S+|www\.\S+)")
RICK_LINES = ["Never gonna give you up", "Never gonna let you down", "Never gonna run around and desert you", "Never gonna make you cry", "Never gonna say goodbye", "Never gonna tell a lie and hurt you", "We are no strangers to love", "You know the rules and so do I"]
_FLIP_MAP = {
    "a": "ɐ", "b": "q", "c": "ɔ", "d": "p", "e": "ǝ", "f": "ɟ", "g": "ɓ", "h": "ɥ", "i": "ᴉ", "j": "ɾ", "k": "ʞ", "l": "l", "m": "ɯ",
    "n": "u", "o": "o", "p": "d", "q": "b", "r": "ɹ", "s": "s", "t": "ʇ", "u": "n", "v": "ʌ", "w": "ʍ", "x": "x", "y": "ʎ", "z": "z",
    "A": "∀", "B": "𐐒", "C": "Ɔ", "D": "𐐘", "E": "Ǝ", "F": "Ⅎ", "G": "⅁", "H": "H", "I": "I", "J": "J", "K": "K", "L": "⅂", "M": "W",
    "N": "N", "O": "O", "P": "Ԁ", "Q": "Ό", "R": "ᴚ", "S": "S", "T": "⊥", "U": "∩", "V": "Λ", "W": "M", "X": "X", "Y": "⅄", "Z": "Z",
}

def _flip_text(s: str) -> str:
    return "".join(_FLIP_MAP.get(c, c) for c in s)

def _split_atomic(text: str) -> list[tuple[bool, str]]:
    """Split into (is_atomic, chunk). Atomic chunks are never transformed."""
    parts = _ATOMIC_RE.split(text or "")
    out = []
    for p in parts:
        if not p: continue
        out.append((_ATOMIC_RE.fullmatch(p) is not None, p))
    return out

def _transform_text_chunk(effect: str, chunk: str, rng: random.Random, counter: int = 0) -> str:
    if effect == "drunk":
        out = []
        for w in chunk.split(" "):
            if len(w) > 4 and rng.random() < 0.4: w = w + ("h" * rng.randint(1, 2))
            if rng.random() < 0.15: w = w + " *hic*"
            out.append(w)
        return " ".join(out)
    if effect == "uwu":
        s = chunk.replace("r", "w").replace("l", "w").replace("R", "W").replace("L", "W")
        s = re.sub(r"\b(no|yes)\b", lambda m: "nyo" if m.group(1) == "no" else "y-ye", s, flags=re.I)
        if rng.random() < 0.5: s = s + " uwu"
        return s
    if effect == "farter":
        noises = ["*pfffft*", "*fart*", "*brrrp*", "*toot*"]
        words = chunk.split(" ")
        if words: words.insert(rng.randrange(len(words) + 1), rng.choice(noises))
        return " ".join(words)
    if effect == "weirdcaps":
        return "".join(c.upper() if rng.random() < 0.5 else c.lower() for c in chunk)
    if effect == "scrambled":
        def _scr(m):
            w = m.group(0)
            if len(w) <= 3: return w
            mid = list(w[1:-1]); rng.shuffle(mid); return w[0] + "".join(mid) + w[-1]
        return re.sub(r"[A-Za-z]{4,}", _scr, chunk)
    if effect == "reversed":
        return chunk[::-1]
    if effect == "upsidedown":
        return _flip_text(chunk)[::-1]
    if effect == "wubba":
        return chunk + (" wubba lubba dub dub" if rng.random() < 0.7 else " wubba")
    return chunk

def apply_troll(effect: str, text: str, *, rng: random.Random | None = None, counter: int = 0) -> str:
    """Apply an effect, keeping mentions/URLs/emoji intact. Pure - used by tests."""
    if effect not in EFFECTS: raise ValueError(f"Unknown troll effect: {effect}")
    if effect == "rickroller": return RICK_LINES[counter % len(RICK_LINES)]
    if effect == "invisible": return f"||{text}||"
    rng = rng or random.Random()
    chunks = _split_atomic(text or "")
    if effect == "reversed":
        # Reverse token order, reverse chars inside text chunks, keep atomic tokens in place (readable).
        text_chunks = [c for is_a, c in chunks if not is_a]
        reversed_text = " ".join(_transform_text_chunk("reversed", c, rng, counter) for c in reversed(text_chunks))
        # Simpler deterministic behaviour: reverse the whole non-atomic text, atomic tokens stay where they were.
        # Rebuild: replace each text chunk with the reversed whole, split across chunks is lossy, so instead reverse per-chunk and reverse chunk order.
        out = []
        text_idx = len(text_chunks) - 1
        for is_a, c in chunks:
            if is_a: out.append(c)
            else:
                out.append(_transform_text_chunk("reversed", text_chunks[text_idx], rng, counter)); text_idx -= 1
        return "".join(out)
    if effect == "upsidedown":
        out = []
        for is_a, c in reversed(chunks):
            out.append(c if is_a else _transform_text_chunk("upsidedown", c, rng, counter))
        return "".join(out)
    return "".join(c if is_a else _transform_text_chunk(effect, c, rng, counter) for is_a, c in chunks)

def is_staff_member(member) -> bool:
    if getattr(member, "id", None) is not None and getattr(getattr(member, "guild", None), "owner_id", None) == member.id: return True
    perms = getattr(member, "guild_permissions", None)
    if perms is None: return False
    return bool(perms.administrator or perms.manage_guild or perms.manage_roles or perms.ban_members or perms.kick_members or perms.moderate_members or perms.manage_channels or perms.manage_messages)

def parse_troll_args(args: str) -> tuple[str | None, int | None]:
    """Parse '<effect> [minutes]' after the member. Returns (effect, minutes) or (None, None)."""
    parts = (args or "").strip().split()
    if not parts: return None, None
    effect = parts[0].lower()
    if effect in ("off", "clear", "remove"): return "off", None
    if effect not in EFFECTS: return None, None
    minutes = 60
    if len(parts) > 1:
        try: minutes = int(parts[1])
        except ValueError: return None, None
    return effect, max(1, min(1440, minutes))

def troll_applies_in_channel(allowed_ids, channel_id: int, parent_id: int | None = None) -> bool:
    """Pure channel gate. Empty allowlist = everywhere (backwards compatible).
    Threads count as their parent channel."""
    if not allowed_ids:
        return True
    allowed = {int(x) for x in allowed_ids}
    if int(channel_id) in allowed:
        return True
    return parent_id is not None and int(parent_id) in allowed


def build_troll_webhook_kwargs(content: str, username: str, avatar_url: str | None, files, thread) -> dict:
    """Build webhook.send kwargs. NEVER includes files=None / content=None /
    thread=None: discord.py >= 2.4 iterates `files` unconditionally, so
    files=None raises TypeError and kills the send (and therefore the
    delete, which only runs after a successful send).
    """
    kwargs: dict = {
        "username": username,
        "allowed_mentions": discord.AllowedMentions(users=True, roles=False, everyone=False, replied_user=False),
        "wait": False,
    }
    if (content or "").strip():
        kwargs["content"] = content[:2000]
    if avatar_url:
        kwargs["avatar_url"] = avatar_url
    if files:
        kwargs["files"] = files
    if thread is not None:
        kwargs["thread"] = thread
    return kwargs


class Troll(commands.Cog):
    """Staff-only timed message transforms."""
    def __init__(self, bot): self.bot = bot; self._webhooks: dict[int, discord.Webhook] = {}
    async def cog_load(self):
        await self.bot.db.db.executescript(SCHEMA); await self.bot.db.db.commit()
    async def get_effect(self, guild_id, user_id):
        cur = await self.bot.db.db.execute("SELECT * FROM troll_effects WHERE guild_id=? AND user_id=?", (guild_id, user_id))
        row = await cur.fetchone()
        if row is None: return None
        if float(row["expires_at"]) <= time.time():
            await self.clear(guild_id, user_id); return None
        return row
    async def set_effect(self, guild_id, user_id, effect, minutes, set_by):
        await self.bot.db.db.execute("INSERT INTO troll_effects (guild_id,user_id,effect,expires_at,set_by,message_count) VALUES (?,?,?,?,?,0) ON CONFLICT(guild_id,user_id) DO UPDATE SET effect=excluded.effect, expires_at=excluded.expires_at, set_by=excluded.set_by, message_count=0", (guild_id, user_id, effect, time.time() + minutes * 60, set_by))
        await self.bot.db.db.commit()
    async def clear(self, guild_id, user_id) -> bool:
        cur = await self.bot.db.db.execute("DELETE FROM troll_effects WHERE guild_id=? AND user_id=?", (guild_id, user_id)); await self.bot.db.db.commit(); return cur.rowcount > 0
    async def list_effects(self, guild_id):
        cur = await self.bot.db.db.execute("SELECT * FROM troll_effects WHERE guild_id=? AND expires_at>? ORDER BY expires_at", (guild_id, time.time()))
        return await cur.fetchall()
    async def troll_channel_ids(self, guild_id: int) -> list[int]:
        """Troll channels for a guild. [] = no restriction (everywhere)."""
        try:
            ids = await self.bot.db.get_feature_channels(guild_id, "troll")
        except Exception:
            # [] means "everywhere": never fail open silently on a DB error.
            log.warning("Troll: could not load troll channels for guild %s", guild_id, exc_info=True)
            return []
        return [int(x) for x in (ids or [])]

    async def troll_applies_here(self, guild_id: int, channel) -> bool:
        parent = getattr(channel, "parent", None)
        parent_id = getattr(parent, "id", None)
        return troll_applies_in_channel(await self.troll_channel_ids(guild_id), channel.id, parent_id)

    async def _webhook(self, channel):
        parent = getattr(channel, "parent", None) or channel
        if parent.id in self._webhooks:
            return self._webhooks[parent.id]
        try:
            for wh in await parent.webhooks():
                if wh.user and self.bot.user and wh.user.id == self.bot.user.id and wh.name == "Troll":
                    self._webhooks[parent.id] = wh
                    return wh
            wh = await parent.create_webhook(name="Troll", reason="Repost trolled messages as the author")
            self._webhooks[parent.id] = wh
            return wh
        except (discord.Forbidden, discord.HTTPException) as e:
            log.warning("Troll: cannot get/create webhook in #%s (%s): %s",
                        getattr(parent, "name", parent.id), parent.id, e)
            return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        if getattr(message, "webhook_id", None) is not None:
            return
        if not await self.troll_applies_here(message.guild.id, message.channel):
            return
        content = message.content or ""
        if content.startswith((".", "+", "-", "/", "!")):
            return
        if not content.strip() and not message.attachments:
            return
        row = await self.get_effect(message.guild.id, message.author.id)
        if row is None:
            return
        effect = row["effect"]
        counter = int(row["message_count"] or 0)
        webhook = await self._webhook(message.channel)
        if webhook is None:
            log.warning("Troll: no webhook in #%s (%s), leaving message from %s untouched",
                        getattr(message.channel, "name", message.channel.id), message.channel.id, message.author.id)
            return
        transformed = apply_troll(effect, content, rng=random.Random(), counter=counter) if content.strip() else ""
        files = []
        attachment_failed = False
        for att in message.attachments:
            try:
                data = await att.read()
                if len(data) > 8_000_000:
                    # Can't re-post this file, so don't delete the original.
                    attachment_failed = True
                    break
                files.append(discord.File(fp=io.BytesIO(data), filename=att.filename))
            except Exception:
                # Never delete the original if the re-post would drop an
                # attachment the user sent — leave the message untouched.
                log.warning("Troll: could not read attachment %s in #%s (%s)",
                            att.filename, getattr(message.channel, "name", message.channel.id),
                            message.channel.id, exc_info=True)
                attachment_failed = True
                break
        if attachment_failed:
            return
        prefix = ""
        if message.reference is not None and message.reference.resolved is not None:
            ref = message.reference.resolved
            preview = (getattr(ref, "content", "") or "").strip().replace("\n", " ")[:100]
            if preview:
                prefix = f"> {preview}\n"
        body = (prefix + transformed)[:2000] if (prefix + transformed).strip() else ""
        kwargs = build_troll_webhook_kwargs(
            body, message.author.display_name,
            message.author.display_avatar.url if message.author.display_avatar else None,
            files, message.channel if isinstance(message.channel, discord.Thread) else None,
        )
        try:
            await webhook.send(**kwargs)
        except (discord.NotFound, discord.Forbidden) as e:
            parent = getattr(message.channel, "parent", None) or message.channel
            self._webhooks.pop(parent.id, None)
            try:
                webhook = await self._webhook(message.channel)
                if webhook is None:
                    return
                await webhook.send(**kwargs)
            except Exception:
                log.warning("Troll: webhook re-post failed in #%s (%s): %s",
                            getattr(message.channel, "name", message.channel.id), message.channel.id, e)
                return
        except Exception:
            log.exception("Troll: webhook re-post failed in #%s (%s)",
                          getattr(message.channel, "name", message.channel.id), message.channel.id)
            return
        try:
            await message.delete()
        except (discord.Forbidden, discord.HTTPException, discord.NotFound) as e:
            log.warning("Troll: re-posted but could not delete original in #%s (%s) - bot needs Manage Messages: %s",
                        getattr(message.channel, "name", message.channel.id), message.channel.id, e)
            return
        await self.bot.db.db.execute("UPDATE troll_effects SET message_count=message_count+1 WHERE guild_id=? AND user_id=?", (message.guild.id, message.author.id))
        await self.bot.db.db.commit()

    @commands.hybrid_group(name="troll", description="Staff-only: apply a timed message effect to a member.", invoke_without_command=True)
    @commands.guild_only()
    @app_commands.describe(member="Who to troll.", effect="Effect name, or 'off' to clear.", minutes="Minutes (1-1440, default 60).")
    async def troll(self, ctx, member: discord.Member | None = None, effect: str | None = None, minutes: int | None = None):
        assert ctx.guild
        if member is None:
            await ctx.send(view=(make_embed("Troll", "Usage: `.troll @user <effect> [minutes]`\nEffects: " + ", ".join(f"**{e}**" for e in EFFECTS) + "\n`.troll list` shows active trolls. Staff only.\nEffects only apply in troll channels (`.troll channels`, `.setchannel troll #ch`, or the dashboard Channels page) - if none are set, they apply everywhere.", color=COLOR)).to_layout(), ephemeral=True); return
        if not is_staff_member(ctx.author):
            await ctx.send(view=(make_embed("Staff only", "Only staff can troll someone.", color=DANGER)).to_layout(), ephemeral=True); return
        if member.id == ctx.author.id:
            await ctx.send(view=(make_embed("No", "You can't troll yourself.", color=DANGER)).to_layout(), ephemeral=True); return
        if member.bot:
            await ctx.send(view=(make_embed("No", "Bots can't be trolled.", color=DANGER)).to_layout(), ephemeral=True); return
        if is_staff_member(member) and ctx.guild.owner_id != ctx.author.id:
            await ctx.send(view=(make_embed("No", "You can't troll another staff member.", color=DANGER)).to_layout(), ephemeral=True); return
        eff_raw = (effect or "").strip().lower()
        if eff_raw in ("off", "clear", "remove"):
            ok = await self.clear(ctx.guild.id, member.id)
            await ctx.send(view=(make_embed("Troll cleared", f"{member.mention} is no longer trolled." if ok else f"{member.mention} wasn't trolled.", color=SUCCESS)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if eff_raw not in EFFECTS:
            await ctx.send(view=(make_embed("Unknown effect", f"Effects: {', '.join(EFFECTS)}", color=DANGER)).to_layout(), ephemeral=True); return
        mins = 60 if minutes is None else max(1, min(1440, int(minutes)))
        await self.set_effect(ctx.guild.id, member.id, eff_raw, mins, ctx.author.id)
        await ctx.send(view=(make_embed("Trolled", f"{member.mention} is now **{eff_raw}** for **{mins} minute(s)**.\n{EFFECT_DESCRIPTIONS[eff_raw]}\nClear it with `.troll @user off`.", color=SUCCESS)).to_layout(), allowed_mentions=NO_MENTIONS)
    @troll.command(name="list", description="Show active trolls in this server.")
    @commands.guild_only()
    async def troll_list(self, ctx):
        assert ctx.guild
        if not is_staff_member(ctx.author):
            await ctx.send(view=(make_embed("Staff only", "Only staff can list active trolls.", color=DANGER)).to_layout(), ephemeral=True); return
        rows = await self.list_effects(ctx.guild.id)
        if not rows:
            await ctx.send(view=(make_embed("Troll", "No one is being trolled right now.", color=COLOR)).to_layout(), ephemeral=True); return
        lines = []
        for r in rows:
            left = max(0, int(float(r["expires_at"]) - time.time()))
            lines.append(f"• <@{int(r['user_id'])}> — **{r['effect']}** · {left // 60}m left")
        chan_ids = await self.troll_channel_ids(ctx.guild.id)
        if chan_ids:
            lines.append(f"\n_Troll effects only apply in: {', '.join(f'<#{c}>' for c in chan_ids)}_")
        else:
            lines.append("\n_Troll effects apply in every channel (no troll channels set)._")
        await ctx.send(view=(make_embed("Active trolls", "\n".join(lines), color=COLOR)).to_layout(), allowed_mentions=NO_MENTIONS)
    @troll.command(name="clear", description="Clear a troll effect from a member.")
    @commands.guild_only()
    @app_commands.describe(member="Who to untroll.")
    async def troll_clear(self, ctx, member: discord.Member):
        assert ctx.guild
        if not is_staff_member(ctx.author):
            await ctx.send(view=(make_embed("Staff only", "Only staff can clear a troll effect.", color=DANGER)).to_layout(), ephemeral=True); return
        ok = await self.clear(ctx.guild.id, member.id)
        await ctx.send(view=(make_embed("Troll cleared", f"{member.mention} is no longer trolled." if ok else f"{member.mention} wasn't trolled.", color=SUCCESS)).to_layout(), allowed_mentions=NO_MENTIONS)

    @troll.command(name="channels", description="Show or set which channels troll effects apply in.")
    @commands.guild_only()
    @app_commands.describe(action="list, add, remove or clear.", channel="Channel to add or remove.")
    @app_commands.choices(action=[
        app_commands.Choice(name="list", value="list"),
        app_commands.Choice(name="add", value="add"),
        app_commands.Choice(name="remove", value="remove"),
        app_commands.Choice(name="clear", value="clear"),
    ])
    async def troll_channels(self, ctx, action: str | None = None, channel: discord.TextChannel | None = None):
        assert ctx.guild
        if not is_staff_member(ctx.author):
            await ctx.send(view=(make_embed("Staff only", "Only staff can set troll channels.", color=DANGER)).to_layout(), ephemeral=True); return
        act = (action or "list").strip().lower()
        ids = await self.troll_channel_ids(ctx.guild.id)
        if act == "list":
            if not ids:
                text = "No troll channels set - troll effects apply in **every** channel."
            else:
                text = "Troll effects only apply in: " + ", ".join(f"<#{c}>" for c in ids) + "\nSet with `.troll channels add #channel`, or the dashboard Channels page."
            await ctx.send(view=(make_embed("Troll channels", text, color=COLOR)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if act == "add":
            if channel is None:
                await ctx.send(view=(make_embed("Channel required", "Use `.troll channels add #channel`.", color=DANGER)).to_layout(), ephemeral=True); return
            added = await self.bot.db.add_feature_channel(ctx.guild.id, "troll", channel.id)
            ids = await self.troll_channel_ids(ctx.guild.id)
            await ctx.send(view=(make_embed("Already set" if not added else "Troll channel added", f"{channel.mention} is already a troll channel." if not added else f"Troll effects now apply in {channel.mention}.\nCurrent: " + ", ".join(f"<#{c}>" for c in ids), color=WARNING if not added else SUCCESS)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if act == "remove":
            if channel is None:
                await ctx.send(view=(make_embed("Channel required", "Use `.troll channels remove #channel`.", color=DANGER)).to_layout(), ephemeral=True); return
            removed = await self.bot.db.remove_feature_channel(ctx.guild.id, "troll", channel.id)
            ids = await self.troll_channel_ids(ctx.guild.id)
            await ctx.send(view=(make_embed("Channel removed" if removed else "Nothing to remove", f"Removed {channel.mention} from troll channels.\nCurrent: " + (", ".join(f"<#{c}>" for c in ids) or "none - effects apply everywhere") if removed else f"{channel.mention} is not a troll channel.", color=SUCCESS if removed else DANGER)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if act == "clear":
            await self.bot.db.remove_feature_channel(ctx.guild.id, "troll", None)
            await ctx.send(view=(make_embed("Troll channels cleared", "Troll effects now apply in **every** channel.", color=SUCCESS)).to_layout(), allowed_mentions=NO_MENTIONS); return
        await ctx.send(view=(make_embed("Unknown action", "Use `list`, `add`, `remove` or `clear`.", color=DANGER)).to_layout(), ephemeral=True)

    @troll.command(name="check", description="Check whether the bot can actually troll in a channel (webhooks + delete).")
    @commands.guild_only()
    @app_commands.describe(channel="Channel to check (default: this one).")
    async def troll_check(self, ctx, channel: discord.TextChannel | None = None):
        assert ctx.guild
        if not is_staff_member(ctx.author):
            await ctx.send(view=(make_embed("Staff only", "Only staff can run troll checks.", color=DANGER)).to_layout(), ephemeral=True); return
        target = channel or ctx.channel
        parent = getattr(target, "parent", None) or target
        me = ctx.guild.me
        perms = parent.permissions_for(me) if me else None
        can_webhook = bool(perms and perms.manage_webhooks)
        can_delete = bool(perms and perms.manage_messages)
        can_read = bool(perms and perms.read_messages)
        ids = await self.troll_channel_ids(ctx.guild.id)
        applies = troll_applies_in_channel(ids, target.id, getattr(getattr(target, "parent", None), "id", None))
        lines = [
            f"Channel: {target.mention}",
            f"Troll channels set: " + (", ".join(f"<#{c}>" for c in ids) if ids else "none (effects apply everywhere)"),
            f"Effects apply here: {'Yes' if applies else 'No - this channel is not a troll channel'}",
            f"Read Messages: {'Yes' if can_read else 'NO - grant it'}",
            f"Manage Webhooks: {'Yes' if can_webhook else 'NO - the re-post cannot be created without it'}",
            f"Manage Messages: {'Yes' if can_delete else 'NO - the original cannot be deleted without it'}",
        ]
        if applies and can_webhook and can_delete and can_read:
            lines.append("\nTroll should work here. If it still does not, check the bot log for `Troll:` warnings.")
        else:
            lines.append("\nFix the NO lines above (Server Settings > Roles > this bot's role, or the channel's own permission overwrites), then try again.")
        await ctx.send(view=(make_embed("Troll check", "\n".join(lines), color=SUCCESS if (applies and can_webhook and can_delete and can_read) else DANGER)).to_layout(), allowed_mentions=NO_MENTIONS)

async def setup(bot): await bot.add_cog(Troll(bot))
