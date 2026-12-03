"""Rep (+rep / -rep): a per-server score members give each other.

Prefix only: `+rep @user` and `-rep @user`. One vote per giver ->
target per 10 minutes, max 3 reps given per giver per UTC day, no voting
for yourself, no voting for bots.
`.rep` shows your score, `.rep top` / `.rep bottom` are paginated
leaderboards (10 per page, prev/next buttons).

A successful vote pings the target with a "New Reputation" card. The ping
lives INSIDE the Components V2 layout as a top-level TextDisplay:
Discord rejects `content=` on any message that uses
MessageFlags.IS_COMPONENTS_V2 (400 Bad Request, "The 'content' field
cannot be used when using MessageFlags.IS_COMPONENTS_V2"), which is what
crashed on_message before. The "reps left" line is the TARGET's remaining
daily allowance.
"""
from __future__ import annotations
import datetime, logging, re, time
from typing import TYPE_CHECKING
import discord
from discord import app_commands
from discord.ext import commands
from utils import COLOR, DANGER, SUCCESS, WARNING, embed as make_embed, NO_MENTIONS, SAFE_MENTIONS
if TYPE_CHECKING:
    from main import SocializeBot
log = logging.getLogger("socialize.respect")
COOLDOWN_SECONDS = 600
PAGE_SIZE = 10
DAILY_LIMIT = 3
SCHEMA = """
CREATE TABLE IF NOT EXISTS respect_scores (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    score INTEGER NOT NULL DEFAULT 0, given INTEGER NOT NULL DEFAULT 0, received INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id));
CREATE TABLE IF NOT EXISTS respect_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
    giver_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
    delta INTEGER NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_respect_log_giver ON respect_log(guild_id, giver_id, target_id, created_at);
"""
_MENTION_RE = re.compile(r"<@!?(\d{15,25})>")

def paginate(items, page: int, per_page: int = PAGE_SIZE) -> tuple[list, int, int]:
    """Return (page_items, total_pages, clamped_page). Pure - used by tests."""
    total = max(1, (len(items) + per_page - 1) // per_page)
    page = max(1, min(page, total))
    start = (page - 1) * per_page
    return items[start:start + per_page], total, page

def cooldown_remaining(last_at: float | None, now: float | None = None) -> float:
    """Seconds left on a giver->target cooldown, 0 when free. Pure."""
    if last_at is None: return 0.0
    return max(0.0, COOLDOWN_SECONDS - ((now if now is not None else time.time()) - float(last_at)))

def start_of_day_utc(ts: float | None = None) -> float:
    """UTC-midnight timestamp for the day containing `ts` (now if omitted). Pure."""
    dt = datetime.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=datetime.timezone.utc)
    return dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

def reps_left_today(given_today: int, limit: int = DAILY_LIMIT) -> int:
    """Daily allowance left after `given_today` reps. Pure."""
    return max(0, int(limit) - int(given_today))

def parse_rep_command(content: str) -> tuple[int | None, str | None]:
    """Parse '+rep @user' / '-rep @user'. Returns (delta, rest) or (None, None)."""
    text = (content or "").strip()
    parts = text.split(None, 1)
    if len(parts) < 2: return None, None
    first = parts[0].lower()
    if first == "+rep": return 1, parts[1]
    if first == "-rep": return -1, parts[1]
    return None, None

# Old name, new behaviour: +respect / -respect no longer trigger anything.
parse_respect_command = parse_rep_command

def format_score(score: int) -> str:
    if score > 0: return f"+{score}"
    return str(score)

def build_rep_card(giver_mention: str, target_avatar_url: str | None, delta: int, reps_left: int):
    """The "New Reputation" card from the reference screenshot. Pure."""
    word = "positive" if delta > 0 else "negative"
    icon = "💠" if delta > 0 else "💔"
    noun = "rep" if reps_left == 1 else "reps"
    desc = (f"{icon} You were given 1 {word} rep from {giver_mention}\n"
            f"Use .rep to check your reputation | You have {reps_left} {noun} left today")
    card = make_embed("New Reputation", desc, color=SUCCESS if delta > 0 else DANGER)
    if target_avatar_url:
        card.set_thumbnail(url=target_avatar_url)
    return card

def _rep_layout(card, target_id: int, plus_btn, minus_btn):
    """Card + ping + Rep Back buttons as ONE Components V2 LayoutView.

    The target ping is a top-level TextDisplay, NOT `content=` — Discord
    rejects `content` on any message that uses IS_COMPONENTS_V2 (400).
    """
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.TextDisplay(f"<@{target_id}>"))
    card_view = card.to_layout()
    for child in list(getattr(card_view, "children", []) or []):
        view.add_item(child)
    view.add_item(discord.ui.ActionRow(plus_btn, minus_btn))
    return view

def build_rep_view(cog, guild_id: int, giver_id: int, target_id: int, card):
    """Card + +Rep Back / -Rep Back buttons, as one LayoutView."""
    plus_btn = discord.ui.Button(label="+Rep Back", style=discord.ButtonStyle.success, emoji="👍")
    minus_btn = discord.ui.Button(label="-Rep Back", style=discord.ButtonStyle.danger, emoji="👎")

    async def _rep_back(interaction, delta: int):
        if interaction.user.id != target_id:
            await interaction.response.send_message(view=(make_embed("Not yours", f"Only <@{target_id}> can rep back on this one.", color=DANGER)).to_layout(), ephemeral=True); return
        ok, remaining, daily = await cog.apply_vote(guild_id, target_id, giver_id, delta)
        if daily:
            await interaction.response.send_message(view=(make_embed("Out of reps", f"You've used all **{DAILY_LIMIT}** reps for today. Come back tomorrow.", color=WARNING)).to_layout(), ephemeral=True); return
        if not ok:
            mins = int(remaining // 60); secs = int(remaining % 60)
            await interaction.response.send_message(view=(make_embed("Slow down", f"You already gave rep to <@{giver_id}> recently. Try again in **{mins}m {secs}s**.", color=WARNING)).to_layout(), ephemeral=True); return
        plus_btn.disabled = True
        minus_btn.disabled = True
        await interaction.response.edit_message(view=_rep_layout(card, target_id, plus_btn, minus_btn))
        word = "+1" if delta > 0 else "-1"
        await interaction.followup.send(view=(make_embed("Rep back", f"You gave **{word}** rep back to <@{giver_id}>.", color=SUCCESS if delta > 0 else WARNING)).to_layout(), ephemeral=True)

    async def _plus(interaction): await _rep_back(interaction, 1)
    async def _minus(interaction): await _rep_back(interaction, -1)
    plus_btn.callback = _plus
    minus_btn.callback = _minus
    return _rep_layout(card, target_id, plus_btn, minus_btn)

class RepPageView(discord.ui.LayoutView):
    def __init__(self, cog, guild, *, direction: str, page: int, invoker_id: int):
        super().__init__(timeout=120)
        self.cog, self.guild, self.direction, self.page, self.invoker_id = cog, guild, direction, page, invoker_id
        self.prev_btn = discord.ui.Button(label="◀ Prev", style=discord.ButtonStyle.secondary, disabled=page <= 1)
        self.prev_btn.callback = self._prev
        self.next_btn = discord.ui.Button(label="Next ▶", style=discord.ButtonStyle.secondary)
        self.next_btn.callback = self._next
        self.add_item(discord.ui.ActionRow(self.prev_btn, self.next_btn))
    async def _go(self, interaction, page):
        if interaction.user.id != self.invoker_id:
            await interaction.response.send_message(view=(make_embed("Not yours", "Only the person who ran the command can flip pages.", color=DANGER)).to_layout(), ephemeral=True); return
        self.page = page
        rows = await self.cog.top_rows(self.guild.id, self.direction, 1000)
        page_items, total, clamped = paginate(rows, page)
        self.page = clamped
        self.prev_btn.disabled = clamped <= 1
        self.next_btn.disabled = clamped >= total
        embed = self.cog.build_board(self.guild, self.direction, page_items, clamped, total)
        await interaction.response.edit_message(view=embed.to_layout())
    async def _prev(self, interaction): await self._go(interaction, self.page - 1)
    async def _next(self, interaction): await self._go(interaction, self.page + 1)

# Old class name kept as an alias.
RespectPageView = RepPageView

class Rep(commands.Cog):
    """+rep / -rep and leaderboards."""
    def __init__(self, bot): self.bot = bot
    async def cog_load(self):
        await self.bot.db.db.executescript(SCHEMA); await self.bot.db.db.commit()
    async def get_score(self, guild_id, user_id) -> dict:
        cur = await self.bot.db.db.execute("SELECT * FROM respect_scores WHERE guild_id=? AND user_id=?", (guild_id, user_id))
        row = await cur.fetchone()
        if row is None: return {"score": 0, "given": 0, "received": 0}
        return {"score": int(row["score"]), "given": int(row["given"]), "received": int(row["received"])}
    async def last_vote(self, guild_id, giver_id, target_id):
        cur = await self.bot.db.db.execute("SELECT created_at FROM respect_log WHERE guild_id=? AND giver_id=? AND target_id=? ORDER BY created_at DESC LIMIT 1", (guild_id, giver_id, target_id))
        row = await cur.fetchone(); return float(row[0]) if row else None
    async def given_today(self, guild_id, giver_id, now: float | None = None) -> int:
        """Reps this giver has already given today (UTC)."""
        cur = await self.bot.db.db.execute("SELECT COUNT(*) FROM respect_log WHERE guild_id=? AND giver_id=? AND created_at>=?", (guild_id, giver_id, start_of_day_utc(now)))
        row = await cur.fetchone(); return int(row[0]) if row else 0
    async def reps_left(self, guild_id, giver_id, now: float | None = None) -> int:
        return reps_left_today(await self.given_today(guild_id, giver_id, now))
    async def apply_vote(self, guild_id, giver_id, target_id, delta) -> tuple[bool, float, bool]:
        """Returns (applied, cooldown_remaining, daily_exhausted)."""
        remaining = cooldown_remaining(await self.last_vote(guild_id, giver_id, target_id))
        if remaining > 0: return False, remaining, False
        if await self.given_today(guild_id, giver_id) >= DAILY_LIMIT: return False, 0.0, True
        now = time.time()
        await self.bot.db.db.execute("INSERT INTO respect_log (guild_id,giver_id,target_id,delta,created_at) VALUES (?,?,?,?,?)", (guild_id, giver_id, target_id, delta, now))
        await self.bot.db.db.execute("INSERT INTO respect_scores (guild_id,user_id,score,given,received) VALUES (?,?,0,0,0) ON CONFLICT(guild_id,user_id) DO NOTHING", (guild_id, target_id))
        await self.bot.db.db.execute("INSERT INTO respect_scores (guild_id,user_id,score,given,received) VALUES (?,?,0,0,0) ON CONFLICT(guild_id,user_id) DO NOTHING", (guild_id, giver_id))
        await self.bot.db.db.execute("UPDATE respect_scores SET score=score+?, received=received+1 WHERE guild_id=? AND user_id=?", (delta, guild_id, target_id))
        await self.bot.db.db.execute("UPDATE respect_scores SET given=given+1 WHERE guild_id=? AND user_id=?", (guild_id, giver_id))
        await self.bot.db.db.commit(); return True, 0.0, False
    async def top_rows(self, guild_id, direction, limit=1000):
        order = "score DESC, received DESC" if direction == "top" else "score ASC, received DESC"
        cur = await self.bot.db.db.execute(f"SELECT user_id, score, given, received FROM respect_scores WHERE guild_id=? ORDER BY {order} LIMIT ?", (guild_id, limit))
        return await cur.fetchall()
    def build_board(self, guild, direction, page_items, page, total):
        title = "Most respected" if direction == "top" else "Most disrespected"
        lines = []
        start = (page - 1) * PAGE_SIZE
        for i, row in enumerate(page_items, start=start + 1):
            member = guild.get_member(int(row["user_id"])) if hasattr(guild, "get_member") else None
            name = member.mention if member else f"<@{int(row['user_id'])}>"
            lines.append(f"**{i}.** {name} — **{format_score(int(row['score']))}** ({int(row['received'])} votes)")
        body = "\n".join(lines) if lines else "No votes yet. Try `+respect @someone`."
        body += f"\n\nPage {page}/{total}"
        return make_embed(title, body, color=COLOR)
    async def _resolve_target(self, guild, rest: str):
        rest = (rest or "").strip()
        m = _MENTION_RE.search(rest)
        if m:
            member = guild.get_member(int(m.group(1)))
            return member
        if rest.isdigit():
            return guild.get_member(int(rest))
        # name / nickname lookup, case-insensitive
        lowered = rest.lstrip("@").lower()
        for member in guild.members:
            if member.name.lower() == lowered or (getattr(member, "display_name", "") or "").lower() == lowered:
                return member
        return None
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None: return
        parsed = parse_rep_command(message.content or "")
        if parsed[0] is None: return
        delta, rest = parsed
        guild = message.guild
        target = await self._resolve_target(guild, rest or "")
        if target is None:
            await message.channel.send(view=(make_embed("Who?", "Say `+rep @user` or `-rep @user`.", color=DANGER)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if target.id == message.author.id:
            await message.channel.send(view=(make_embed("Nice try", "You can't rep yourself.", color=DANGER)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if target.bot:
            await message.channel.send(view=(make_embed("Bots", "Bots don't need rep.", color=DANGER)).to_layout(), allowed_mentions=NO_MENTIONS); return
        ok, remaining, daily = await self.apply_vote(guild.id, message.author.id, target.id, delta)
        if daily:
            await message.channel.send(view=(make_embed("Out of reps", f"You've used all **{DAILY_LIMIT}** reps for today. Come back tomorrow.", color=WARNING)).to_layout(), allowed_mentions=NO_MENTIONS); return
        if not ok:
            mins = int(remaining // 60); secs = int(remaining % 60)
            await message.channel.send(view=(make_embed("Slow down", f"You already gave rep to {target.mention} recently. Try again in **{mins}m {secs}s**.", color=WARNING)).to_layout(), allowed_mentions=NO_MENTIONS); return
        # The "reps left" line speaks to the TARGET (how many more they can give today).
        left = await self.reps_left(guild.id, target.id)
        avatar_url = getattr(getattr(target, "display_avatar", None), "url", None)
        card = build_rep_card(message.author.mention, avatar_url, delta, left)
        view = build_rep_view(self, guild.id, message.author.id, target.id, card)
        # NO content= here: Discord rejects `content` on IS_COMPONENTS_V2
        # messages (400). The ping is the TextDisplay inside `view`.
        await message.channel.send(view=view, allowed_mentions=SAFE_MENTIONS)
    @commands.hybrid_group(name="rep", description="Rep scores: +rep / -rep, top and bottom.", invoke_without_command=True)
    @commands.guild_only()
    @app_commands.describe(member="Whose score to see (defaults to you).")
    async def rep(self, ctx, member: discord.Member | None = None):
        assert ctx.guild
        target = member or ctx.author
        score = await self.get_score(ctx.guild.id, target.id)
        await ctx.send(view=(make_embed("Rep", f"{target.mention} has **{format_score(score['score'])}** rep.\nGiven: **{score['given']}** · Received: **{score['received']}**\n\nGive rep with `+rep @user` or `-rep @user`.", color=COLOR)).to_layout(), allowed_mentions=NO_MENTIONS)
    @rep.command(name="top", description="Most repped members.")
    @commands.guild_only()
    @app_commands.describe(page="Page number.")
    async def rep_top(self, ctx, page: int = 1):
        assert ctx.guild
        await self._board(ctx, "top", page)
    @rep.command(name="bottom", description="Least repped members.")
    @commands.guild_only()
    @app_commands.describe(page="Page number.")
    async def rep_bottom(self, ctx, page: int = 1):
        assert ctx.guild
        await self._board(ctx, "bottom", page)
    @rep.command(name="leaderboard", description="Most repped members (same as top).")
    @commands.guild_only()
    @app_commands.describe(page="Page number.")
    async def rep_leaderboard(self, ctx, page: int = 1):
        assert ctx.guild
        await self._board(ctx, "top", page)
    @rep.command(name="disrespected", description="Least repped members (same as bottom).")
    @commands.guild_only()
    @app_commands.describe(page="Page number.")
    async def rep_disrespected(self, ctx, page: int = 1):
        assert ctx.guild
        await self._board(ctx, "bottom", page)
    async def _board(self, ctx, direction, page):
        assert ctx.guild
        rows = await self.top_rows(ctx.guild.id, direction, 1000)
        page_items, total, clamped = paginate(rows, page)
        embed = self.build_board(ctx.guild, direction, page_items, clamped, total)
        view = RepPageView(self, ctx.guild, direction=direction, page=clamped, invoker_id=ctx.author.id) if total > 1 else None
        await ctx.send(view=embed.to_layout(), allowed_mentions=NO_MENTIONS)

# Old class name kept as an alias.
Respect = Rep

async def setup(bot): await bot.add_cog(Rep(bot))
