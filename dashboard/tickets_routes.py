"""Moderation & Safety → Tickets: routing setup, the panel message, and open/closed tickets with transcripts.

UI is FastHTML + MonsterUI only, kept compact: a three-way tab (Open · Closed · Setup),
one-line filters, and tidy rows that stack cleanly on a phone.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

import discord
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fasthtml.common import (
    A, Code, Details, Div, Form, Input, Optgroup, Option, P, Select, Span, Strong, Style, Summary, Textarea, to_xml,
)
from markupsafe import Markup
from monsterui.all import Button, ButtonT, Card, H3, Switch, UkIcon

from cogs.tickets import TicketError, clean_prefix, format_ts

TICKETS_CSS = """
.tk-tabs{display:inline-flex;gap:4px;padding:4px;border:1px solid hsl(var(--border));border-radius:12px;background:hsl(var(--background)/.5);margin:4px 0 16px}
.tk-tab{display:inline-flex;align-items:center;gap:6px;padding:6px 14px;border-radius:9px;font-size:14px;font-weight:500;color:hsl(var(--muted-foreground));text-decoration:none}
.tk-tab:hover{color:hsl(var(--foreground))}
.tk-tab.on{background:hsl(var(--accent, 199 89% 48%)/.16);color:hsl(var(--foreground))}
.tk-count{font-size:12px;opacity:.75}
.tk-filter{display:flex;gap:8px;margin-bottom:12px}
.tk-filter .uk-select{max-width:200px}
.tk-filter .uk-input{flex:1;min-width:0}
.tk-list{display:flex;flex-direction:column;border:1px solid hsl(var(--border));border-radius:14px;overflow:hidden}
.tk-row{display:grid;grid-template-columns:92px 1fr auto;gap:12px;align-items:center;padding:12px 16px;text-decoration:none;color:inherit;border-top:1px solid hsl(var(--border))}
.tk-row:first-child{border-top:0}
.tk-row:hover{background:hsl(var(--muted)/.35)}
.tk-code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;font-weight:600}
.tk-main{min-width:0}
.tk-subj{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px}
.tk-meta{font-size:12px;color:hsl(var(--muted-foreground));white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tk-side{display:flex;flex-direction:column;align-items:flex-end;gap:4px;font-size:12px;color:hsl(var(--muted-foreground))}
.tk-chip{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:600;border:1px solid hsl(var(--border))}
.tk-chip.open{color:#fcd34d;border-color:rgba(252,211,77,.35)}
.tk-chip.claimed{color:#7dd3fc;border-color:rgba(125,211,252,.35)}
.tk-chip.closed{color:hsl(var(--muted-foreground))}
.tk-chip.prem{color:#c4b5fd;border-color:rgba(196,181,253,.35)}
.tk-empty{padding:28px 16px;text-align:center;color:hsl(var(--muted-foreground));font-size:14px}
.tk-back{display:inline-flex;align-items:center;gap:4px;font-size:13px;color:hsl(var(--muted-foreground));text-decoration:none;margin-bottom:10px}
.tk-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:6px}
.tk-head h3{margin:0}
.tk-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px 16px;font-size:13px;margin:10px 0 4px}
.tk-facts span{display:block;color:hsl(var(--muted-foreground));font-size:11px;text-transform:uppercase;letter-spacing:.04em}
.tk-chat{display:flex;flex-direction:column;gap:10px;margin-top:14px;max-height:560px;overflow:auto;padding-right:4px}
.tk-msg{font-size:14px;line-height:1.45}
.tk-msg .who{font-weight:600;font-size:13px}
.tk-msg .when{font-size:11px;color:hsl(var(--muted-foreground));margin-left:6px}
.tk-msg .body{white-space:pre-wrap;word-break:break-word;color:hsl(var(--foreground)/.92)}
.tk-msg.bot .who{color:#7dd3fc}
.tk-msg.staff .who{color:#7dd3fc}
.tk-msg.discreet .who{color:#c4b5fd}
.tk-kind{display:inline-block;margin-left:6px;padding:0 6px;border-radius:999px;font-size:10px;font-weight:600;border:1px solid hsl(var(--border));vertical-align:middle}
.tk-kind.staff{color:#7dd3fc;border-color:rgba(125,211,252,.35)}
.tk-kind.discreet{color:#c4b5fd;border-color:rgba(196,181,253,.35)}
.tk-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.tk-cat{border:1px solid hsl(var(--border));border-radius:12px;margin-top:8px}
.tk-cat>summary{display:flex;align-items:center;gap:10px;padding:10px 14px;cursor:pointer;list-style:none}
.tk-cat>summary::-webkit-details-marker{display:none}
.tk-cat>summary .tk-route{margin-left:auto;font-size:12px;color:hsl(var(--muted-foreground));white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:45%}
.tk-cat .tk-cat-body{padding:4px 14px 14px}
.tk-inline{display:flex;flex-wrap:wrap;align-items:center;gap:16px;margin-top:10px}
.tk-inline,.tk-inline label{font-size:13px}
.tk-inline label{display:inline-flex;align-items:center;gap:8px}
.tk-cmds{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 10px}
.tk-cmds code{font-size:12px;padding:3px 8px;border-radius:8px;border:1px solid hsl(var(--border));background:hsl(var(--muted)/.3)}
.tk-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.tk-add{display:flex;gap:8px;margin-top:12px}
.tk-add .uk-input{flex:1;min-width:0}
@media (max-width:640px){
 .tk-tabs{display:flex}
 .tk-tab{flex:1;justify-content:center;padding:6px 8px}
 .tk-filter{flex-direction:column}
 .tk-filter .uk-select{max-width:none}
 .tk-row{grid-template-columns:1fr auto;gap:4px 10px;padding:12px 14px}
 .tk-row .tk-code{grid-column:1}
 .tk-row .tk-main{grid-column:1/-1;grid-row:2}
 .tk-row .tk-side{grid-column:2;grid-row:1;flex-direction:row;align-items:center}
 .tk-grid{grid-template-columns:1fr}
 .tk-facts{grid-template-columns:1fr 1fr}
 body.site .tk-detail.cm-card{padding:18px}
 .tk-cat>summary .tk-route{display:none}
}
"""


def _html(*parts: Any) -> Markup:
    return Markup("".join(to_xml(p) for p in parts if p is not None))


def _ago(ts: float | None) -> str:
    if not ts:
        return ""
    d = max(0, int(time.time() - float(ts)))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if d >= size:
            return f"{d // size}{unit} ago"
    return "just now"


def _field(label: str, control: Any, hint: str | None = None) -> Any:
    return Div(Span(label, cls="cm-label"), control, Span(hint, cls="cm-hint") if hint else None, cls="cm-field")


def _chan_select(name: str, groups: list, selected: int | None, empty: str, *, cats: list | None = None) -> Any:
    opts: list[Any] = [Option(empty, value="", selected=not selected)]
    if cats:
        opts.append(Optgroup(*[Option(f"📁 {n} (new channel per ticket)", value=str(i), selected=selected == i) for i, n in cats], label="Discord categories"))
    for label, chans in groups:
        opts.append(Optgroup(*[Option(f"#{n}" + (" (private thread per ticket)" if cats is not None else ""), value=str(i), selected=selected == i) for i, n in chans], label=label))
    return Select(*opts, name=name, cls="uk-select")


def _role_select(name: str, roles: list, selected: int | None, empty: str) -> Any:
    return Select(Option(empty, value="", selected=not selected), *[Option(f"@{n}", value=str(i), selected=selected == i) for i, n in roles], name=name, cls="uk-select")


def tabs(gid: int, tab: str, counts: dict) -> Any:
    def t(key: str, label: str, icon: str, n: int | None = None) -> Any:
        return A(UkIcon(icon, height=15, width=15), Span(label), Span(str(n), cls="tk-count") if n is not None else None,
                 href=f"/servers/{gid}/tickets?tab={key}", cls="tk-tab on" if tab == key else "tk-tab")
    return Div(t("open", "Open", "inbox", counts["open"]), t("closed", "Closed", "archive", counts["closed"]), t("setup", "Setup", "settings-2"), cls="tk-tabs")


def ticket_rows(gid: int, tab: str, rows: list[dict], cats: list[dict], cat_id: int | None, q: str) -> Any:
    filt = Form(
        Input(type="hidden", name="tab", value=tab),
        Select(Option("All categories", value=""), *[Option(c["name"], value=str(c["id"]), selected=cat_id == c["id"]) for c in cats],
               name="cat", cls="uk-select", onchange="this.form.submit()"),
        Input(type="search", name="q", value=q or None, placeholder="Search ID, subject or member", cls="uk-input"),
        method="get", action=f"/servers/{gid}/tickets", cls="tk-filter",
    )
    if not rows:
        empty = "No open tickets — all caught up." if tab == "open" else "No closed tickets yet."
        if q or cat_id:
            empty = "No tickets match that filter."
        return Div(filt, Div(Div(empty, cls="tk-empty"), cls="tk-list"))
    items = []
    for r in rows:
        status = r["status"]
        when = _ago(r.get("closed_at") if status == "closed" else r.get("created_at"))
        items.append(
            A(
                Span(r["code"], cls="tk-code"),
                Div(
                    Div(r.get("subject") or "No subject", cls="tk-subj"),
                    Div(f"{r.get('category_name') or 'Ticket'} · @{r.get('opener_name') or r['opener_id']}", cls="tk-meta"),
                    cls="tk-main",
                ),
                Div(Span({"open": "Open", "claimed": "Claimed", "closed": "Closed"}.get(status, status), cls=f"tk-chip {status}"), Span(when), cls="tk-side"),
                href=f"/servers/{gid}/tickets?" + urlencode({"tab": tab, "ticket": r["id"]}), cls="tk-row",
            )
        )
    return Div(filt, Div(*items, cls="tk-list"))



def _transcript_msg(m: dict) -> Any:
    kind = str(m.get("kind") or "message")
    name = m.get("author_name") or str(m.get("author_id") or "")
    if kind == "discreet":
        who, chip, cls = name, "Discreet", "tk-msg discreet"
    elif kind == "staff_reply":
        who, chip, cls = name, "Staff reply", "tk-msg staff"
    else:
        who, chip, cls = name, None, ("tk-msg bot" if m.get("is_bot") else "tk-msg")
    return Div(
        Div(Span(who, cls="who"), Span(chip, cls=f"tk-kind {kind}") if chip else None, Span(format_ts(m.get("created_at")), cls="when")),
        Div((m.get("content") or "") + (f"  📎 {m['attachments']}" if m.get("attachments") else ""), cls="body"),
        cls=cls,
    )


def ticket_detail(gid: int, tab: str, t: dict, messages: list[dict], csrf: str) -> Any:
    status = t["status"]
    facts = [
        Div(Span("Category"), t.get("category_name") or "—"),
        Div(Span("Opened by"), f"@{t.get('opener_name') or t['opener_id']}"),
        Div(Span("Opened"), format_ts(t.get("created_at"))),
    ]
    if t.get("claimed_by"):
        facts.append(Div(Span("Claimed by"), t.get("claimed_by_name") or str(t["claimed_by"])))
    if status == "closed":
        facts.append(Div(Span("Closed"), f"{format_ts(t.get('closed_at'))} · {t.get('closed_by_name') or '—'}"))
        if t.get("close_reason"):
            facts.append(Div(Span("Reason"), t["close_reason"]))
    chat = [_transcript_msg(m) for m in messages]
    action = None
    if status != "closed":
        action = Form(
            Input(type="hidden", name="csrf_token", value=csrf), Input(type="hidden", name="action", value="close_ticket"),
            Input(type="hidden", name="ticket_id", value=str(t["id"])),
            Button(UkIcon("lock", height=14, width=14), " Close ticket", type="submit", cls=(ButtonT.destructive, ButtonT.sm)),
            method="post", action=f"/servers/{gid}/tickets",
        )
    return Div(
        A(UkIcon("arrow-left", height=14, width=14), Span("Back to tickets"), href=f"/servers/{gid}/tickets?tab={tab}", cls="tk-back"),
        Card(
            Div(H3(t["code"], cls="tk-code"), Div(Span({"open": "Open", "claimed": "Claimed", "closed": "Closed"}.get(status, status), cls=f"tk-chip {status}"), action, cls="tk-inline", style="margin:0"), cls="tk-head"),
            P(t.get("subject") or "No subject", cls="muted"),
            Div(*facts, cls="tk-facts"),
            Div(*chat, cls="tk-chat") if chat else P("No messages saved yet.", cls="muted", style="margin-top:12px"),
            cls="card cm-card tk-detail",
        ),
    )


def setup_panel(gid: int, d: dict, csrf: str) -> Any:
    s = d["settings"]
    action = f"/servers/{gid}/tickets"

    def hidden(act: str, **extra: Any) -> list:
        return [Input(type="hidden", name="csrf_token", value=csrf), Input(type="hidden", name="action", value=act),
                *[Input(type="hidden", name=k, value=str(v)) for k, v in extra.items()]]

    general = Card(
        H3("General", cls="cm-title"),
        Form(
            *hidden("settings"),
            Div(
                _field("Log channel", _chan_select("log_channel_id", d["channels"], s.get("log_channel_id"), "None"), "New and closed tickets (with transcript file) are posted here."),
                _field("Default staff role", _role_select("staff_role_id", d["roles"], s.get("staff_role_id"), "None"), "Pinged and given access when a category has no role."),
                _field("Ticket ID prefix", Input(name="prefix", value=s.get("prefix") or "MEOW", maxlength="8", cls="uk-input"), f"IDs look like {(s.get('prefix') or 'MEOW')}-0001."),
                _field("Open tickets per member", Input(name="max_open", type="number", min="0", max="10", value=str(s.get("max_open") or 3), cls="uk-input"), "0 = no limit."),
                cls="tk-grid",
            ),
            Div(Span(Switch(name="enabled", value="1", checked=bool(s.get("enabled")), aria_label="Tickets on"), Span(" Tickets on", cls="cm-label"), cls="tk-inline", style="margin:0"),
                Button("Save", type="submit", cls=(ButtonT.primary, ButtonT.sm)), cls="tk-actions", style="justify-content:space-between;align-items:center"),
            method="post", action=action, cls="cm-form",
        ),
        cls="card cm-card",
    )

    cat_blocks = []
    for c in d["categories"]:
        route = d["route_names"].get(c.get("parent_id") or 0, "New private channel")
        cat_blocks.append(
            Details(
                Summary(Span(c.get("emoji") or "•"), Strong(c["name"]),
                        Span("Premium", cls="tk-chip prem") if c.get("premium_only") else None,
                        Span("Off", cls="tk-chip closed") if not c.get("enabled") else None,
                        Span(f"→ {route}", cls="tk-route"), UkIcon("chevron-down", height=14, width=14)),
                Div(
                    Form(
                        *hidden("cat_save", category_id=c["id"]),
                        Div(
                            _field("Name", Input(name="name", value=c["name"], maxlength="40", required=True, cls="uk-input")),
                            _field("Emoji", Input(name="emoji", value=c.get("emoji") or None, maxlength="8", cls="uk-input")),
                            cls="tk-grid",
                        ),
                        _field("Description", Input(name="description", value=c.get("description") or None, maxlength="100", cls="uk-input")),
                        Div(
                            _field("Send tickets to", _chan_select("parent_id", d["channels"], c.get("parent_id"), "New channel (no category)", cats=d["categories_discord"])),
                            _field("Staff role", _role_select("staff_role_id", d["roles"], c.get("staff_role_id"), "Use default")),
                            cls="tk-grid",
                        ),
                        _field("Only members with role", _role_select("required_role_id", d["roles"], c.get("required_role_id"), "Anyone"), "Optional extra lock, e.g. your own supporter role."),
                        Div(
                            Span(Switch(name="premium_only", value="1", checked=bool(c.get("premium_only")), aria_label="Premium only"), Span(" Premium members only"), cls="tk-inline", style="margin:0"),
                            Span(Switch(name="enabled", value="1", checked=bool(c.get("enabled")), aria_label="Enabled"), Span(" Enabled"), cls="tk-inline", style="margin:0"),
                            cls="tk-inline",
                        ),
                        Div(Button("Save", type="submit", cls=(ButtonT.primary, ButtonT.sm)),
                            Button("Delete", type="submit", name="action", value="cat_delete", formnovalidate=True, cls=(ButtonT.ghost, ButtonT.sm),
                                   onclick="return confirm('Delete this category? Old tickets keep their history.')"),
                            cls="tk-actions"),
                        method="post", action=action,
                    ),
                    cls="tk-cat-body",
                ),
                cls="tk-cat",
            )
        )
    categories = Card(
        H3("Categories", cls="cm-title"),
        P("Each type routes to its own place: pick a Discord category for a private channel per ticket, or a text channel for a private thread.", cls="cm-hint"),
        *cat_blocks,
        Form(*hidden("cat_add"), Input(name="name", placeholder="New category, e.g. Billing", maxlength="40", required=True, cls="uk-input"),
             Button("Add", type="submit", cls=(ButtonT.secondary, ButtonT.sm)), method="post", action=action, cls="tk-add"),
        cls="card cm-card",
    )

    panel_where = d["route_names"].get(s.get("panel_channel_id") or 0)
    panel = Card(
        H3("Ticket panel", cls="cm-title"),
        P(f"Live in {panel_where}. Saving categories updates it automatically." if panel_where and s.get("panel_message_id")
          else "Post a message with a pick-a-category menu so members can open tickets.", cls="cm-hint"),
        Form(
            *hidden("panel_post"),
            Div(
                _field("Title", Input(name="panel_title", value=s.get("panel_title") or None, placeholder="Need help? Open a ticket", maxlength="80", cls="uk-input")),
                _field("Post in", _chan_select("panel_channel_id", d["channels"], s.get("panel_channel_id"), "Choose a channel")),
                cls="tk-grid",
            ),
            _field("Message", Textarea(s.get("panel_text") or "", name="panel_text", rows="2", maxlength="400", placeholder="Pick a category below and a private ticket will open just for you and the staff team.", cls="uk-textarea")),
            Div(Button("Post panel" if not s.get("panel_message_id") else "Repost panel", type="submit", cls=(ButtonT.primary, ButtonT.sm)), cls="tk-actions"),
            method="post", action=action,
        ),
        cls="card cm-card",
    )
    help_ = Card(
        H3("In Discord", cls="cm-title"),
        Div(*[Code(c) for c in (".ticket open <category> [subject]", "!r <message>", "!h <message>", "!claim", "!close [reason]", ".ticket add @member", ".ticket list", ".ticket panel #channel")], cls="tk-cmds"),
        P("Slash versions of the .ticket commands work too. !r, !h, !claim and !close only work for staff, inside a ticket. .report still works for flagging a single message or member.", cls="cm-hint"),
        cls="card cm-card",
    )
    return Div(general, categories, panel, help_, cls="coupons-x")


def page(gid: int, d: dict, csrf: str) -> Markup:
    if d.get("unavailable"):
        return _html(Card(P("Tickets are still starting. Refresh in a moment.", cls="muted"), cls="card cm-card"))
    body: Any
    if d["tab"] == "setup":
        body = setup_panel(gid, d, csrf)
    elif d.get("ticket"):
        body = ticket_detail(gid, d["tab"], d["ticket"], d["messages"], csrf)
    else:
        body = ticket_rows(gid, d["tab"], d["rows"], d["categories"], d["cat_id"], d["q"])
    return _html(Style(TICKETS_CSS), tabs(gid, d["tab"], d["counts"]), body)


def _int(value: Any) -> int | None:
    raw = str(value or "").strip()
    return int(raw) if raw.isdigit() else None


def register_ticket_routes(app: FastAPI) -> None:
    @app.get("/servers/{guild_id}/tickets", response_class=HTMLResponse)
    async def tickets_get(request: Request, guild_id: int):
        from dashboard.routes import _bot, _grouped_channels, _guild_or_redirect, _nav, _roles, render

        redir, guild, _user = await _guild_or_redirect(request, guild_id)
        if redir:
            return redir
        assert guild
        cog = _bot(request).get_cog("Tickets")
        qp = request.query_params
        tab = str(qp.get("tab") or "open")
        if tab not in {"open", "closed", "setup"}:
            tab = "open"
        d: dict[str, Any] = {"tab": tab}
        if cog is None:
            d["unavailable"] = True
        else:
            store = cog.store
            d["counts"] = await store.counts(guild.id)
            d["categories"] = await store.list_categories(guild.id)
            d["settings"] = await store.get_settings(guild.id)
            d["cat_id"] = _int(qp.get("cat"))
            d["q"] = str(qp.get("q") or "")[:80]
            tid = _int(qp.get("ticket"))
            if tid:
                t = await store.get_ticket(guild.id, tid)
                if t is not None:
                    d["ticket"] = t
                    d["messages"] = await store.messages(tid)
            if tab != "setup" and not d.get("ticket"):
                d["rows"] = await store.list_tickets(guild.id, state=tab, category_id=d["cat_id"], query=d["q"])
            if tab == "setup":
                grouped = _grouped_channels(guild)
                d["channels"] = [(label, [(c.id, c.name) for c in chans]) for label, chans in grouped]
                d["categories_discord"] = [(c.id, c.name) for c in getattr(guild, "categories", [])]
                d["roles"] = [(r.id, r.name) for r in _roles(guild)]
                names: dict[int, str] = {i: f"📁 {n}" for i, n in d["categories_discord"]}
                for _label, chans in d["channels"]:
                    names.update({i: f"#{n}" for i, n in chans})
                d["route_names"] = names
        html = page(guild.id, d, request.session.get("csrf_token", ""))
        return render(request, "tickets.html", **_nav(guild, "tickets"), tickets_html=html)

    @app.post("/servers/{guild_id}/tickets")
    async def tickets_post(request: Request, guild_id: int):
        from dashboard.routes import _bot, _form, _guild_or_redirect, _roles, _text_channels, flash

        redir, guild, user = await _guild_or_redirect(request, guild_id)
        if redir:
            return redir
        assert guild
        form = await _form(request)
        cog = _bot(request).get_cog("Tickets")
        setup_back = RedirectResponse(f"/servers/{guild_id}/tickets?tab=setup", status_code=303)
        if cog is None:
            flash(request, "error", "Tickets are still starting. Try again in a moment.")
            return setup_back
        store = cog.store
        action = str(form.get("action") or "")
        text_ids = {c.id for c in _text_channels(guild)}
        route_ids = text_ids | {c.id for c in getattr(guild, "categories", [])}
        role_ids = {r.id for r in _roles(guild)}

        def pick(name: str, valid: set[int]) -> int | None:
            v = _int(form.get(name))
            return v if v in valid else None

        try:
            if action == "settings":
                max_open = _int(form.get("max_open"))
                await store.set_settings(
                    guild.id,
                    enabled=1 if form.get("enabled") == "1" else 0,
                    prefix=clean_prefix(form.get("prefix") or "MEOW"),
                    log_channel_id=pick("log_channel_id", text_ids),
                    staff_role_id=pick("staff_role_id", role_ids),
                    max_open=min(10, max_open if max_open is not None else 3),
                )
                flash(request, "ok", "Ticket settings saved.")
            elif action == "cat_add":
                cat = await store.add_category(guild.id, str(form.get("name") or ""))
                await cog.refresh_panel(guild)
                flash(request, "ok", f"Added {cat['name']}. Open it below to set where it routes.")
            elif action == "cat_save":
                cid = _int(form.get("category_id")) or 0
                await store.update_category(
                    guild.id, cid,
                    name=str(form.get("name") or ""),
                    emoji=str(form.get("emoji") or "").strip()[:8] or None,
                    description=str(form.get("description") or "").strip()[:100] or None,
                    parent_id=pick("parent_id", route_ids),
                    staff_role_id=pick("staff_role_id", role_ids),
                    required_role_id=pick("required_role_id", role_ids),
                    premium_only=1 if form.get("premium_only") == "1" else 0,
                    enabled=1 if form.get("enabled") == "1" else 0,
                )
                await cog.refresh_panel(guild)
                flash(request, "ok", "Category saved.")
            elif action == "cat_delete":
                ok = await store.delete_category(guild.id, _int(form.get("category_id")) or 0)
                await cog.refresh_panel(guild)
                flash(request, "ok" if ok else "error", "Category deleted." if ok else "That category was already gone.")
            elif action == "panel_post":
                ch_id = pick("panel_channel_id", text_ids)
                await store.set_settings(
                    guild.id,
                    panel_title=str(form.get("panel_title") or "").strip()[:80] or None,
                    panel_text=str(form.get("panel_text") or "").strip()[:400] or None,
                )
                channel = guild.get_channel(ch_id) if ch_id else None
                if not isinstance(channel, discord.TextChannel):
                    raise TicketError("Choose a channel to post the panel in.")
                try:
                    await cog.post_panel(guild, channel)
                except discord.HTTPException as err:
                    raise TicketError(f"I can't post in #{channel.name}. Check my Send Messages permission there.") from err
                flash(request, "ok", f"Ticket panel posted in #{channel.name}.")
            elif action == "close_ticket":
                tid = _int(form.get("ticket_id")) or 0
                name = f"{user.get('username') or user.get('id')} (website)" if isinstance(user, dict) else "website"
                actor = guild.get_member(int(user["id"])) if isinstance(user, dict) and str(user.get("id", "")).isdigit() else None
                err = await cog.close_ticket(guild, tid, actor, reason="Closed from the website", actor_name=name)
                flash(request, "error" if err else "ok", err or "Ticket closed and transcript saved.")
                return RedirectResponse(f"/servers/{guild_id}/tickets?tab=closed&ticket={tid}", status_code=303)
            else:
                flash(request, "error", "Unknown action.")
        except TicketError as err:
            flash(request, "error", str(err))
        return setup_back
