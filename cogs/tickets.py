"""Premium Tickets: categorised support tickets with unique IDs, routing, and saved transcripts.

Each server gets its own ticket categories (Report, Premium Help, General Help by
default). A ticket gets a unique per-server code such as ``MEOW-0007`` and a
private channel (inside a Discord category) or a private thread (inside a text
channel), depending on where its category routes. Staff can claim and close
tickets; on close the whole conversation is saved so the website can show it
under Moderation & Safety → Tickets.

This lives alongside the existing ``.report`` system (cogs/reports.py) and does
not change it: ``.report`` is still the quick way to flag one message or member.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import time
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, embed as make_embed, text_layout
from cogs.components_v2 import action_row, modal_value

if TYPE_CHECKING:
    from main import SocializeBot

log = logging.getLogger("socialize")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket_settings (
    guild_id INTEGER PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    prefix TEXT NOT NULL DEFAULT 'MEOW',
    log_channel_id INTEGER,
    staff_role_id INTEGER,
    panel_channel_id INTEGER,
    panel_message_id INTEGER,
    panel_title TEXT,
    panel_text TEXT,
    max_open INTEGER NOT NULL DEFAULT 3
);
CREATE TABLE IF NOT EXISTS ticket_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    emoji TEXT,
    description TEXT,
    parent_id INTEGER,
    staff_role_id INTEGER,
    required_role_id INTEGER,
    premium_only INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticket_categories_guild ON ticket_categories(guild_id, sort_order);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    number INTEGER NOT NULL,
    code TEXT NOT NULL,
    category_id INTEGER,
    category_name TEXT,
    opener_id INTEGER NOT NULL,
    opener_name TEXT,
    subject TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    channel_id INTEGER,
    is_thread INTEGER NOT NULL DEFAULT 0,
    control_message_id INTEGER,
    claimed_by INTEGER,
    claimed_by_name TEXT,
    claimed_at REAL,
    closed_by INTEGER,
    closed_by_name TEXT,
    close_reason TEXT,
    created_at REAL NOT NULL,
    closed_at REAL,
    UNIQUE (guild_id, number)
);
CREATE INDEX IF NOT EXISTS idx_tickets_guild ON tickets(guild_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_channel ON tickets(channel_id);
CREATE TABLE IF NOT EXISTS ticket_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    message_id INTEGER,
    author_id INTEGER,
    author_name TEXT,
    author_avatar TEXT,
    is_bot INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'message',
    content TEXT,
    attachments TEXT,
    created_at REAL NOT NULL,
    UNIQUE (ticket_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_ticket_messages_ticket ON ticket_messages(ticket_id, created_at);
"""

DEFAULT_CATEGORIES: tuple[tuple[str, str, str, int], ...] = (
    ("Report", "🚩", "Report a member or a problem to staff.", 0),
    ("Premium Help", "💎", "Priority help for Premium servers.", 1),
    ("General Help", "💬", "Questions and help with anything else.", 0),
)
OPEN_STATUSES = ("open", "claimed")
MAX_CATEGORIES = 25
MAX_NAME = 40
PREFIX_RE = re.compile(r"^[A-Z0-9]{2,8}$")


class TicketError(Exception):
    """A user-facing reason a ticket action can't happen."""


def ticket_code(prefix: str | None, number: int) -> str:
    return f"{(prefix or 'MEOW').upper()}-{int(number):04d}"


def clean_prefix(raw: str | None) -> str:
    value = re.sub(r"[^A-Za-z0-9]", "", str(raw or "")).upper()
    if not PREFIX_RE.match(value):
        raise TicketError("The ticket prefix must be 2–8 letters or numbers, like MEOW or HELP.")
    return value


def clean_name(raw: str | None) -> str:
    value = " ".join(str(raw or "").split())
    if not value:
        raise TicketError("Give the category a name.")
    if len(value) > MAX_NAME:
        raise TicketError(f"Category names can be up to {MAX_NAME} characters.")
    return value


def slug(text: str, limit: int = 20) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return (out or "user")[:limit]


def format_ts(ts: float | None) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))


def _rget(row: Any, key: str, default: Any = None) -> Any:
    if row is None:
        return default
    try:
        val = row[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if val is None else val


# ---------------------------------------------------------------- storage

class TicketStore:
    """All ticket SQL in one place (works on the bot's shared aiosqlite connection)."""

    def __init__(self, conn) -> None:
        self.conn = conn
        self._lock = asyncio.Lock()

    async def setup(self) -> None:
        await self.conn.executescript(SCHEMA)
        await self._migrate_ticket_messages()
        await self.conn.commit()

    async def _migrate_ticket_messages(self) -> None:
        cur = await self.conn.execute("PRAGMA table_info(ticket_messages)")
        cols = {row[1] for row in await cur.fetchall()}
        if "kind" not in cols:
            await self.conn.execute("ALTER TABLE ticket_messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'message'")
        if "author_avatar" not in cols:
            await self.conn.execute("ALTER TABLE ticket_messages ADD COLUMN author_avatar TEXT")

    # settings
    async def get_settings(self, guild_id: int) -> dict:
        cur = await self.conn.execute("SELECT * FROM ticket_settings WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if row is None:
            return {
                "guild_id": guild_id, "enabled": 1, "prefix": "MEOW", "log_channel_id": None, "staff_role_id": None,
                "panel_channel_id": None, "panel_message_id": None, "panel_title": None, "panel_text": None, "max_open": 3,
            }
        return dict(row)

    async def set_settings(self, guild_id: int, **fields: Any) -> dict:
        allowed = {"enabled", "prefix", "log_channel_id", "staff_role_id", "panel_channel_id", "panel_message_id", "panel_title", "panel_text", "max_open"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        await self.conn.execute("INSERT OR IGNORE INTO ticket_settings (guild_id) VALUES (?)", (guild_id,))
        if fields:
            cols = ", ".join(f"{k} = ?" for k in fields)
            await self.conn.execute(f"UPDATE ticket_settings SET {cols} WHERE guild_id = ?", (*fields.values(), guild_id))
        await self.conn.commit()
        return await self.get_settings(guild_id)

    # categories
    async def ensure_defaults(self, guild_id: int) -> None:
        cur = await self.conn.execute("SELECT COUNT(*) AS n FROM ticket_categories WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if row and int(row["n"]) > 0:
            return
        cur = await self.conn.execute("SELECT 1 FROM ticket_settings WHERE guild_id = ?", (guild_id,))
        seeded = await cur.fetchone()
        if seeded is not None:
            return  # an admin removed every category on purpose
        now = time.time()
        for i, (name, emoji, desc, premium) in enumerate(DEFAULT_CATEGORIES):
            await self.conn.execute(
                "INSERT INTO ticket_categories (guild_id, name, emoji, description, premium_only, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (guild_id, name, emoji, desc, premium, i, now),
            )
        await self.conn.execute("INSERT OR IGNORE INTO ticket_settings (guild_id) VALUES (?)", (guild_id,))
        await self.conn.commit()

    async def list_categories(self, guild_id: int, *, enabled_only: bool = False) -> list[dict]:
        await self.ensure_defaults(guild_id)
        sql = "SELECT * FROM ticket_categories WHERE guild_id = ?"
        if enabled_only:
            sql += " AND enabled = 1"
        cur = await self.conn.execute(sql + " ORDER BY sort_order, id", (guild_id,))
        return [dict(r) for r in await cur.fetchall()]

    async def get_category(self, guild_id: int, category_id: int) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM ticket_categories WHERE guild_id = ? AND id = ?", (guild_id, category_id))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def find_category(self, guild_id: int, name: str) -> dict | None:
        wanted = " ".join(str(name or "").split()).lower()
        for cat in await self.list_categories(guild_id):
            if cat["name"].lower() == wanted or str(cat["id"]) == wanted:
                return cat
        for cat in await self.list_categories(guild_id):
            if cat["name"].lower().startswith(wanted) and wanted:
                return cat
        return None

    async def add_category(self, guild_id: int, name: str, **fields: Any) -> dict:
        name = clean_name(name)
        cats = await self.list_categories(guild_id)
        if len(cats) >= MAX_CATEGORIES:
            raise TicketError(f"A server can have up to {MAX_CATEGORIES} ticket categories.")
        if any(c["name"].lower() == name.lower() for c in cats):
            raise TicketError(f"There's already a category called {name}.")
        order = max((int(c["sort_order"]) for c in cats), default=-1) + 1
        cur = await self.conn.execute(
            "INSERT INTO ticket_categories (guild_id, name, emoji, description, parent_id, staff_role_id, required_role_id, premium_only, enabled, sort_order, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (
                guild_id, name, fields.get("emoji") or None, fields.get("description") or None, fields.get("parent_id"),
                fields.get("staff_role_id"), fields.get("required_role_id"), 1 if fields.get("premium_only") else 0, order, time.time(),
            ),
        )
        await self.conn.commit()
        return await self.get_category(guild_id, int(cur.lastrowid))  # type: ignore[return-value]

    async def update_category(self, guild_id: int, category_id: int, **fields: Any) -> dict:
        cat = await self.get_category(guild_id, category_id)
        if cat is None:
            raise TicketError("That category no longer exists.")
        allowed = {"name", "emoji", "description", "parent_id", "staff_role_id", "required_role_id", "premium_only", "enabled", "sort_order"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if "name" in fields:
            fields["name"] = clean_name(fields["name"])
            for other in await self.list_categories(guild_id):
                if other["id"] != category_id and other["name"].lower() == fields["name"].lower():
                    raise TicketError(f"There's already a category called {fields['name']}.")
        if fields:
            cols = ", ".join(f"{k} = ?" for k in fields)
            await self.conn.execute(f"UPDATE ticket_categories SET {cols} WHERE guild_id = ? AND id = ?", (*fields.values(), guild_id, category_id))
            await self.conn.commit()
        return await self.get_category(guild_id, category_id)  # type: ignore[return-value]

    async def delete_category(self, guild_id: int, category_id: int) -> bool:
        await self.conn.execute("INSERT OR IGNORE INTO ticket_settings (guild_id) VALUES (?)", (guild_id,))
        cur = await self.conn.execute("DELETE FROM ticket_categories WHERE guild_id = ? AND id = ?", (guild_id, category_id))
        await self.conn.commit()
        return cur.rowcount > 0

    # tickets
    async def create_ticket(self, guild_id: int, *, category: dict | None, opener_id: int, opener_name: str | None, subject: str | None) -> dict:
        async with self._lock:
            settings = await self.get_settings(guild_id)
            cur = await self.conn.execute("SELECT COALESCE(MAX(number), 0) AS n FROM tickets WHERE guild_id = ?", (guild_id,))
            row = await cur.fetchone()
            number = int(row["n"]) + 1
            code = ticket_code(settings["prefix"], number)
            cur = await self.conn.execute(
                "INSERT INTO tickets (guild_id, number, code, category_id, category_name, opener_id, opener_name, subject, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)",
                (guild_id, number, code, category["id"] if category else None, category["name"] if category else None,
                 opener_id, opener_name, subject, time.time()),
            )
            await self.conn.commit()
            return await self.get_ticket(guild_id, int(cur.lastrowid))  # type: ignore[return-value]

    async def get_ticket(self, guild_id: int, ticket_id: int) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM tickets WHERE guild_id = ? AND id = ?", (guild_id, ticket_id))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def get_ticket_by_code(self, guild_id: int, code: str) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM tickets WHERE guild_id = ? AND UPPER(code) = ?", (guild_id, str(code or "").strip().upper()))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def ticket_for_channel(self, channel_id: int) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM tickets WHERE channel_id = ? ORDER BY id DESC LIMIT 1", (channel_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def open_ticket_channels(self) -> set[int]:
        cur = await self.conn.execute("SELECT channel_id FROM tickets WHERE status IN ('open','claimed') AND channel_id IS NOT NULL")
        return {int(r["channel_id"]) for r in await cur.fetchall()}

    async def update_ticket(self, ticket_id: int, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.conn.execute(f"UPDATE tickets SET {cols} WHERE id = ?", (*fields.values(), ticket_id))
        await self.conn.commit()

    async def count_open_for(self, guild_id: int, opener_id: int) -> int:
        cur = await self.conn.execute(
            "SELECT COUNT(*) AS n FROM tickets WHERE guild_id = ? AND opener_id = ? AND status IN ('open','claimed')", (guild_id, opener_id)
        )
        row = await cur.fetchone()
        return int(row["n"]) if row else 0

    async def list_tickets(
        self, guild_id: int, *, state: str = "open", category_id: int | None = None, query: str = "", limit: int = 100
    ) -> list[dict]:
        sql = "SELECT * FROM tickets WHERE guild_id = ?"
        args: list[Any] = [guild_id]
        if state == "open":
            sql += " AND status IN ('open','claimed')"
        elif state == "closed":
            sql += " AND status = 'closed'"
        if category_id:
            sql += " AND category_id = ?"
            args.append(int(category_id))
        q = str(query or "").strip()
        if q:
            sql += " AND (UPPER(code) LIKE ? OR LOWER(COALESCE(subject,'')) LIKE ? OR LOWER(COALESCE(opener_name,'')) LIKE ? OR CAST(opener_id AS TEXT) = ?)"
            like = f"%{q.lower()}%"
            args += [f"%{q.upper()}%", like, like, q]
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(int(limit))
        cur = await self.conn.execute(sql, args)
        return [dict(r) for r in await cur.fetchall()]

    async def counts(self, guild_id: int) -> dict[str, int]:
        cur = await self.conn.execute(
            "SELECT SUM(CASE WHEN status IN ('open','claimed') THEN 1 ELSE 0 END) AS open_n, "
            "SUM(CASE WHEN status = 'closed' THEN 1 ELSE 0 END) AS closed_n FROM tickets WHERE guild_id = ?",
            (guild_id,),
        )
        row = await cur.fetchone()
        return {"open": int(row["open_n"] or 0) if row else 0, "closed": int(row["closed_n"] or 0) if row else 0}

    async def add_message(
        self, ticket_id: int, *, message_id: int | None, author_id: int | None, author_name: str | None,
        is_bot: bool, content: str | None, attachments: str | None, created_at: float,
        kind: str = "message", author_avatar: str | None = None,
    ) -> None:
        await self.conn.execute(
            "INSERT OR IGNORE INTO ticket_messages (ticket_id, message_id, author_id, author_name, author_avatar, is_bot, kind, content, attachments, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ticket_id, message_id, author_id, author_name, author_avatar, 1 if is_bot else 0, kind or "message", content, attachments, created_at),
        )
        await self.conn.commit()

    async def messages(self, ticket_id: int, limit: int = 2000) -> list[dict]:
        cur = await self.conn.execute("SELECT * FROM ticket_messages WHERE ticket_id = ? ORDER BY created_at, id LIMIT ?", (ticket_id, limit))
        return [dict(r) for r in await cur.fetchall()]


def transcript_text(ticket: dict, messages: list[dict]) -> str:
    lines = [
        f"Ticket {ticket['code']} — {ticket.get('category_name') or 'Ticket'}",
        f"Opened by: {ticket.get('opener_name') or ticket['opener_id']} ({ticket['opener_id']}) at {format_ts(ticket.get('created_at'))}",
        f"Subject: {ticket.get('subject') or '—'}",
    ]
    if ticket.get("claimed_by"):
        lines.append(f"Claimed by: {ticket.get('claimed_by_name') or ticket['claimed_by']}")
    if ticket.get("closed_at"):
        lines.append(f"Closed by: {ticket.get('closed_by_name') or ticket.get('closed_by') or '—'} at {format_ts(ticket.get('closed_at'))}")
        if ticket.get("close_reason"):
            lines.append(f"Close reason: {ticket['close_reason']}")
    lines.append("")
    for m in messages:
        text = m.get("content") or ""
        if m.get("attachments"):
            text = f"{text} [attachments: {m['attachments']}]".strip()
        lines.append(f"[{format_ts(m.get('created_at'))}] {transcript_speaker(m)}: {text}")
    return "\n".join(lines)


def transcript_speaker(m: dict) -> str:
    """Label a stored ticket message. Discreet replies keep the staff name for staff-only views."""
    name = m.get("author_name") or (str(m["author_id"]) if m.get("author_id") else "Unknown")
    kind = str(m.get("kind") or "message")
    if kind == "discreet":
        return f"Discreet reply · {name} (staff only)"
    if kind == "staff_reply":
        return f"Staff reply · {name}"
    return name


BANG_RE = re.compile(r"^(r|h|claim|close)(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)


def parse_bang(content: str | None) -> tuple[str, str] | None:
    """Parse !r / !h / !claim / !close. The bot prefix is '.', so these are not commands."""
    text = str(content or "").strip()
    if not text.startswith("!"):
        return None
    match = BANG_RE.match(text[1:])
    if match is None:
        return None
    return match.group(1).lower(), (match.group(2) or "").strip()


def is_ticket_staff(member: discord.Member, settings: dict, category: dict | None = None, owner_ids: set[int] | None = None) -> bool:
    if owner_ids and int(member.id) in owner_ids:
        return True
    perms = member.guild_permissions
    if perms.administrator or perms.manage_guild:
        return True
    role_ids = {int(x) for x in (_rget(category, "staff_role_id"), settings.get("staff_role_id")) if x}
    if role_ids and any(r.id in role_ids for r in getattr(member, "roles", [])):
        return True
    return bool(perms.manage_messages or perms.kick_members or perms.moderate_members)


def is_response_staff(member: discord.Member, settings: dict, category: dict | None = None, owner_ids: set[int] | None = None) -> bool:
    """Staff who may use !r / !h / !claim / !close: category or default staff role, Manage Server, admins, bot owner."""
    if owner_ids and int(member.id) in owner_ids:
        return True
    perms = member.guild_permissions
    if perms.administrator or perms.manage_guild:
        return True
    role_ids = {int(x) for x in (_rget(category, "staff_role_id"), settings.get("staff_role_id")) if x}
    return bool(role_ids and any(r.id in role_ids for r in getattr(member, "roles", [])))


# ---------------------------------------------------------------- components

def _layout(card, *rows) -> Any:
    view = card.to_layout()
    for row in rows:
        try:
            view.add_item(row)
        except Exception:
            pass
    return view


def panel_select(guild_id: int, categories: list[dict]) -> Any:
    options = []
    for cat in categories[:25]:
        label = cat["name"][:100]
        desc = (cat.get("description") or ("Premium servers only" if cat.get("premium_only") else ""))[:100] or None
        emoji = cat.get("emoji") or None
        try:
            options.append(discord.SelectOption(label=label, value=str(cat["id"]), description=desc, emoji=emoji))
        except Exception:
            options.append(discord.SelectOption(label=label, value=str(cat["id"]), description=desc))
    return TicketPanelSelect(guild_id, options)


def build_panel_layout(guild: discord.Guild, settings: dict, categories: list[dict]) -> Any:
    title = settings.get("panel_title") or "Need help? Open a ticket"
    lines = [settings.get("panel_text") or "Pick a category below and a private ticket will open just for you and the staff team."]
    for cat in categories:
        tag = " · Premium" if cat.get("premium_only") else ""
        desc = f" — {cat['description']}" if cat.get("description") else ""
        lines.append(f"{cat.get('emoji') or '•'} **{cat['name']}**{tag}{desc}")
    lines.append("-# To flag one message fast, right-click it → Apps → Report Message, or use .report.")
    card = make_embed(title, "\n".join(lines), color=COLOR)
    if not categories:
        return card.to_layout()
    return _layout(card, action_row(panel_select(guild.id, categories)))


def build_control_layout(ticket: dict, *, opener_mention: str, staff_mention: str | None) -> Any:
    status = ticket.get("status") or "open"
    lines = [
        f"**Category:** {ticket.get('category_name') or 'Ticket'}",
        f"**Opened by:** {opener_mention}",
        f"**Subject:** {ticket.get('subject') or '—'}",
    ]
    if ticket.get("claimed_by"):
        lines.append(f"**Claimed by:** <@{int(ticket['claimed_by'])}>")
    if staff_mention:
        lines.append(f"{staff_mention} a new ticket needs you.")
    lines.append("-# Staff: Claim to take it, Close when it's sorted. A transcript is saved on close.")
    color = SUCCESS if status == "claimed" else (COLOR if status == "closed" else WARNING)
    card = make_embed(f"🎫 {ticket['code']}", "\n".join(lines), color=color)
    if status == "closed":
        return card.to_layout()
    tid = int(ticket["id"])
    return _layout(
        card,
        action_row(
            TicketButton("claim", tid, disabled=status == "claimed"),
            TicketButton("close", tid),
        ),
    )


class TicketPanelSelect(discord.ui.DynamicItem[discord.ui.Select], template=r"ticket:panel:(?P<gid>[0-9]+)"):
    def __init__(self, guild_id: int, options: list | None = None) -> None:
        self.guild_id = guild_id
        super().__init__(
            discord.ui.Select(
                custom_id=f"ticket:panel:{guild_id}",
                placeholder="Choose a ticket type…",
                min_values=1,
                max_values=1,
                options=options or [discord.SelectOption(label="Ticket", value="0")],
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Select, match: Any) -> "TicketPanelSelect":
        return cls(int(match["gid"]), list(getattr(item, "options", []) or []) or None)

    async def callback(self, interaction: discord.Interaction) -> None:
        cog: Tickets | None = interaction.client.get_cog("Tickets")  # type: ignore[assignment]
        values = (interaction.data or {}).get("values") or []  # type: ignore[union-attr]
        if cog is None or interaction.guild is None or not values:
            await interaction.response.send_message(view=text_layout("Tickets are unavailable right now."), ephemeral=True)
            return
        await cog.start_from_panel(interaction, int(values[0]) if str(values[0]).isdigit() else 0)


class TicketButton(discord.ui.DynamicItem[discord.ui.Button], template=r"ticket:(?P<action>claim|close):(?P<tid>[0-9]+)"):
    def __init__(self, action: str, ticket_id: int, *, disabled: bool = False) -> None:
        self.action = action
        self.ticket_id = ticket_id
        label = {"claim": "Claim", "close": "Close ticket"}[action]
        style = discord.ButtonStyle.success if action == "claim" else discord.ButtonStyle.danger
        super().__init__(discord.ui.Button(label=label, style=style, custom_id=f"ticket:{action}:{ticket_id}", disabled=disabled))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: Any) -> "TicketButton":
        return cls(str(match["action"]), int(match["tid"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog: Tickets | None = interaction.client.get_cog("Tickets")  # type: ignore[assignment]
        if cog is None or interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(view=text_layout("Tickets are unavailable right now."), ephemeral=True)
            return
        await cog.handle_button(interaction, self.action, self.ticket_id)


class SubjectModal(discord.ui.Modal):
    def __init__(self, cog: "Tickets", category: dict) -> None:
        super().__init__(title=f"Open a ticket · {category['name']}"[:45])
        self.cog = cog
        self.category = category
        self.subject = discord.ui.Label(
            text="What do you need help with?",
            component=discord.ui.TextInput(style=discord.TextStyle.paragraph, required=False, max_length=400, placeholder="A short description helps staff answer faster."),
        )
        self.add_item(self.subject)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        subject = modal_value(self.subject).strip() or None
        await self.cog.open_from_interaction(interaction, self.category, subject)


class CloseModal(discord.ui.Modal):
    def __init__(self, cog: "Tickets", ticket_id: int) -> None:
        super().__init__(title="Close ticket")
        self.cog = cog
        self.ticket_id = ticket_id
        self.reason = discord.ui.Label(
            text="Reason (optional)",
            component=discord.ui.TextInput(style=discord.TextStyle.short, required=False, max_length=300, placeholder="Resolved"),
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        assert interaction.guild
        reason = modal_value(self.reason).strip() or None
        await interaction.response.send_message(view=text_layout("Closing this ticket and saving the transcript…"), ephemeral=True)
        err = await self.cog.close_ticket(interaction.guild, self.ticket_id, interaction.user, reason=reason)
        if err:
            await interaction.followup.send(view=text_layout(err), ephemeral=True)


# ---------------------------------------------------------------- cog

class Tickets(commands.Cog):
    """Premium Tickets with categories, routing, unique IDs and saved transcripts."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot
        self.store = TicketStore(bot.db.db)
        self._open_channels: set[int] = set()
        bot.add_dynamic_items(TicketPanelSelect, TicketButton)

    async def cog_load(self) -> None:
        await self.store.setup()
        self._open_channels = await self.store.open_ticket_channels()

    # -- helpers
    def _owner_ids(self) -> set[int]:
        from premium import owner_ids_from_env

        ids = set(getattr(self.bot, "app_owner_ids", None) or set()) | owner_ids_from_env()
        return ids

    async def guild_is_premium(self, guild: discord.Guild) -> bool:
        from premium import guild_access

        try:
            access = await guild_access(self.bot.db, guild.id, guild_owner_id=guild.owner_id, owner_ids=self._owner_ids())
            return bool(access.allowed)
        except Exception:
            log.exception("Ticket premium check failed for guild %s", guild.id)
            return False

    async def member_is_premium(self, guild: discord.Guild, member: discord.Member) -> bool:
        """Premium Help gate, matching premium.guild_access.

        Passes for: server admins; members with an active user grant; members who pay for an
        active subscription; owners of any Premium server the bot is in; and everyone in a
        Premium server that isn't the bot owner's own server (there, buyers are checked instead).
        """
        from premium import guild_access, subscription_is_effective

        if member.guild_permissions.administrator or member.id in self._owner_ids():
            return True
        now = time.time()
        try:
            if await self.bot.db.list_active_user_grants(member.id, now=now):
                return True
            cur = await self.bot.db.db.execute(
                "SELECT status, current_period_end FROM subscriptions WHERE payer_user_id = ?", (member.id,)
            )
            for row in await cur.fetchall():
                if subscription_is_effective(row["status"], row["current_period_end"], now=now):
                    return True
            owners = self._owner_ids()
            access = await guild_access(self.bot.db, guild.id, guild_owner_id=guild.owner_id, owner_ids=owners)
            if access.allowed and access.reason != "owner_server":
                return True
            for g in getattr(self.bot, "guilds", []) or []:
                if g.owner_id == member.id and g.id != guild.id:
                    if (await guild_access(self.bot.db, g.id, guild_owner_id=g.owner_id, owner_ids=owners)).allowed:
                        return True
        except Exception:
            log.exception("Ticket premium check failed for %s in guild %s", member.id, guild.id)
        return False

    async def can_open(self, guild: discord.Guild, member: discord.Member, category: dict) -> str | None:
        settings = await self.store.get_settings(guild.id)
        if not int(settings.get("enabled") or 0):
            return "Tickets are turned off in this server."
        if not int(category.get("enabled") or 0):
            return f"{category['name']} tickets are closed right now."
        if category.get("premium_only") and not await self.member_is_premium(guild, member):
            from premium import pricing_url

            return f"{category['name']} is for Meowchi Premium members. Get Premium at {pricing_url()} — or open a General Help ticket."
        req = category.get("required_role_id")
        if req and not member.guild_permissions.administrator and not any(r.id == int(req) for r in member.roles):
            role = guild.get_role(int(req))
            return f"You need the {role.name if role else 'required'} role to open a {category['name']} ticket."
        limit = int(settings.get("max_open") or 3)
        if limit > 0 and await self.store.count_open_for(guild.id, member.id) >= limit:
            return f"You already have {limit} open ticket(s). Please wait for staff to close one first."
        return None

    def _staff_role(self, guild: discord.Guild, settings: dict, category: dict | None) -> discord.Role | None:
        for rid in (_rget(category, "staff_role_id"), settings.get("staff_role_id")):
            if rid:
                role = guild.get_role(int(rid))
                if role is not None:
                    return role
        return None

    async def open_ticket(self, guild: discord.Guild, member: discord.Member, category: dict, subject: str | None) -> tuple[dict, Any]:
        reason = await self.can_open(guild, member, category)
        if reason:
            raise TicketError(reason)
        settings = await self.store.get_settings(guild.id)
        staff_role = self._staff_role(guild, settings, category)
        ticket = await self.store.create_ticket(
            guild.id, category=category, opener_id=member.id, opener_name=member.name, subject=subject
        )
        name = f"{ticket['code'].lower()}-{slug(member.name)}"
        parent = guild.get_channel(int(category["parent_id"])) if category.get("parent_id") else None
        channel: Any = None
        is_thread = False
        try:
            if isinstance(parent, discord.TextChannel):
                channel = await parent.create_thread(
                    name=name, type=discord.ChannelType.private_thread, invitable=False,
                    reason=f"Ticket {ticket['code']} by {member.id}",
                )
                is_thread = True
                try:
                    await channel.add_user(member)
                except discord.HTTPException:
                    pass
            else:
                overwrites: dict[Any, discord.PermissionOverwrite] = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
                }
                if guild.me is not None:
                    overwrites[guild.me] = discord.PermissionOverwrite(
                        view_channel=True, send_messages=True, read_message_history=True, manage_channels=True,
                        manage_messages=True, attach_files=True, embed_links=True,
                    )
                if staff_role is not None:
                    overwrites[staff_role] = discord.PermissionOverwrite(
                        view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True, manage_messages=True,
                    )
                channel = await guild.create_text_channel(
                    name, category=parent if isinstance(parent, discord.CategoryChannel) else None,
                    overwrites=overwrites, topic=f"Ticket {ticket['code']} · {category['name']} · opened by {member}",
                    reason=f"Ticket {ticket['code']} by {member.id}",
                )
        except discord.HTTPException as err:
            await self.store.update_ticket(int(ticket["id"]), status="closed", closed_at=time.time(), close_reason="Could not create the ticket channel")
            log.warning("Ticket channel create failed in guild %s: %s", guild.id, err)
            raise TicketError("I couldn't create the ticket channel. Check that I have Manage Channels (and Create Private Threads for thread routing).") from err
        self._open_channels.add(channel.id)
        await self.store.update_ticket(int(ticket["id"]), channel_id=channel.id, is_thread=1 if is_thread else 0)
        ticket = await self.store.get_ticket(guild.id, int(ticket["id"]))  # type: ignore[assignment]
        mentions = discord.AllowedMentions(everyone=False, users=[member], roles=[staff_role] if staff_role else False, replied_user=False)
        try:
            msg = await channel.send(
                view=build_control_layout(ticket, opener_mention=member.mention, staff_mention=staff_role.mention if staff_role else None),
                allowed_mentions=mentions,
            )
            await self.store.update_ticket(int(ticket["id"]), control_message_id=msg.id)
        except discord.HTTPException:
            log.warning("Could not post ticket control message for %s", ticket["code"])
        if subject:
            await self.store.add_message(
                int(ticket["id"]), message_id=None, author_id=member.id, author_name=member.name, is_bot=False,
                content=f"(subject) {subject}", attachments=None, created_at=time.time(),
            )
        await self._log(guild, settings, make_embed(
            f"Ticket opened · {ticket['code']}",
            f"**Category:** {category['name']}\n**Opened by:** {member.mention} ({member.id})\n**Channel:** {channel.mention}\n**Subject:** {subject or '—'}",
            color=WARNING,
        ))
        return ticket, channel

    async def _log(self, guild: discord.Guild, settings: dict, card, file: discord.File | None = None) -> None:
        cid = settings.get("log_channel_id")
        dest = guild.get_channel(int(cid)) if cid else None
        if not isinstance(dest, discord.TextChannel):
            return
        kwargs: dict[str, Any] = {"view": card.to_layout(), "allowed_mentions": NO_MENTIONS}
        if file is not None:
            kwargs["file"] = file
        try:
            await dest.send(**kwargs)
        except discord.HTTPException:
            log.warning("Could not post ticket log in guild %s", guild.id)

    async def _record(self, ticket_id: int, message: discord.Message) -> None:
        attachments = ", ".join(a.filename for a in message.attachments[:6]) or None
        content = message.clean_content or ""
        if not content and message.components:
            content = "(bot panel)"
        await self.store.add_message(
            ticket_id, message_id=message.id, author_id=message.author.id, author_name=str(message.author),
            is_bot=bool(message.author.bot), content=content[:4000], attachments=attachments, created_at=message.created_at.timestamp(),
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.channel.id not in self._open_channels:
            return
        ticket = await self.store.ticket_for_channel(message.channel.id)
        if ticket is None or ticket["status"] not in OPEN_STATUSES:
            return
        parsed = parse_bang(message.content)
        if parsed is not None:
            try:
                await self.handle_bang(message, ticket, parsed[0], parsed[1])
            except Exception:
                log.exception("Could not handle ticket staff command")
            return
        try:
            await self._record(int(ticket["id"]), message)
        except Exception:
            log.exception("Could not record ticket message")

    async def handle_bang(self, message: discord.Message, ticket: dict, action: str, body: str) -> None:
        guild = message.guild
        assert guild
        member = message.author if isinstance(message.author, discord.Member) else guild.get_member(message.author.id)
        if member is None:
            return
        settings = await self.store.get_settings(guild.id)
        category = await self.store.get_category(guild.id, int(ticket["category_id"])) if ticket.get("category_id") else None
        if not is_response_staff(member, settings, category, self._owner_ids()):
            await self._try_delete(message)
            await self._brief(message.channel, "Only staff can use `!r`, `!h`, `!claim` and `!close` in a ticket.")
            return
        if action in {"r", "h"}:
            await self.post_staff_reply(message, ticket, body, discreet=(action == "h"))
            return
        await self._try_delete(message)
        if action == "claim":
            err = await self.claim_ticket(guild, int(ticket["id"]), member)
            if err:
                await self._brief(message.channel, err)
            return
        if action == "close":
            err = await self.close_ticket(guild, int(ticket["id"]), member, reason=body or None)
            if err:
                await self._brief(message.channel, err)

    async def post_staff_reply(self, message: discord.Message, ticket: dict, body: str, *, discreet: bool) -> None:
        guild = message.guild
        assert guild
        files: list[discord.File] = []
        names: list[str] = []
        for att in message.attachments[:10]:
            names.append(att.filename)
            try:
                files.append(await att.to_file())
            except (discord.HTTPException, OSError):
                pass
        if not body and not files:
            await self._brief(message.channel, "Use `!r <message>` to reply, or `!h <message>` for a discreet reply. You can also attach files.")
            return
        member = message.author
        staff_name = getattr(member, "display_name", None) or getattr(member, "name", None) or str(member)
        if discreet:
            icon = str(guild.icon.url) if getattr(guild, "icon", None) else None
            card = make_embed("Staff reply", body or None, color=COLOR)
            card.set_author(name="Staff", icon_url=icon)
            card.set_footer(text=guild.name)
        else:
            avatar = str(getattr(getattr(member, "display_avatar", None), "url", None) or "") or None
            card = make_embed("Staff reply", body or None, color=COLOR)
            card.set_author(name=staff_name, icon_url=avatar)
        kwargs: dict[str, Any] = {"view": card.to_layout(), "allowed_mentions": NO_MENTIONS}
        if files:
            kwargs["files"] = files
        try:
            posted = await message.channel.send(**kwargs)
        except discord.HTTPException:
            await self._brief(message.channel, "I couldn't post that reply. Check that I can send messages and attach files here.")
            return
        await self._try_delete(message)
        kind = "discreet" if discreet else "staff_reply"
        await self.store.add_message(
            int(ticket["id"]), message_id=getattr(posted, "id", None), author_id=member.id,
            author_name=staff_name, is_bot=False, content=body or None,
            attachments=", ".join(names) or None, created_at=time.time(), kind=kind,
            author_avatar=str(getattr(getattr(member, "display_avatar", None), "url", None) or "") or None,
        )

    async def _try_delete(self, message: discord.Message) -> None:
        try:
            await message.delete()
        except discord.HTTPException:
            pass

    async def _brief(self, channel: Any, text: str, seconds: float = 6) -> None:
        try:
            notice = await channel.send(view=text_layout(text), allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            return
        self.bot.loop.create_task(self._delete_later(notice, seconds))

    async def _delete_later(self, message: discord.Message, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self._try_delete(message)

    async def claim_ticket(self, guild: discord.Guild, ticket_id: int, actor: discord.abc.User) -> str | None:
        ticket = await self.store.get_ticket(guild.id, ticket_id)
        if ticket is None:
            return "That ticket no longer exists."
        if ticket["status"] == "closed":
            return "That ticket is already closed."
        if ticket["status"] == "claimed" and ticket.get("claimed_by"):
            if int(ticket["claimed_by"]) == int(actor.id):
                return "You already claimed this ticket."
            return f"This ticket is already claimed by <@{int(ticket['claimed_by'])}>"
        await self.store.update_ticket(ticket_id, status="claimed", claimed_by=actor.id, claimed_by_name=str(actor), claimed_at=time.time())
        await self.refresh_control(guild, ticket_id)
        ch = guild.get_channel_or_thread(int(ticket["channel_id"])) if ticket.get("channel_id") else None
        if ch is not None:
            try:
                await ch.send(view=text_layout(f"<@{actor.id}> claimed this ticket and will help you here."), allowed_mentions=NO_MENTIONS)
            except discord.HTTPException:
                pass
        return None

    async def refresh_control(self, guild: discord.Guild, ticket_id: int) -> None:
        ticket = await self.store.get_ticket(guild.id, ticket_id)
        if ticket is None or not ticket.get("channel_id") or not ticket.get("control_message_id"):
            return
        ch = guild.get_channel_or_thread(int(ticket["channel_id"]))
        if ch is None:
            return
        try:
            msg = await ch.fetch_message(int(ticket["control_message_id"]))
            await msg.edit(view=build_control_layout(ticket, opener_mention=f"<@{int(ticket['opener_id'])}>", staff_mention=None), allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            pass

    async def close_ticket(self, guild: discord.Guild, ticket_id: int, actor: Any, *, reason: str | None = None, actor_name: str | None = None) -> str | None:
        ticket = await self.store.get_ticket(guild.id, ticket_id)
        if ticket is None:
            return "That ticket no longer exists."
        if ticket["status"] == "closed":
            return "That ticket is already closed."
        ch = guild.get_channel_or_thread(int(ticket["channel_id"])) if ticket.get("channel_id") else None
        # Back-fill anything the live listener missed (e.g. while the bot restarted).
        if ch is not None:
            try:
                async for msg in ch.history(limit=1000, oldest_first=True):
                    await self._record(ticket_id, msg)
            except (discord.HTTPException, AttributeError):
                pass
        actor_id = getattr(actor, "id", None)
        name = actor_name or (str(actor) if actor is not None else None)
        await self.store.update_ticket(
            ticket_id, status="closed", closed_by=actor_id, closed_by_name=name, close_reason=reason, closed_at=time.time()
        )
        if ticket.get("channel_id"):
            self._open_channels.discard(int(ticket["channel_id"]))
        ticket = await self.store.get_ticket(guild.id, ticket_id)  # type: ignore[assignment]
        text = transcript_text(ticket, await self.store.messages(ticket_id))
        settings = await self.store.get_settings(guild.id)
        await self._log(
            guild, settings,
            make_embed(
                f"Ticket closed · {ticket['code']}",
                f"**Category:** {ticket.get('category_name') or '—'}\n**Opened by:** <@{int(ticket['opener_id'])}>\n"
                f"**Closed by:** {name or '—'}\n**Reason:** {reason or '—'}\n-# Full transcript is on the website under Moderation → Tickets.",
                color=COLOR,
            ),
            file=discord.File(io.BytesIO(text.encode("utf-8")), filename=f"{ticket['code']}.txt"),
        )
        opener = guild.get_member(int(ticket["opener_id"]))
        if opener is not None:
            try:
                await opener.send(view=make_embed(
                    f"Your ticket {ticket['code']} was closed",
                    f"**Server:** {guild.name}\n**Reason:** {reason or '—'}",
                    color=COLOR,
                ).to_layout())
            except discord.HTTPException:
                pass
        if ch is not None:
            try:
                await ch.send(view=text_layout(f"Ticket {ticket['code']} closed by {name or 'staff'}. The transcript has been saved."), allowed_mentions=NO_MENTIONS)
            except discord.HTTPException:
                pass
            await self.refresh_control(guild, ticket_id)
            self.bot.loop.create_task(self._retire_channel(ch, bool(ticket.get("is_thread")), ticket["code"]))
        return None

    async def _retire_channel(self, ch: Any, is_thread: bool, code: str) -> None:
        await asyncio.sleep(5)
        try:
            if is_thread:
                await ch.edit(archived=True, locked=True, reason=f"Ticket {code} closed")
            else:
                await ch.delete(reason=f"Ticket {code} closed")
        except discord.HTTPException:
            log.warning("Could not retire channel for ticket %s", code)

    async def post_panel(self, guild: discord.Guild, channel: discord.TextChannel) -> discord.Message:
        settings = await self.store.get_settings(guild.id)
        cats = await self.store.list_categories(guild.id, enabled_only=True)
        old_ch = guild.get_channel(int(settings["panel_channel_id"])) if settings.get("panel_channel_id") else None
        if isinstance(old_ch, discord.TextChannel) and settings.get("panel_message_id"):
            try:
                old = await old_ch.fetch_message(int(settings["panel_message_id"]))
                await old.delete()
            except discord.HTTPException:
                pass
        msg = await channel.send(view=build_panel_layout(guild, settings, cats), allowed_mentions=NO_MENTIONS)
        await self.store.set_settings(guild.id, panel_channel_id=channel.id, panel_message_id=msg.id)
        return msg

    async def refresh_panel(self, guild: discord.Guild) -> bool:
        settings = await self.store.get_settings(guild.id)
        ch = guild.get_channel(int(settings["panel_channel_id"])) if settings.get("panel_channel_id") else None
        if not isinstance(ch, discord.TextChannel) or not settings.get("panel_message_id"):
            return False
        cats = await self.store.list_categories(guild.id, enabled_only=True)
        try:
            msg = await ch.fetch_message(int(settings["panel_message_id"]))
            await msg.edit(view=build_panel_layout(guild, settings, cats), allowed_mentions=NO_MENTIONS)
            return True
        except discord.HTTPException:
            return False

    # -- interactions
    async def start_from_panel(self, interaction: discord.Interaction, category_id: int) -> None:
        assert interaction.guild
        category = await self.store.get_category(interaction.guild.id, category_id)
        if category is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(view=text_layout("That ticket type no longer exists. Ask staff to repost the panel."), ephemeral=True)
            return
        reason = await self.can_open(interaction.guild, interaction.user, category)
        if reason:
            await interaction.response.send_message(view=text_layout(reason), ephemeral=True)
            return
        await interaction.response.send_modal(SubjectModal(self, category))

    async def open_from_interaction(self, interaction: discord.Interaction, category: dict, subject: str | None) -> None:
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            ticket, channel = await self.open_ticket(interaction.guild, interaction.user, category, subject)
        except TicketError as err:
            await interaction.followup.send(view=text_layout(str(err)), ephemeral=True)
            return
        await interaction.followup.send(view=make_embed("Ticket opened", f"Your ticket **{ticket['code']}** is ready: {channel.mention}", color=SUCCESS).to_layout(), ephemeral=True)

    async def handle_button(self, interaction: discord.Interaction, action: str, ticket_id: int) -> None:
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ticket = await self.store.get_ticket(interaction.guild.id, ticket_id)
        if ticket is None:
            await interaction.response.send_message(view=text_layout("That ticket no longer exists."), ephemeral=True)
            return
        settings = await self.store.get_settings(interaction.guild.id)
        category = await self.store.get_category(interaction.guild.id, int(ticket["category_id"])) if ticket.get("category_id") else None
        staff = is_ticket_staff(interaction.user, settings, category)
        if action == "claim":
            if not staff:
                await interaction.response.send_message(view=text_layout("Only staff can claim tickets."), ephemeral=True)
                return
            err = await self.claim_ticket(interaction.guild, ticket_id, interaction.user)
            await interaction.response.send_message(view=text_layout(err or f"You claimed {ticket['code']}."), ephemeral=True)
            return
        if action == "close":
            if not staff and interaction.user.id != int(ticket["opener_id"]):
                await interaction.response.send_message(view=text_layout("Only staff or the person who opened it can close this ticket."), ephemeral=True)
                return
            await interaction.response.send_modal(CloseModal(self, ticket_id))

    async def _reply(self, ctx: commands.Context, title: str, body: str, *, color: int = COLOR, ephemeral: bool = True) -> None:
        await ctx.send(view=make_embed(title, body, color=color).to_layout(), ephemeral=ephemeral, allowed_mentions=NO_MENTIONS)

    async def _ticket_here(self, ctx: commands.Context) -> dict | None:
        if ctx.channel is None:
            return None
        ticket = await self.store.ticket_for_channel(ctx.channel.id)
        if ticket is None or ticket["guild_id"] != ctx.guild.id:  # type: ignore[union-attr]
            return None
        return ticket

    async def category_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if interaction.guild is None:
            return []
        cats = await self.store.list_categories(interaction.guild.id, enabled_only=True)
        cur = (current or "").lower()
        return [app_commands.Choice(name=c["name"], value=c["name"]) for c in cats if cur in c["name"].lower()][:25]

    # -- commands
    @commands.hybrid_group(name="ticket", description="Open and manage support tickets.", invoke_without_command=True)
    @commands.guild_only()
    async def ticket(self, ctx: commands.Context) -> None:
        if ctx.invoked_subcommand is not None:
            return
        assert ctx.guild
        cats = await self.store.list_categories(ctx.guild.id, enabled_only=True)
        names = ", ".join(f"`{c['name']}`" for c in cats) or "none yet"
        await self._reply(
            ctx, "Tickets",
            f"Open one with `.ticket open <category> [subject]` or `/ticket open`.\n**Categories:** {names}\n"
            "Staff, inside a ticket: `!r <message>` to reply, `!h <message>` for a discreet reply, `!claim`, `!close [reason]`.\n"
            "Staff: `.ticket claim`, `.ticket close [reason]`, `.ticket add @member`, `.ticket remove @member`, `.ticket list`.\n"
            "Admins: `.ticket panel #channel`, `.ticket category add|rename|remove|list`, or the website → Moderation → Tickets.",
        )

    @ticket.command(name="open", description="Open a private ticket with the staff team.")
    @commands.guild_only()
    @app_commands.describe(category="Ticket type, e.g. Report, Premium Help, General Help.", subject="What you need help with.")
    @app_commands.autocomplete(category=category_autocomplete)
    async def ticket_open(self, ctx: commands.Context, category: str | None = None, *, subject: str | None = None) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member)
        cats = await self.store.list_categories(ctx.guild.id, enabled_only=True)
        cat = None
        if category:
            cat = await self.store.find_category(ctx.guild.id, category)
            if cat is None and ctx.interaction is None:
                # `.ticket open my bot is broken` → no matching category; treat it all as the subject.
                subject = f"{category} {subject or ''}".strip()
        if cat is None:
            cat = next((c for c in cats if c["name"].lower() == "general help"), cats[0] if cats else None)
        if cat is None:
            await self._reply(ctx, "No ticket types", "This server has no ticket categories yet. An admin can add them on the website.", color=DANGER)
            return
        if ctx.interaction is not None:
            await ctx.defer(ephemeral=True)
        try:
            ticket, channel = await self.open_ticket(ctx.guild, ctx.author, cat, subject)
        except TicketError as err:
            await self._reply(ctx, "Can't open a ticket", str(err), color=DANGER)
            return
        await self._reply(ctx, "Ticket opened", f"Your ticket **{ticket['code']}** ({cat['name']}) is ready: {channel.mention}", color=SUCCESS)

    @ticket.command(name="claim", description="Claim the ticket in this channel.")
    @commands.guild_only()
    async def ticket_claim(self, ctx: commands.Context) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member)
        ticket = await self._ticket_here(ctx)
        if ticket is None:
            await self._reply(ctx, "Not a ticket", "Use this inside a ticket channel.", color=DANGER)
            return
        settings = await self.store.get_settings(ctx.guild.id)
        cat = await self.store.get_category(ctx.guild.id, int(ticket["category_id"])) if ticket.get("category_id") else None
        if not is_ticket_staff(ctx.author, settings, cat):
            await self._reply(ctx, "Staff only", "Only staff can claim tickets.", color=DANGER)
            return
        err = await self.claim_ticket(ctx.guild, int(ticket["id"]), ctx.author)
        await self._reply(ctx, "Claimed" if not err else "Can't claim", err or f"You claimed {ticket['code']}.", color=SUCCESS if not err else DANGER)

    @ticket.command(name="close", description="Close the ticket in this channel and save the transcript.")
    @commands.guild_only()
    @app_commands.describe(reason="Why it's being closed.")
    async def ticket_close(self, ctx: commands.Context, *, reason: str | None = None) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member)
        ticket = await self._ticket_here(ctx)
        if ticket is None:
            await self._reply(ctx, "Not a ticket", "Use this inside a ticket channel.", color=DANGER)
            return
        settings = await self.store.get_settings(ctx.guild.id)
        cat = await self.store.get_category(ctx.guild.id, int(ticket["category_id"])) if ticket.get("category_id") else None
        if not is_ticket_staff(ctx.author, settings, cat) and ctx.author.id != int(ticket["opener_id"]):
            await self._reply(ctx, "Not allowed", "Only staff or the person who opened it can close this ticket.", color=DANGER)
            return
        if ctx.interaction is not None:
            await ctx.defer(ephemeral=True)
        err = await self.close_ticket(ctx.guild, int(ticket["id"]), ctx.author, reason=reason)
        if err:
            await self._reply(ctx, "Can't close", err, color=DANGER)
        elif ctx.interaction is not None:
            await self._reply(ctx, "Closed", f"{ticket['code']} is closed and the transcript is saved.", color=SUCCESS)

    async def _member_access(self, ctx: commands.Context, member: discord.Member, allow: bool) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member)
        ticket = await self._ticket_here(ctx)
        if ticket is None or ticket["status"] == "closed":
            await self._reply(ctx, "Not a ticket", "Use this inside an open ticket channel.", color=DANGER)
            return
        settings = await self.store.get_settings(ctx.guild.id)
        cat = await self.store.get_category(ctx.guild.id, int(ticket["category_id"])) if ticket.get("category_id") else None
        if not is_ticket_staff(ctx.author, settings, cat):
            await self._reply(ctx, "Staff only", "Only staff can change who's in a ticket.", color=DANGER)
            return
        ch = ctx.channel
        try:
            if isinstance(ch, discord.Thread):
                await (ch.add_user(member) if allow else ch.remove_user(member))
            elif isinstance(ch, discord.TextChannel):
                await ch.set_permissions(member, overwrite=discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True) if allow else None)
        except discord.HTTPException:
            await self._reply(ctx, "Couldn't update", "I don't have permission to change access here.", color=DANGER)
            return
        await self._reply(ctx, "Updated", f"{member.mention} was {'added to' if allow else 'removed from'} {ticket['code']}.", color=SUCCESS, ephemeral=False)

    @ticket.command(name="add", description="Add a member to this ticket.")
    @commands.guild_only()
    async def ticket_add(self, ctx: commands.Context, member: discord.Member) -> None:
        await self._member_access(ctx, member, True)

    @ticket.command(name="remove", description="Remove a member from this ticket.")
    @commands.guild_only()
    async def ticket_remove(self, ctx: commands.Context, member: discord.Member) -> None:
        await self._member_access(ctx, member, False)

    @ticket.command(name="list", description="Show open tickets (staff).")
    @commands.guild_only()
    async def ticket_list(self, ctx: commands.Context) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member)
        settings = await self.store.get_settings(ctx.guild.id)
        if not is_ticket_staff(ctx.author, settings):
            await self._reply(ctx, "Staff only", "Only staff can list tickets.", color=DANGER)
            return
        rows = await self.store.list_tickets(ctx.guild.id, state="open", limit=20)
        if not rows:
            await self._reply(ctx, "Open tickets", "No open tickets. 🎉")
            return
        lines = [
            f"**{r['code']}** · {r.get('category_name') or '—'} · <@{int(r['opener_id'])}>"
            + (f" · <#{int(r['channel_id'])}>" if r.get("channel_id") else "")
            + (" · claimed" if r["status"] == "claimed" else "")
            for r in rows
        ]
        await self._reply(ctx, f"Open tickets ({len(rows)})", "\n".join(lines))

    @ticket.command(name="panel", description="Post the ticket panel (pick-a-category menu) in a channel.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(channel="Where to post the panel. Defaults to this channel.")
    async def ticket_panel(self, ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
        assert ctx.guild
        dest = channel or ctx.channel
        if not isinstance(dest, discord.TextChannel):
            await self._reply(ctx, "Pick a text channel", "Use `.ticket panel #channel`.", color=DANGER)
            return
        try:
            await self.post_panel(ctx.guild, dest)
        except discord.HTTPException:
            await self._reply(ctx, "Couldn't post", f"I can't send messages in {dest.mention}.", color=DANGER)
            return
        await self._reply(ctx, "Panel posted", f"The ticket panel is live in {dest.mention}.", color=SUCCESS)

    @ticket.group(name="category", description="Manage ticket categories (admins).", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def ticket_category(self, ctx: commands.Context) -> None:
        if ctx.invoked_subcommand is None:
            await self.ticket_category_list(ctx)

    @ticket_category.command(name="list", description="List ticket categories.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def ticket_category_list(self, ctx: commands.Context) -> None:
        assert ctx.guild
        cats = await self.store.list_categories(ctx.guild.id)
        lines = []
        for c in cats:
            route = f"<#{int(c['parent_id'])}>" if c.get("parent_id") else "new private channel"
            flags = (" · Premium" if c.get("premium_only") else "") + ("" if c.get("enabled") else " · off")
            lines.append(f"{c.get('emoji') or '•'} **{c['name']}** → {route}{flags}")
        await self._reply(ctx, "Ticket categories", "\n".join(lines) or "No categories. Add one with `.ticket category add <name>`.")

    @ticket_category.command(name="add", description="Add a ticket category.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(name="Category name", route="Discord category (new channel per ticket) or text channel (private thread per ticket).")
    async def ticket_category_add(self, ctx: commands.Context, name: str, route: discord.CategoryChannel | discord.TextChannel | None = None) -> None:
        assert ctx.guild
        try:
            cat = await self.store.add_category(ctx.guild.id, name, parent_id=route.id if route else None)
        except TicketError as err:
            await self._reply(ctx, "Can't add", str(err), color=DANGER)
            return
        await self.refresh_panel(ctx.guild)
        await self._reply(ctx, "Category added", f"**{cat['name']}** is ready. Fine-tune routing and roles on the website → Moderation → Tickets.", color=SUCCESS)

    @ticket_category.command(name="rename", description="Rename a ticket category.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(old="Current name", new="New name")
    async def ticket_category_rename(self, ctx: commands.Context, old: str, *, new: str) -> None:
        assert ctx.guild
        cat = await self.store.find_category(ctx.guild.id, old)
        if cat is None:
            await self._reply(ctx, "Not found", f"No category called {old}. Use quotes for names with spaces.", color=DANGER)
            return
        try:
            cat = await self.store.update_category(ctx.guild.id, int(cat["id"]), name=new)
        except TicketError as err:
            await self._reply(ctx, "Can't rename", str(err), color=DANGER)
            return
        await self.refresh_panel(ctx.guild)
        await self._reply(ctx, "Renamed", f"Category is now **{cat['name']}**.", color=SUCCESS)

    @ticket_category.command(name="remove", description="Remove a ticket category.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def ticket_category_remove(self, ctx: commands.Context, *, name: str) -> None:
        assert ctx.guild
        cat = await self.store.find_category(ctx.guild.id, name)
        if cat is None:
            await self._reply(ctx, "Not found", f"No category called {name}.", color=DANGER)
            return
        await self.store.delete_category(ctx.guild.id, int(cat["id"]))
        await self.refresh_panel(ctx.guild)
        await self._reply(ctx, "Removed", f"**{cat['name']}** was removed. Old tickets keep their history.", color=SUCCESS)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(Tickets(bot))
