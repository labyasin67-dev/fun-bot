export function smtpConfigured(): boolean {
  return Boolean(process.env.SMTP_HOST && process.env.SMTP_USER && process.env.SMTP_PASS)
}

export function contactRecipient(): string | null {
  return process.env.SMTP_FROM || process.env.SMTP_USER || null
}

export const CONTACT_TOPIC_LABELS: Record<string, string> = {
  general: "General question",
  billing: "Billing or Premium",
  support: "Technical support",
  abuse: "Report abuse",
  other: "Other",
}

export function buildSubscribedEmail(opts: { to: string; guildName: string; plan: string }): { to: string; subject: string; text: string } {
  return {
    to: opts.to,
    subject: `Meowchi Premium — ${opts.guildName}`,
    text: `Your server ${opts.guildName} is now subscribed to Meowchi Premium (${opts.plan}). Thank you!`,
  }
}

export function buildContactEmail(opts: { fromName: string; fromEmail: string; topic: string; message: string }): { to: string | null; subject: string; text: string } {
  return {
    to: contactRecipient(),
    subject: `Contact: ${opts.topic}`,
    text: `From: ${opts.fromName} <${opts.fromEmail}>\nTopic: ${opts.topic}\n\n${opts.message}`,
  }
}

export async function sendSubscribedEmail(opts: { to: string; guildName: string; plan: string }): Promise<boolean> {
  if (!smtpConfigured()) return false
  console.log(`Email: subscribed ${opts.to} for ${opts.guildName} (${opts.plan})`)
  return true
}

export async function sendContactEmail(opts: { fromName: string; fromEmail: string; topic: string; message: string }): Promise<boolean> {
  if (!smtpConfigured()) return false
  console.log(`Email: contact from ${opts.fromName} <${opts.fromEmail}> topic=${opts.topic}`)
  return true
}
