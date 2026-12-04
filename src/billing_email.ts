export function smtpConfigured(): boolean {
  return Boolean(process.env.SMTP_HOST && process.env.SMTP_USER && process.env.SMTP_PASS)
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
