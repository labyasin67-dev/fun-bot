"""Site shell (head, top bar, navigation, alerts, footer) built with FastHTML + MonsterUI.

FastHTML's FT components and MonsterUI (FrankenUI + Tailwind) render the layout
pieces to HTML, which the existing Jinja templates drop in. The FastAPI routes,
forms and page content stay exactly as they were; only the look changes.
"""

from __future__ import annotations

from typing import Any

from fasthtml.common import (
    A,
    P,
    Section,
    Aside,
    Details,
    Div,
    Footer,
    Form,
    Code,
    Header,
    Img,
    Input,
    Li,
    Link,
    Nav,
    Span,
    Strong,
    Summary,
    Ul,
    Select,
    Option,
    Optgroup,
    Table,
    Thead,
    Tbody,
    Tr,
    Th,
    Td,
    to_xml,
)
from markupsafe import Markup
from monsterui.all import (
    H1,
    H3,
    Alert,
    AlertT,
    Button,
    ButtonT,
    Card,
    DivLAligned,
    Grid,
    Label,
    LabelT,
    NavContainer,
    NavHeaderLi,
    NavT,
    Switch,
    Theme,
    UkIcon,
)

CSS_VERSION = "fh6"

# (group, [(active key, label, path under /servers/{id})])
NAV_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    ("Overview", (("overview", "Overview", ""),)),
    ("Moderation & Safety", (
        ("moderation", "Moderation", "/moderation"),
        ("alts", "Alt detection", "/alts"),
        ("reports", "Reports", "/reports"),
        ("auditlogs", "Audit Logs", "/auditlogs"),
    )),
    ("Roles", (("customroles", "Custom Roles", "/customroles"), ("selfroles", "Self roles", "/selfroles"))),
    ("Community", (
        ("levels", "Levels", "/levels"),
        ("welcome", "Messages", "/welcome"),
        ("games", "Games", "/games"),
        ("channels", "Channels", "/channels"),
    )),
    ("Creator Integration", (("youtube", "YouTube alerts", "/youtube"), ("twitch", "Twitch alerts", "/twitch"))),
    ("Premium & Billing", (("billing", "Billing", "/billing"),)),
)


NAV_ICONS = {
    "overview": "layout-dashboard",
    "moderation": "shield",
    "alts": "user-search",
    "reports": "flag",
    "auditlogs": "scroll-text",
    "customroles": "palette",
    "selfroles": "mouse-pointer-click",
    "levels": "trophy",
    "welcome": "message-square",
    "games": "gamepad-2",
    "channels": "hash",
    "youtube": "youtube",
    "twitch": "twitch",
    "billing": "credit-card",
    "admin": "settings",
    "servers": "arrow-left",
}


def _icon(key: str, size: int = 16) -> Any:
    return UkIcon(NAV_ICONS.get(key, "circle"), height=size, width=size, cls="nav-icon")


def _html(*parts: Any) -> Markup:
    return Markup("".join(to_xml(p) for p in parts if p is not None))


def head() -> Markup:
    """MonsterUI theme headers (FrankenUI CSS/JS, Tailwind, icons) plus the site stylesheet."""
    hdrs = Theme.blue.headers(mode="dark", daisy=False, radii="uk-radii-md", shadows="uk-shadows-sm", font="uk-font-sm")
    return _html(*hdrs, Link(rel="stylesheet", href=f"/static/site.css?v={CSS_VERSION}"))


def active_label(active: str | None) -> str:
    for _group, items in NAV_GROUPS:
        for key, label, _path in items:
            if key == active:
                return label
    return "Menu"


def _nav_list(guild: Any, active: str | None, is_admin: bool, *, all_label: str) -> Any:
    items: list[Any] = []
    for group, links in NAV_GROUPS:
        items.append(NavHeaderLi(group))
        for key, label, path in links:
            items.append(Li(A(_icon(key), Span(label), href=f"/servers/{guild.id}{path}"), cls="uk-active" if key == active else ""))
    if is_admin:
        items.append(NavHeaderLi("Admin"))
        items.append(Li(A(_icon("admin"), Span("Admin"), href="/admin")))
        items.append(Li(A(_icon("admin"), Span("Admin settings"), href="/admin-settings")))
        items.append(Li(A(_icon("billing"), Span("Coupons"), href="/admin/coupons")))
    items.append(NavHeaderLi("Servers"))
    items.append(Li(A(_icon("servers"), Span(all_label), href="/servers")))
    return NavContainer(*items, cls=(NavT.secondary, "site-nav"))


def topbar(user: dict | None = None, guild: Any = None, is_admin: bool = False, avatar_url: str | None = None, csrf_token: str = "") -> Markup:
    brand = A(
        Span(UkIcon("coffee", height=17, width=17), cls="brand-mark"),
        Span("Meowchi Cafe"),
        cls="brand",
        href="/servers" if user else "/",
    )
    left: list[Any] = [brand]
    if guild is not None:
        left += [Span("/", cls="crumb-sep"), Strong(guild.name, cls="crumb-guild")]
    right: list[Any] = [A("Pricing", href="/pricing", cls="top-link")]
    if user:
        right.append(A("Twitch", href="/twitch", cls="top-link"))
    if is_admin:
        right.append(A("Admin", href="/admin", cls="top-link"))
        right.append(A("Admin settings", href="/admin-settings", cls="top-link"))
        right.append(A("Coupons", href="/admin/coupons", cls="top-link"))
    if user:
        chip: list[Any] = []
        if avatar_url:
            chip.append(Img(src=avatar_url, alt=""))
        chip.append(Span(user.get("username", "")))
        right.append(Span(*chip, cls="user-chip"))
        right.append(
            Form(
                Input(type="hidden", name="csrf_token", value=csrf_token),
                Button("Log out", cls=(ButtonT.secondary, ButtonT.sm)),
                method="post",
                action="/logout",
                cls="logout-form",
            )
        )
    return _html(Header(Div(*left, cls="topbar-left"), Div(*right, cls="topbar-right"), cls="topbar"))


def mobile_nav(guild: Any, active: str | None, is_admin: bool = False) -> Markup:
    return _html(
        Div(
            Details(
                Summary(
                    Span("Menu", cls="mnav-label"),
                    Span(active_label(active), cls="mnav-current"),
                    UkIcon("chevron-down", height=16, width=16, cls="mnav-chev"),
                ),
                Nav(_nav_list(guild, active, is_admin, all_label="All servers"), cls="mnav-body", aria_label="Server panels"),
                cls="mnav",
                id="panel-menu",
            ),
            cls="mobile-nav",
        )
    )


def sidebar(guild: Any, active: str | None, is_admin: bool = False) -> Markup:
    return _html(
        Aside(
            Div(guild.name, cls="sidebar-guild"),
            Nav(_nav_list(guild, active, is_admin, all_label="All servers"), cls="nav", aria_label="Server panels"),
            cls="sidebar",
        )
    )


def flash(kind: str, message: str) -> Markup:
    cls = AlertT.success if kind == "ok" else AlertT.error
    return _html(Alert(message, cls=(cls, "flash", kind)))


def upgrade_banner(pricing_url: str) -> Markup:
    return _html(
        Alert(
            "This server needs Meowchi Cafe Premium — ",
            A("subscribe at the pricing page", href=pricing_url),
            ".",
            cls=(AlertT.warning, "flash", "error", "upgrade-banner"),
        )
    )


def footer() -> Markup:
    return _html(
        Footer(
            Nav(
                Div(Div("Product", cls="footer-title"), A("Pricing", href="/pricing"), A("Your servers", href="/servers"), cls="footer-col"),
                Div(
                    Div("Legal & contact", cls="footer-title"),
                    A("Contact", href="/contact"),
                    A("Privacy", href="/privacy"),
                    A("Terms", href="/terms"),
                    cls="footer-col",
                ),
                cls="footer-groups",
                aria_label="Site",
            ),
            Div("Made by Whiskey/WarRaven", cls="footer-credit"),
            Div("Meowchi Cafe is operated as a legal business in Australia · ABN 20 663 730 704", cls="footer-credit"),
            cls="site-footer",
        )
    )


# ---------- page building blocks (MonsterUI) ----------

FEATURES: tuple[tuple[str, str, str], ...] = (
    ("shield", "Moderation & Safety", "Mod log, warnings, alt detection, member reports and per-event audit logs sent to the channel you pick."),
    ("youtube", "Creator Integration", "Post an alert the moment a YouTube channel uploads, with your own message and @everyone, role or no ping."),
    ("palette", "Roles", "Member-made custom roles with gradients, plus button self-roles for your community."),
    ("message-square", "Messages", "Welcome, leave and ban messages with placeholders, all edited from one screen."),
    ("gamepad-2", "Games & channels", "Games, counting and every assigned channel in one place, no slash commands needed."),
)


def landing(login_disabled: bool = False, oauth_ready: bool = True) -> Markup:
    """Public home page, built entirely from FastHTML + MonsterUI components."""
    if login_disabled or not oauth_ready:
        cta: Any = P(
            "Login is not configured on this instance yet. Set ", Code("DISCORD_CLIENT_SECRET"), ", ",
            Code("DASHBOARD_URL"), ", and ", Code("SESSION_SECRET"),
            ", and add the redirect URL in the Discord Developer Portal under OAuth2 → Redirects.",
            cls="muted",
        )
    else:
        cta = Div(
            A(UkIcon("log-in", height=16, width=16), Span("Log in with Discord"), href="/login", cls=(ButtonT.primary, "uk-btn", "btn", "btn-lg")),
            A("See pricing", href="/pricing", cls=(ButtonT.ghost, "uk-btn", "btn-lg", "btn-ghost")),
            cls="hero-actions",
        )
    hero = Section(
        Label("Meowchi Cafe dashboard", cls=(LabelT.primary, "hero-badge")),
        H1("Manage your servers from one place", cls="hero-title"),
        P(
            "Assign channels, tweak levels and welcome messages, control games, and review alt-detection — "
            "all without digging through slash commands. Built for phones as well as desktops.",
            cls="hero-sub",
        ),
        cta,
        cls="hero-x",
    )
    cards = [
        Card(
            DivLAligned(Span(UkIcon(icon, height=18, width=18), cls="feat-icon"), H3(title, cls="feat-title")),
            P(text, cls="feat-text"),
            cls="feat-card",
        )
        for icon, title, text in FEATURES
    ]
    features = Section(
        Div(Div("Everything in one dashboard", cls="section-title"), P("Every setting the bot has, grouped the way you think about your server.", cls="muted"), cls="section-head"),
        Grid(*cards, cols_sm=1, cols_md=2, cols_lg=3, cols_xl=3, gap=4),
        cls="features-x",
    )
    steps = Section(
        Div(Div("Up and running in a minute", cls="section-title"), cls="section-head"),
        Grid(
            *[
                Div(Span(str(i), cls="step-num"), Div(t, cls="step-title"), P(d, cls="muted"), cls="step-x")
                for i, (t, d) in enumerate(
                    (
                        ("Log in with Discord", "We only see servers where you have Administrator."),
                        ("Pick a server", "Invite the bot if it is not there yet."),
                        ("Change settings", "Saved instantly — the bot picks them up right away."),
                    ),
                    start=1,
                )
            ],
            cols_sm=1, cols_md=3, cols_lg=3, cols_xl=3, gap=4,
        ),
        cls="steps-x",
    )
    return _html(Div(hero, features, steps, cls="landing"))


def page_head(title: str, subtitle: str = "", icon: str | None = None) -> Markup:
    parts: list[Any] = []
    if icon:
        parts.append(Span(UkIcon(NAV_ICONS.get(icon, icon), height=20, width=20), cls="page-icon"))
    parts.append(Div(H1(title, cls="page-title"), P(subtitle, cls="lede") if subtitle else None))
    return _html(Div(*parts, cls="page-head"))


def stat(value: Any, label: str, icon: str) -> Markup:
    return _html(
        Card(
            Div(
                Div(Div(str(value), cls="stat"), Div(label, cls="stat-label")),
                Span(UkIcon(icon, height=18, width=18), cls="stat-icon"),
                cls="stat-row",
            ),
            cls="stat-card",
        )
    )


def cat_icon(key: str) -> Markup:
    return _html(Span(UkIcon(NAV_ICONS.get(key, key), height=18, width=18), cls="cat-icon"))


# ---------- pricing page (FastHTML + MonsterUI only) ----------

PLAN_FEATURES: dict[str, tuple[str, ...]] = {
    "monthly": ("All Premium commands for one server", "Full web dashboard", "Cancel anytime"),
    "yearly": ("Everything in Monthly", "One payment a year", "Cancel anytime"),
    "lifetime": ("Everything in Yearly", "Pay once, never renews", "No further charges"),
}


def _plan_href(plan: str, logged_in: bool, trial: bool = False) -> str:
    target = f"/subscribe?plan={plan}" + ("&trial=1" if trial else "")
    if logged_in:
        return target
    from urllib.parse import quote

    return "/login?next=" + quote(target, safe="")


def _plan_card(row: dict, *, featured: bool, payments_ready: bool, trial_days: int, logged_in: bool) -> Any:
    key = row["key"]
    is_sub = row.get("mode") == "subscription"
    unit = {"monthly": "/ month", "yearly": "/ year"}.get(key, "one-time")
    top = Div(
        Span(row["label"], cls="pc-name"),
        Label(row.get("saving", ""), cls=(LabelT.primary, "pc-pill")) if featured or key == "lifetime" else None,
        cls="pc-top",
    )
    price = Div(Span(f"${row['price_dollars']}", cls="pc-amount"), Span(f"AUD {unit}", cls="pc-unit"), cls="pc-price")
    feats = Ul(*[Li(UkIcon("check", height=14, width=14, cls="pc-check"), Span(f)) for f in PLAN_FEATURES.get(key, ())], cls="pc-feats")
    if payments_ready:
        actions: list[Any] = []
        if is_sub:
            actions.append(
                A(f"Start {trial_days}-day free trial", href=_plan_href(key, logged_in, trial=True),
                  cls=(ButtonT.primary, "uk-btn", "pc-btn"))
            )
            actions.append(
                A(f"Subscribe {row['label'].lower()}", href=_plan_href(key, logged_in),
                  cls=(ButtonT.ghost, "uk-btn", "pc-btn"))
            )
            note = P(f"{trial_days} days free, then ${row['price_dollars']} AUD {unit}. Cancel before it ends and you pay nothing.", cls="pc-note")
        else:
            actions.append(A("Buy Lifetime", href=_plan_href(key, logged_in), cls=(ButtonT.primary, "uk-btn", "pc-btn")))
            note = P("One payment. No trial, no renewal.", cls="pc-note")
    else:
        actions = [Button("Payments not connected yet", disabled=True, cls=(ButtonT.secondary, "pc-btn"))]
        note = None
    return Card(top, price, P(row.get("tagline", ""), cls="pc-tag"), feats, Div(*actions, cls="pc-actions"), note,
                cls=("pc-card", "pc-featured" if featured else ""))


def pricing(plans: dict, payments_ready: bool = True, trial_days: int = 7, cancellation_policy: str = "", logged_in: bool = False) -> Markup:
    """Public pricing page: three plans, 7-day trial buttons. FastHTML + MonsterUI components only."""
    order = [k for k in ("monthly", "yearly", "lifetime") if k in plans]
    head_ = Section(
        Label("Meowchi Cafe Premium", cls=(LabelT.primary, "hero-badge")),
        H1("Simple pricing", cls="pc-title"),
        P(f"One plan per Discord server. Monthly and Yearly start with a {trial_days}-day free trial.", cls="pc-sub"),
        cls="pc-head",
    )
    cards = Grid(
        *[_plan_card(plans[k], featured=(k == "yearly"), payments_ready=payments_ready, trial_days=trial_days, logged_in=logged_in) for k in order],
        cols_sm=1, cols_md=3, cols_lg=3, cols_xl=3, gap=4, cls="pc-grid",
    )
    faq = Section(
        Grid(
            Div(H3("Free trial", cls="pc-faq-q"), P(f"Monthly and Yearly include {trial_days} days free. Your card is not charged until the trial ends.", cls="muted")),
            Div(H3("Payments", cls="pc-faq-q"), P("Handled securely by Stripe. Prices in Australian dollars.", cls="muted")),
            Div(H3("Cancellation", cls="pc-faq-q"), P(cancellation_policy, cls="muted")),
            cols_sm=1, cols_md=3, cols_lg=3, cols_xl=3, gap=4,
        ),
        cls="pc-faq",
    )
    notice = None if payments_ready else P("Payments are not connected on this instance yet.", cls="pc-note")
    links = P(A("Terms", href="/terms"), " · ", A("Privacy", href="/privacy"), " · ", A("Contact", href="/contact"),
              " · Made by Whiskey/WarRaven", cls="pc-links")
    return _html(Div(head_, cards, notice, faq, links, cls="pricing-x"))


# ---------- admin coupon manager (FastHTML + MonsterUI only) ----------

def _duration_text(row: dict) -> str:
    d = row.get("duration") or ""
    if d == "repeating" and row.get("duration_in_months"):
        return f"{row['duration_in_months']} months"
    return {"once": "First payment", "forever": "Forever"}.get(d, d or "—")


def coupon_manager(promos: list[dict], csrf_token: str = "", stripe_ready: bool = True, default_code: str = "") -> Markup:
    """Admin-only coupons page: create a coupon + promo code, list existing codes."""
    field = lambda label, control, hint=None: Div(  # noqa: E731
        Span(label, cls="cm-label"), control, Span(hint, cls="cm-hint") if hint else None, cls="cm-field"
    )
    form = Form(
        Input(type="hidden", name="csrf_token", value=csrf_token),
        Grid(
            field("Code", Input(name="code", required=True, value=default_code or None, placeholder="Generated automatically if you clear this", pattern="[A-Za-z0-9-]+", cls="uk-input"), "Random unguessable code. You can replace it."),
            field("Percent off", Input(name="percent_off", type="number", min="1", max="100", step="1", required=True, placeholder="20", cls="uk-input")),
            field(
                "Duration",
                Select(
                    Option("Once (first payment)", value="once"),
                    Option("Repeating (months)", value="repeating"),
                    Option("Forever", value="forever"),
                    name="duration",
                    cls="uk-select",
                ),
            ),
            field("Months", Input(name="duration_in_months", type="number", min="1", placeholder="3", cls="uk-input"), "Only for repeating"),
            field("Max redemptions", Input(name="max_redemptions", type="number", min="1", placeholder="Unlimited", cls="uk-input"), "Optional"),
            cols_sm=1, cols_md=2, cols_lg=5, cols_xl=5, gap=3,
        ),
        Div(Button("Create code", type="submit", cls=(ButtonT.primary, "cm-btn"), disabled=not stripe_ready), cls="cm-actions"),
        method="post",
        action="/admin/coupons",
        cls="cm-form",
    )
    if promos:
        rows = [
            Tr(
                Td(Code(p["code"], cls="cm-code")),
                Td(f"{p['percent_off']:g}%" if p.get("percent_off") is not None else (f"${(p.get('amount_off') or 0) / 100:.2f}")),
                Td(_duration_text(p)),
                Td(f"{p['times_redeemed']} / {p['max_redemptions']}" if p.get("max_redemptions") else f"{p['times_redeemed']} / ∞"),
                Td(Label("Active", cls=(LabelT.primary,)) if p.get("active") else Span("Inactive", cls="muted")),
            )
            for p in promos
        ]
        listing: Any = Div(
            Table(Thead(Tr(Th("Code"), Th("Discount"), Th("Applies to"), Th("Used"), Th("Status"))), Tbody(*rows), cls="uk-table uk-table-divider cm-table"),
            cls="table-wrap",
        )
    else:
        listing = P("No promotion codes yet.", cls="muted")
    return _html(
        Div(
            Div(H1("Coupons", cls="page-title"), P("Create Stripe coupons with a customer-facing code. Buyers type the code in the site cart or on Stripe Checkout.", cls="lede"), cls="cm-head"),
            Card(H3("New code", cls="cm-title"), form, cls="cm-card") if stripe_ready else Alert("Connect Stripe in Admin first.", cls=AlertT.warning),
            Card(H3("Existing codes", cls="cm-title"), listing, cls="cm-card"),
            cls="coupons-x",
        )
    )


def twitch_servers(guilds: list[dict]) -> Markup:
    """Member landing page: the servers where they can link a Twitch channel."""
    if guilds:
        items: Any = Grid(
            *[
                A(Card(Div(Strong(g["name"]), Span(UkIcon("chevron-right", height=16, width=16), cls="muted"), cls="tw-row"), cls="cm-card"), href=f"/twitch/{g['id']}", cls="tw-link")
                for g in guilds
            ],
            cols_sm=1, cols_md=2, cols_lg=2, cols_xl=2, gap=3,
        )
    else:
        items = P("I couldn't find a server you share with the bot. Join a server that has Meowchi Cafe, then reload.", cls="muted")
    return _html(
        Div(
            Div(H1("Twitch alerts", cls="page-title"), P("Pick a server to link your Twitch channel.", cls="lede"), cls="cm-head"),
            items,
            cls="coupons-x",
        )
    )


def _ping_label(s: dict) -> str:
    return {"none": "No mention", "everyone": "@everyone", "here": "@here", "role": s.get("role_name") or "A role"}.get(s["ping_type"], "No mention")


def twitch_panel(d: dict) -> Markup:
    """Member page (link / edit / remove your own Twitch channel) plus an admin section."""
    gid = d["guild_id"]
    action = f"/twitch/{gid}"
    csrf = Input(type="hidden", name="csrf_token", value=d["csrf_token"])
    field = lambda label, control, hint=None: Div(  # noqa: E731
        Span(label, cls="cm-label"), control, Span(hint, cls="cm-hint") if hint else None, cls="cm-field"
    )
    mine = d.get("mine")
    blocks: list[Any] = [
        Div(
            H1("Twitch alerts", cls="page-title"),
            P(f"Get a live alert in {d['guild_name']} when you go on stream.", cls="lede"),
            cls="cm-head",
        )
    ]
    if not d["configured"]:
        blocks.append(Alert("Twitch isn't connected on this bot yet. You can still link your channel; alerts start once the owner adds Twitch credentials.", cls=AlertT.warning))

    # -- member: my channel
    link_form = Form(
        csrf,
        Input(type="hidden", name="action", value="link"),
        field(
            "Twitch username or link",
            Input(name="channel", required=True, value=(mine or {}).get("login") or None, placeholder="name or https://twitch.tv/name", cls="uk-input"),
            "Your own channel only. Linking a new one replaces the old one.",
        ),
        Div(Button("Save channel" if mine else "Link channel", type="submit", cls=(ButtonT.primary, "cm-btn")), cls="cm-actions"),
        method="post", action=action, cls="cm-form",
    )
    mine_children: list[Any] = [H3("Your channel", cls="cm-title")]
    if mine:
        status = Label("Live now", cls=(LabelT.primary,)) if mine["live"] else Span("Offline", cls="muted")
        mine_children.append(
            Div(A(Strong(mine["display_name"]), href=mine["url"], target="_blank", rel="noopener"), Span(" · ", cls="muted"), status, cls="tw-row")
        )
        mine_children.append(
            Form(
                csrf,
                Input(type="hidden", name="action", value="end_update"),
                Div(
                    Div(Span("Update my alert when the stream ends", cls="cm-label"),
                        Span("On: the live post switches to a “stream ended” summary. Off: it stays as it was.", cls="cm-hint")),
                    Switch(name="end_update", value="1", checked=bool(mine["end_update"]), onchange="this.form.submit()", aria_label="Stream ended update"),
                    cls="tw-switch",
                ),
                Div(Button("Save", type="submit", cls=(ButtonT.secondary, ButtonT.sm)), cls="tw-nojs"),
                method="post", action=action, cls="cm-form",
            )
        )
    mine_children.append(link_form)
    if mine:
        mine_children.append(
            Form(csrf, Input(type="hidden", name="action", value="unlink"), Button("Remove my link", type="submit", cls=(ButtonT.destructive, ButtonT.sm)),
                 method="post", action=action, cls="cm-actions")
        )
    blocks.append(Card(*mine_children, cls="cm-card"))

    # -- admin
    if d.get("is_admin"):
        s = d["settings"]
        default_label = f"Default: #{d['default_channel']}" if d.get("default_channel") else "Default: creator integration channel (none found)"
        groups = []
        for label, chans in d["channels"]:
            groups.append(Optgroup(*[Option(f"#{name}", value=str(cid), selected=(s["channel_id"] == cid)) for cid, name in chans], label=label))
        ping_opts = [
            Option("No mention", value="none", selected=s["ping_type"] == "none"),
            Option("@everyone", value="everyone", selected=s["ping_type"] == "everyone"),
            Option("@here", value="here", selected=s["ping_type"] == "here"),
            Option("A role…", value="role", selected=s["ping_type"] == "role"),
        ]
        role_opts = [Option("Choose a role", value="")] + [Option(f"@{name}", value=str(rid), selected=s["ping_role_id"] == rid) for rid, name in d["roles"]]
        settings_form = Form(
            csrf,
            Input(type="hidden", name="action", value="settings"),
            Grid(
                field("Alert channel", Select(Option(default_label, value="", selected=not s["channel_id"]), *groups, name="channel_id", cls="uk-select")),
                field("Mention", Select(*ping_opts, name="ping_type", cls="uk-select"), "@everyone and @here need the Mention Everyone permission in the channel."),
                field("Role", Select(*role_opts, name="ping_role", cls="uk-select"), "Only used when Mention is “A role…”"),
                cols_sm=1, cols_md=3, cols_lg=3, cols_xl=3, gap=3,
            ),
            field("Alert message", Input(name="message", value=s.get("message") or None, placeholder="{ping} **{name}** is live on Twitch!", maxlength="1000", cls="uk-input"),
                  "Placeholders: {name} {title} {game} {url} {ping}. Leave empty for the default."),
            Div(
                Span(Switch(name="enabled", value="1", checked=bool(s["enabled"]), aria_label="Alerts enabled"), Span(" Alerts on", cls="cm-label"), cls="tw-inline"),
                Button("Save settings", type="submit", cls=(ButtonT.primary, "cm-btn")),
                cls="cm-actions tw-actions",
            ),
            method="post", action=action, cls="cm-form",
        )
        warn = [Alert("⚠️ " + w, cls=AlertT.warning) for w in d.get("warnings", [])]
        blocks.append(Card(H3("Server settings", cls="cm-title"), P(f"Admin · currently: {_ping_label(s)}", cls="muted"), *warn, settings_form, cls="cm-card"))
        if d["links"]:
            rows = [
                Tr(
                    Td(r["member"]),
                    Td(A(r["display_name"], href=r["url"], target="_blank", rel="noopener")),
                    Td(Label("Live", cls=(LabelT.primary,)) if r["live"] else Span("Offline", cls="muted")),
                    Td("On" if r["end_update"] else "Off"),
                    Td(Form(csrf, Input(type="hidden", name="action", value="admin_remove"), Input(type="hidden", name="user_id", value=str(r["user_id"])),
                            Button("Remove", type="submit", cls=(ButtonT.destructive, ButtonT.sm)), method="post", action=action)),
                )
                for r in d["links"]
            ]
            listing: Any = Div(Table(Thead(Tr(Th("Member"), Th("Twitch"), Th("Status"), Th("End update"), Th(""))), Tbody(*rows), cls="uk-table uk-table-divider cm-table"), cls="table-wrap")
        else:
            listing = P("Nobody has linked a channel yet.", cls="muted")
        blocks.append(Card(H3("Linked members", cls="cm-title"), listing, cls="cm-card"))
    return _html(Div(*blocks, cls="coupons-x"))


class _UI:
    """Namespace exposed to Jinja as `ui`."""

    head = staticmethod(head)
    topbar = staticmethod(topbar)
    mobile_nav = staticmethod(mobile_nav)
    sidebar = staticmethod(sidebar)
    flash = staticmethod(flash)
    upgrade_banner = staticmethod(upgrade_banner)
    footer = staticmethod(footer)
    active_label = staticmethod(active_label)
    landing = staticmethod(landing)
    page_head = staticmethod(page_head)
    stat = staticmethod(stat)
    cat_icon = staticmethod(cat_icon)
    pricing = staticmethod(pricing)
    coupon_manager = staticmethod(coupon_manager)
    twitch_servers = staticmethod(twitch_servers)
    twitch_panel = staticmethod(twitch_panel)


def install(env: Any) -> None:
    """Make the FastHTML/MonsterUI shell available to every Jinja template."""
    env.globals["ui"] = _UI
