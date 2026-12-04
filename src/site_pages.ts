const CONTACT_KEY = "contact"
const TERMS_KEY = "terms"
const PRIVACY_KEY = "privacy"

const DEFAULT_CONTACT = `# Contact Us

Last updated: 26 November 2026

Meowchi Cafe and this website are operated by Whiskey/WarRaven.

Please do not send passwords, payment card details, or Discord tokens in a message.`

const DEFAULT_TERMS = `# Terms & Conditions

Last updated: 26 November 2026

By using Meowchi Bot, you agree to these terms.`

const DEFAULT_PRIVACY = `# Privacy Policy

Last updated: 26 November 2026

This Privacy Policy explains how we handle information when you use Meowchi Bot.`

export const DEFAULTS: Record<string, string> = {
  [CONTACT_KEY]: DEFAULT_CONTACT,
  [TERMS_KEY]: DEFAULT_TERMS,
  [PRIVACY_KEY]: DEFAULT_PRIVACY,
}

export function loadDefaultPage(key: string): string {
  return DEFAULTS[key] || ""
}

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] || c))
}
