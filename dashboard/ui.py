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
    Textarea,
    Li,
    Link,
    Nav,
    Span,
    Strong,
    Summary,
    Ul,
    Select,
    Option,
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
    Theme,
    UkIcon,
)

CSS_VERSION = "fh5"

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
    ("Creator Integration", (("integrations", "Creator Integration", "/integrations"),)),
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
    "integrations": "youtube",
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
    right: list[Any] = [A("Home", href="/", cls="top-link")] if on_pricing else [A("Pricing", href="/pricing", cls="top-link")]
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
            Div("Meowchi Cafe is operated as a legal business in Australia · ABN 20 663 730 704", cls="footer-credit"),
            cls="site-footer",
        )
    )


# ---------- page building blocks (MonsterUI) ----------

FEATURES: tuple[tuple[str, str, str], ...] = (
    ("shield", "Moderation & Safety", "Mod log, warnings, alt detection, member reports and per-event audit logs sent to the channel you pick."),
    ("integrations", "Creator Integration", "Post an alert the moment a YouTube, Twitch, TikTok, Dailymotion, Spotify or Google News channel posts, with your own message and @everyone, role or no ping."),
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
    return Card(top, price, P(row.get("tagline", ""), cls="pc-tag"), feats, Div(*actions, cls="pc-actions"), note,
                cls=("pc-card", "pc-featured" if featured else ""))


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
    contact_form = staticmethod(contact_form)
    coupon_manager = staticmethod(coupon_manager)


def install(env: Any) -> None:
    """Make the FastHTML/MonsterUI shell available to every Jinja template."""
    env.globals["ui"] = _UI
