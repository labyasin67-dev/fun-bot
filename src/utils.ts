import { ColorResolvable, EmbedBuilder } from "discord.js"

export const COLOR = 0x5865F2
export const SUCCESS = 0x57F287
export const DANGER = 0xED4245
export const WARNING = 0xFEE75C
export const NO_MENTIONS = { users: [], roles: [], everyone: false, replied_user: false }

export const CREDIT = "Meowchi Cafe"

export function levelFromXp(xp: number): number {
  let level = 0
  while (true) {
    const needed = 5 * (level ** 2) + 50 * level + 100
    if (xp < needed) break
    level++
  }
  return level
}

export function xpForLevel(level: number): number {
  return 5 * (level ** 2) + 50 * level + 100
}

export function levelProgress(xp: number): { current: number; needed: number; progress: number } {
  const level = levelFromXp(xp)
  const start = xpForLevel(level)
  const end = xpForLevel(level + 1)
  return { current: xp - start, needed: end - start, progress: (xp - start) / (end - start) }
}

export function progressBar(current: number, needed: number, width = 20): string {
  const filled = Math.floor((current / needed) * width)
  const empty = width - filled
  return "█".repeat(filled) + "░".repeat(empty)
}

export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = Math.floor(seconds % 60)
  if (h > 0) return `${h}h ${m}m ${s}s`
  if (m > 0) return `${m}m ${s}s`
  return `${s}s`
}

export function parseUserId(raw: string): number | null {
  const m = raw.match(/<@!?(\d{15,25})>/)
  if (m) return Number(m[1])
  if (/^\d{15,25}$/.test(raw)) return Number(raw)
  return null
}

export function resolveMember(guild: any, raw: string): any | null {
  const id = parseUserId(raw)
  if (id) {
    const m = guild.members.cache.get(id)
    if (m) return m
  }
  return guild.members.cache.find((m: any) => m.user.username.toLowerCase() === raw.toLowerCase() || m.displayName.toLowerCase() === raw.toLowerCase()) ?? null
}

export class V2Card {
  title: string | null = null
  description: string | null = null
  color: number | null = null
  footer: { text: string } | null = null
  timestamp: Date | null = null
  thumbnail: { url: string } | null = null
  fields: Array<{ name: string; value: string; inline?: boolean }> = []
  author: { name: string; icon_url?: string } | null = null
  image: { url: string } | null = null

  setFooter(text: string): this {
    this.footer = { text }
    return this
  }

  addField(name: string, value: string, inline = false): this {
    this.fields.push({ name, value, inline })
    return this
  }

  setThumbnail(url: string): this {
    this.thumbnail = { url }
    return this
  }

  setImage(url: string): this {
    this.image = { url }
    return this
  }

  setAuthor(name: string, icon_url?: string): this {
    this.author = { name, ...(icon_url ? { icon_url } : {}) }
    return this
  }

  toEmbed(): EmbedBuilder {
    const embed = new EmbedBuilder()
    if (this.title) embed.setTitle(this.title)
    if (this.description) embed.setDescription(this.description)
    if (this.color !== null) embed.setColor(this.color)
    if (this.footer) embed.setFooter({ text: this.footer.text })
    if (this.timestamp) embed.setTimestamp(this.timestamp)
    if (this.thumbnail) embed.setThumbnail(this.thumbnail.url)
    if (this.image) embed.setImage(this.image.url)
    if (this.author) embed.setAuthor({ name: this.author.name, iconURL: this.author.icon_url })
    for (const f of this.fields) embed.addFields({ name: f.name, value: f.value, inline: f.inline })
    return embed
  }

  toLayout(): any {
    return { embeds: [this.toEmbed()] }
  }

  copy(): V2Card {
    const c = new V2Card()
    c.title = this.title
    c.description = this.description
    c.color = this.color
    c.footer = this.footer ? { text: this.footer.text } : null
    c.timestamp = this.timestamp ? new Date(this.timestamp) : null
    c.thumbnail = this.thumbnail ? { url: this.thumbnail.url } : null
    c.image = this.image ? { url: this.image.url } : null
    c.fields = [...this.fields]
    c.author = this.author ? { name: this.author.name, icon_url: this.author.icon_url } : null
    return c
  }
}

export function embed(title: string, description: string | null, opts?: { color?: number; footer?: string }): V2Card {
  const card = new V2Card()
  card.title = title
  card.description = description
  if (opts?.color !== undefined) card.color = opts.color
  if (opts?.footer) card.setFooter(opts.footer)
  return card
}

export function textLayout(text: string): V2Card {
  return embed("", text, { color: COLOR })
}

export function makeEmbed(title: string, description: string | null, opts?: { color?: number; footer?: string }): V2Card {
  return embed(title, description, opts)
}

export function tighten_v2_text(text: string | null): string {
  if (!text) return ""
  return text
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}
