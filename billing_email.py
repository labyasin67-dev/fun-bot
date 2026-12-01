""""You're subscribed" email, sent after a successful checkout.

Stripe already emails a receipt for every Checkout payment. This is the
*extra* confirmation from us ("you're subscribed, here's what happens next").
It only sends when SMTP is configured on the host::

    SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD,
    SMTP_FROM (defaults to SMTP_USER), SMTP_USE_TLS (default "1")

When SMTP is not configured this is a no-op (returns False) -- checkout never
fails because email is missing. The webhook calls it best-effort in a thread.
"""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

from premium import ABN, BUSINESS_DISCLOSURE, CANCELLATION_POLICY, TRIAL_DAYS

log = logging.getLogger("socialize")


def smtp_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_USER", "").strip())


def build_subscribed_email(*, to_email: str, plan: str, guild_id: int | None, trial: bool = False) -> EmailMessage:
    plan_label = (plan or "Premium").title()
    subject = f"You are subscribed - Meowchi Cafe Premium ({plan_label})"
    trial_line = (
        f"\nYour {TRIAL_DAYS}-day free trial is running. You will not be charged until it ends.\n"
        if trial else "\n"
    )
    server_line = f" for server ID {guild_id}" if guild_id else ""
    body = (
        f"Hi there,\n\n"
        f"Thanks for subscribing to Meowchi Cafe Premium ({plan_label}){server_line}.\n"
        f"Premium is now active on your server - unlocks Premium commands, the dashboard, "
        f"alt detection, audit logs and reports.\n"
        f"{trial_line}"
        f"Manage or cancel anytime from your server's Billing page in the dashboard.\n\n"
        f"{CANCELLATION_POLICY}\n\n"
        f"{BUSINESS_DISCLOSURE}\n"
        f"ABN: {ABN}\n"
    )
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USER", "").strip()
    msg["To"] = to_email
    msg.set_content(body)
    return msg


def send_subscribed_email(*, to_email: str, plan: str, guild_id: int | None = None, trial: bool = False) -> bool:
    """Send the subscribed email. Returns True if sent, False otherwise (never raises)."""
    if not to_email or not smtp_configured():
        return False
    try:
        msg = build_subscribed_email(to_email=to_email, plan=plan, guild_id=guild_id, trial=trial)
        host = os.getenv("SMTP_HOST", "").strip()
        port = int(os.getenv("SMTP_PORT", "587") or 587)
        use_tls = os.getenv("SMTP_USE_TLS", "1").strip() not in {"0", "false", "no"}
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            if use_tls:
                smtp.starttls()
            smtp.login(os.getenv("SMTP_USER", "").strip(), os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(msg)
        return True
    except Exception:
        log.exception("Could not send subscribed email to %s", to_email)
        return False
