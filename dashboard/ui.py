"""Site shell (head, top bar, navigation, alerts, footer) built with FastHTML + MonsterUI.

FastHTML's FT components and MonsterUI (FrankenUI + Tailwind) render the layout
pieces to HTML, which the existing Jinja templates drop in. The FastAPI routes,
forms and page content stay exactly as they were; only the look changes.
"""

from __future__ import annotations

from typing import Any

import random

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
    Textarea,
    Li,
    Link,
    Nav,
    Span,
    Strong,
    Style,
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

# (group, [(active key, label, path under /servers/{id})])
NAV_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    ("Overview", (("overview", "Overview", ""),)),
    ("Moderation & Safety", (
        ("moderation", "Moderation", "/moderation"),
        ("alts", "Alt detection", "/alts"),
        ("reports", "Reports", "/reports"),
        ("tickets", "Tickets", "/tickets"),
        ("auditlogs", "Audit Logs", "/auditlogs"),
    )),
    ("Roles", (("customroles", "Custom Roles", "/customroles"), ("selfroles", "Self roles", "/selfroles"))),
    ("Community", (
        ("levels", "Levels", "/levels"),
        ("welcome", "Messages", "/welcome"),
        ("games", "Games", "/games"),
        ("channels", "Channels", "/channels"),
    )),
    ("Creator Integration", (("megaphone", "Creator Integration", "/integrations"),)),
    ("Premium & Billing", (("billing", "Billing", "/billing"),)),
)


NAV_ICONS = {
    "overview": "layout-dashboard",
    "moderation": "shield",
    "alts": "user-search",
    "reports": "flag",
    "tickets": "ticket",
    "auditlogs": "scroll-text",
    "customroles": "palette",
    "selfroles": "mouse-pointer-click",
    "levels": "trophy",
    "welcome": "message-square",
    "games": "gamepad-2",
    "channels": "hash",
    "youtube": "youtube",
    "integrations": "youtube",
    "twitch": "twitch",
    "billing": "credit-card",
    "admin": "settings",
    "servers": "arrow-left",
}


def _icon(key: str, size: int = 16) -> Any:
    return UkIcon(NAV_ICONS.get(key, "circle"), height=size, width=size, cls="nav-icon")


def _html(*parts: Any) -> Markup:
    return Markup("".join(to_xml(p) for p in parts if p is not None))


def _star_shadows(count: int, seed: int, width: int, height: int, color: str) -> str:
    """Deterministic box-shadow star field, duplicated vertically so the drift loop is seamless."""
    rng = random.Random(seed)
    spots = [(rng.randint(0, width), rng.randint(0, height)) for _ in range(count)]
    parts = [f"{x}px {y}px 0 {color}" for x, y in spots]
    parts += [f"{x}px {y + height}px 0 {color}" for x, y in spots]
    return ",".join(parts)


_SPACE_SHIFT = 900

_SPACE_CSS = f"""
.space-bg{{position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden}}
.space-bg::before{{content:"";position:absolute;inset:-20%;background:radial-gradient(600px 420px at 50% 0%,rgba(56,189,248,.14),transparent 62%),radial-gradient(520px 400px at 90% 85%,rgba(37,99,170,.10),transparent 70%);animation:space-glow 28s ease-in-out infinite alternate;will-change:transform}}
.space-star{{position:absolute;top:0;left:0;border-radius:50%;background:transparent;will-change:transform,opacity}}
.space-star-a{{width:1px;height:1px;box-shadow:{_star_shadows(90, 1, 1600, _SPACE_SHIFT, "rgba(226,240,255,.85)")};animation:space-drift 140s linear infinite}}
.space-star-b{{width:2px;height:2px;box-shadow:{_star_shadows(44, 2, 1600, _SPACE_SHIFT, "rgba(125,211,252,.7)")};animation:space-drift 95s linear infinite,space-twinkle 7s ease-in-out infinite}}
.space-star-c{{width:3px;height:3px;box-shadow:{_star_shadows(18, 3, 1600, _SPACE_SHIFT, "rgba(186,230,253,.5)")};animation:space-drift 170s linear infinite}}
@keyframes space-drift{{from{{transform:translate3d(0,0,0)}}to{{transform:translate3d(0,-{_SPACE_SHIFT}px,0)}}}}
@keyframes space-twinkle{{0%,100%{{opacity:.55}}50%{{opacity:1}}}}
@keyframes space-glow{{from{{transform:translate3d(-2%,0,0) scale(1)}}to{{transform:translate3d(2%,3%,0) scale(1.06)}}}}
@media (prefers-reduced-motion:reduce){{.space-bg::before,.space-star{{animation:none!important}}}}
"""


def space_bg() -> Markup:
    """Animated starfield (FastHTML Style + layers). Drifts on its own; no canvas or JS."""
    return _html(
        Style(_SPACE_CSS),
        Div(
            Div(cls="space-star space-star-a"),
            Div(cls="space-star space-star-b"),
            Div(cls="space-star space-star-c"),
            cls="space-bg",
            aria_hidden="true",
        ),
    )


def head() -> Markup:
    """MonsterUI theme headers (FrankenUI CSS/JS, Tailwind, icons) plus the site stylesheet.

    The stylesheet URL is content-hashed (see dashboard.static_assets), so
    it matches the preload in base.html exactly — same URL, one download —
    and can be cached forever.
    """
    from dashboard.static_assets import static_url

    hdrs = Theme.blue.headers(mode="dark", daisy=False, radii="uk-radii-md", shadows="uk-shadows-sm", font="uk-font-sm")
    return _html(*hdrs, Link(rel="stylesheet", href=static_url("site.css")))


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


def _user_chip(user: dict, avatar_url: str | None) -> Any:
    chip: list[Any] = []
    if avatar_url:
        chip.append(Img(src=avatar_url, alt=""))
    chip.append(Span(user.get("username", "")))
    return Span(*chip, cls="user-chip")


def _logout_form(csrf_token: str) -> Any:
    return Form(
        Input(type="hidden", name="csrf_token", value=csrf_token),
        Button("Log out", type="submit", cls=(ButtonT.secondary, ButtonT.sm)),
        method="post",
        action="/logout",
        cls="logout-form",
    )


def _admin_menu() -> Any:
    return Details(
        Summary(Span("Admin"), UkIcon("chevron-down", height=14, width=14, cls="top-admin-chev"), cls="top-admin-sum"),
        Nav(
            A("Admin", href="/admin", cls="top-drop-link"),
            A("Admin settings", href="/admin-settings", cls="top-drop-link"),
            A("Coupons", href="/admin/coupons", cls="top-drop-link"),
            cls="top-drop",
            aria_label="Admin",
        ),
        cls="top-admin",
    )


def topbar(user: dict | None = None, guild: Any = None, is_admin: bool = False, avatar_url: str | None = None, csrf_token: str = "", on_pricing: bool = False) -> Markup:
    brand = A(
        Span(UkIcon("coffee", height=17, width=17), cls="brand-mark"),
        Span("Meowchi Cafe"),
        cls="brand",
        href="/servers" if user else "/",
    )
    left: list[Any] = [brand]
    if guild is not None:
        left += [Span("/", cls="crumb-sep"), Strong(guild.name, cls="crumb-guild")]
    # On /pricing the Pricing link would just reload the same page, so it
    # becomes Home instead ("/" sends logged-in users to /servers).
    home_or_pricing = A("Home", href="/", cls="top-link") if on_pricing else A("Pricing", href="/pricing", cls="top-link")
    contact = A("Contact", href="/contact", cls="top-link")

    desk: list[Any] = [home_or_pricing, contact]
    if is_admin:
        desk.append(_admin_menu())
    if user:
        desk.append(_user_chip(user, avatar_url))
        desk.append(_logout_form(csrf_token))

    # Same destinations, stacked in a slide-down panel on small screens.
    sheet: list[Any] = [
        A("Home" if on_pricing else "Pricing", href="/" if on_pricing else "/pricing", cls="top-sheet-link"),
        A("Contact", href="/contact", cls="top-sheet-link"),
    ]
    if is_admin:
        sheet += [
            A("Admin", href="/admin", cls="top-sheet-link"),
            A("Admin settings", href="/admin-settings", cls="top-sheet-link"),
            A("Coupons", href="/admin/coupons", cls="top-sheet-link"),
        ]
    if user:
        sheet.append(_user_chip(user, avatar_url))
        sheet.append(_logout_form(csrf_token))

    menu = Details(
        Summary(
            UkIcon("menu", height=20, width=20),
            Span("Menu", cls="sr-only"),
            cls="top-burger",
            aria_label="Menu",
        ),
        Nav(*sheet, cls="top-sheet", aria_label="Site"),
        cls="top-menu",
        id="site-menu",
    )
    return _html(
        Header(
            Div(*left, cls="topbar-left"),
            Div(Div(*desk, cls="topbar-desk"), menu, cls="topbar-right"),
            cls="topbar",
        )
    )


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
            Div(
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
                Div(
                    Div("Meowchi Cafe is operated as a legal business in Australia · ABN 20 663 730 704", cls="footer-credit"),
                    Div(UkIcon("lock", height=12, width=12, cls="footer-ssl-icon"), Span("Secured with SSL"), cls="footer-ssl"),
                    cls="footer-meta",
                ),
                cls="footer-inner",
            ),
            cls="site-footer",
        )
    )


# ---------- page building blocks (MonsterUI) ----------

FEATURES: tuple[tuple[str, str, str], ...] = (
    ("shield", "Moderation & Safety", "Mod log, warnings, alt detection, member reports and per-event audit logs sent to the channel you pick."),
    ("megaphone", "Creator Integration", "Post an alert the moment a YouTube, TikTok, Dailymotion, Spotify or Google News channel posts, with your own message and @everyone, role or no ping. Members can also link their own Twitch channel for live alerts."),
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
        Div(
            Span(UkIcon(icon, height=18, width=18), cls="feat-icon"),
            H3(title, cls="feat-title"),
            P(text, cls="feat-text"),
            cls="uk-card feat-card",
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
            note = P(
                Strong(f"{trial_days} days free"), f", then ${row['price_dollars']} AUD {unit}. ",
                "Cancel before it ends and you ", Strong("pay nothing"), ".",
                cls="pc-note",
            )
        else:
            actions.append(A("Buy Lifetime", href=_plan_href(key, logged_in), cls=(ButtonT.primary, "uk-btn", "pc-btn")))
            note = P(Strong("One payment"), ". ", Strong("No trial"), ", ", Strong("no renewal"), ".", cls="pc-note")
    else:
        actions = [Button("Payments not connected yet", disabled=True, cls=(ButtonT.secondary, "pc-btn"))]
        note = None
    return Div(top, price, P(row.get("tagline", ""), cls="pc-tag"), feats, Div(*actions, cls="pc-actions"), note,
               cls=("uk-card", "pc-card", "pc-featured" if featured else ""))


def _rich_text(text: str, bold_phrases: tuple[str, ...]) -> list[Any]:
    """Split plain text into [str, Strong(...), str, ...], bolding each phrase once per split.

    Longest phrases first, so e.g. "7-day cancellation policy" wins over "7 days".
    The source text stays the single source of truth; only the emphasis is added here.
    """
    parts: list[Any] = [text]
    for phrase in sorted(bold_phrases, key=len, reverse=True):
        if not phrase:
            continue
        nxt: list[Any] = []
        for part in parts:
            if isinstance(part, str) and phrase in part:
                before, _, after = part.partition(phrase)
                if before:
                    nxt.append(before)
                nxt.append(Strong(phrase))
                if after:
                    nxt.append(after)
            else:
                nxt.append(part)
        parts = nxt
    return parts


def _faq_item(question: str, *answer: Any) -> Any:
    """One stacked, collapsed-by-default Q&A box. Native <details> = no JS, keyboard friendly."""
    return Details(
        Summary(
            Span(question, cls="pc-faq-q"),
            UkIcon("chevron-down", height=16, width=16, cls="pc-faq-chev"),
            cls="pc-faq-summary",
        ),
        Div(*answer, cls="pc-faq-a"),
        cls="pc-faq-item",
    )


CONTACT_TOPICS: tuple[tuple[str, str], ...] = (
    ("free_trial", "Free trial"),
    ("payments", "Payments"),
    ("cancellation", "Cancellation"),
    ("other", "Something else"),
)


def contact_form(csrf_token: str = "", next_url: str = "/contact", contact_ready: bool = True) -> Any:
    """Contact Us email submission form. POSTs to /contact (see dashboard/routes.py).

    The visitor's email is the reply-to, so the owner can answer them directly.
    When email delivery is not configured on this instance the button is
    disabled instead of silently swallowing the message.
    """
    return Div(
        Div("Still have a question? Contact us", cls="pc-contact-title"),
        P(
            "Tell us what you need help with and we will reply to the email you enter. ",
            Strong("Do not include passwords, payment card details, or Discord tokens."),
            cls="pc-contact-lede",
        ),
        Form(
            Input(type="hidden", name="csrf_token", value=csrf_token),
            Input(type="hidden", name="next", value=next_url),
            # Honeypot: real users leave this blank; bots usually fill it.
            Input(type="text", name="company", value="", tabindex="-1", autocomplete="off", aria_hidden="true", cls="pc-honeypot"),
            Div(
                Div(
                    Span("Your name", cls="pc-label"),
                    Input(name="name", type="text", maxlength="80", placeholder="Your name (optional)", autocomplete="name", cls="pc-input"),
                    cls="pc-field",
                ),
                Div(
                    Span("Your email", cls="pc-label"),
                    Input(name="email", type="email", required=True, maxlength="254", placeholder="you@example.com", autocomplete="email", cls="pc-input"),
                    cls="pc-field",
                ),
                cls="pc-contact-row",
            ),
            Div(
                Span("Topic", cls="pc-label"),
                Select(*[Option(label, value=value) for value, label in CONTACT_TOPICS], name="topic", cls="pc-input pc-select"),
                cls="pc-field",
            ),
            Div(
                Span("Message", cls="pc-label"),
                Textarea("", name="message", required=True, maxlength="2000", rows="4",
                         placeholder="What do you need help with? Include your server name or server ID if it is about a subscription.",
                         cls="pc-input pc-textarea"),
                cls="pc-field",
            ),
            Div(
                Button("Send message", type="submit", cls=(ButtonT.primary, "uk-btn", "pc-btn", "pc-contact-btn"), disabled=not contact_ready),
                cls="pc-contact-actions",
            ),
            P(
                "Email delivery is not configured on this instance yet, so this form cannot send right now."
                if not contact_ready else
                "Sending goes to the site owner.",
                cls="pc-contact-note",
            ),
            method="post",
            action="/contact",
            cls="pc-contact-form",
        ),
        cls="pc-contact",
        id="contact",
    )


def pricing(plans: dict, payments_ready: bool = True, trial_days: int = 7, cancellation_policy: str = "", logged_in: bool = False, csrf_token: str = "", contact_ready: bool = True) -> Markup:
    """Public pricing page: three plans, collapsed Q&A, contact form. FastHTML + MonsterUI only."""
    order = [k for k in ("monthly", "yearly", "lifetime") if k in plans]
    head_ = Section(
        Label("Meowchi Cafe Premium", cls=(LabelT.primary, "hero-badge")),
        H1("Pricings", cls="pc-title"),
        cls="pc-head",
    )
    cards = Grid(
        *[_plan_card(plans[k], featured=(k == "yearly"), payments_ready=payments_ready, trial_days=trial_days, logged_in=logged_in) for k in order],
        cols_sm=1, cols_md=3, cols_lg=3, cols_xl=3, gap=4, cls="pc-grid",
    )
    faq = Section(
        Div(
            Div("Questions & answers", cls="pc-faq-title"),
            P("Tap a question to open it. Tap it again to close it.", cls="pc-faq-lede"),
            cls="pc-faq-head",
        ),
        Div(
            _faq_item(
                "How does the free trial work?",
                P(
                    "Monthly and Yearly include ", Strong(f"{trial_days} days free"),
                    ". Your card is ", Strong("not charged"), " until the trial ends. "
                    "If you cancel before it ends, you ", Strong("pay nothing"), ".",
                ),
                P(
                    Strong("Lifetime"), " has ", Strong("no trial"),
                    " — it is a one-time payment, so there is nothing to try free.",
                ),
            ),
            _faq_item(
                "How do payments work?",
                P(
                    "Payments are handled securely by ", Strong("Stripe"),
                    ". Prices are in ", Strong("Australian dollars (AUD)"), ".",
                ),
                P(
                    "One plan covers ", Strong("one Discord server"),
                    ". You can enter a coupon code in the site cart before checkout, "
                    "or type a ", Strong("Stripe promo code"), " on Stripe's checkout page.",
                ),
            ),
            _faq_item(
                "How do I cancel? Will I get a refund?",
                P(*_rich_text(cancellation_policy, (
                    "7-day cancellation policy",
                    "current billing period is not refunded",
                    "Australian Consumer Law",
                    "future charges stop",
                    "full refund",
                    "Billing page",
                    "Contact page",
                    "7 days",
                ))),
                P(
                    Strong("Lifetime"), " never renews, so there is ",
                    Strong("nothing to cancel"), " and no further charges.",
                ),
            ),
            cls="pc-faq-list",
        ),
        contact_form(csrf_token=csrf_token, next_url="/pricing#contact", contact_ready=contact_ready),
        cls="pc-faq",
        id="qa",
    )
    notice = None if payments_ready else P("Payments are not connected on this instance yet.", cls="pc-note")
    return _html(Div(head_, cards, notice, faq, cls="pricing-x"))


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


def creator_menu(guild_id: int, active: str, show_youtube: bool = True) -> Markup:
    """Section menu on the Creator Integration page: YouTube alerts / Twitch alerts."""
    base = f"/servers/{guild_id}/integrations"
    items = []
    if show_youtube:
        items.append(Li(A(UkIcon("youtube", height=16, width=16, cls="nav-icon"), Span("YouTube alerts"), href=base), cls="uk-active" if active == "youtube" else ""))
    items.append(Li(A(UkIcon("twitch", height=16, width=16, cls="nav-icon"), Span("Twitch alerts"), href=base + "?tab=twitch"), cls="uk-active" if active == "twitch" else ""))
    return _html(
        Div(
            Details(
                Summary(
                    Span("Menu", cls="mnav-label"),
                    Span("Twitch alerts" if active == "twitch" else "YouTube alerts", cls="mnav-current"),
                    UkIcon("chevron-down", height=16, width=16, cls="mnav-chev"),
                ),
                Nav(NavContainer(*items, cls=(NavT.secondary, "site-nav")), cls="mnav-body", aria_label="Creator Integration sections"),
                cls="mnav",
            ),
            cls="cr-menu",
        )
    )


def _ping_label(s: dict) -> str:
    return {"none": "No mention", "everyone": "@everyone", "here": "@here", "role": s.get("role_name") or "A role"}.get(s["ping_type"], "No mention")


def twitch_panel(d: dict) -> Markup:
    """Member page (link / edit / remove your own Twitch channel) plus an admin section."""
    gid = d["guild_id"]
    action = f"/servers/{gid}/twitch"
    csrf = Input(type="hidden", name="csrf_token", value=d["csrf_token"])
    field = lambda label, control, hint=None: Div(  # noqa: E731
        Span(label, cls="cm-label"), control, Span(hint, cls="cm-hint") if hint else None, cls="cm-field"
    )
    mine = d.get("mine")
    blocks: list[Any] = [P(f"Get a live alert in {d['guild_name']} when you go on stream. Link your own Twitch channel by username or link.", cls="lede")]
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
    blocks.append(Card(*mine_children, cls="card cm-card"))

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
        blocks.append(Card(H3("Server settings", cls="cm-title"), P(f"Admin · currently: {_ping_label(s)}", cls="muted"), *warn, settings_form, cls="card cm-card"))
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
        blocks.append(Card(H3("Linked members", cls="cm-title"), listing, cls="card cm-card"))
    return _html(Div(*blocks, cls="coupons-x"))


def server_picker(servers: list[dict] | None = None) -> Markup:
    """Jump-to-server dropdown on /servers. Only lists servers the bot is already in."""
    rows = [s for s in (servers or []) if s.get("present")]
    if not rows:
        return Markup("")
    opts = [Option("Choose a server", value="", selected=True)]
    opts += [Option(str(s.get("name") or s["id"]), value=f"/servers/{s['id']}") for s in rows]
    return _html(
        Div(
            Div("Jump to a server", cls="sp-label"),
            Select(*opts, id="server-picker", name="server", cls=("uk-select", "sp-select"),
                   onchange="if(this.value){window.location=this.value}"),
            cls="server-picker",
        )
    )


class _UI:
    """Namespace exposed to Jinja as `ui`."""

    head = staticmethod(head)
    space_bg = staticmethod(space_bg)
    topbar = staticmethod(topbar)
    server_picker = staticmethod(server_picker)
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
    contact_form = staticmethod(contact_form)
    coupon_manager = staticmethod(coupon_manager)
    creator_menu = staticmethod(creator_menu)
    twitch_panel = staticmethod(twitch_panel)


def install(env: Any) -> None:
    """Make the FastHTML/MonsterUI shell available to every Jinja template."""
    from dashboard.static_assets import static_url

    env.globals["ui"] = _UI
    env.globals["static_url"] = static_url
