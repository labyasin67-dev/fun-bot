import { EmbedBuilder } from "discord.js"

export const COLOR = 0x7B5CFA
export const SUCCESS = 0x3BA55D
export const DANGER = 0xED4245
export const WARNING = 0xFEE75C
export const CREDIT = "Made by Whiskey/WarRaven"

export const SAFE_MENTIONS = { everyone: false, roles: [], users: true, repliedUser: false }
export const NO_MENTIONS = { everyone: false, roles: [], users: [], repliedUser: false }

export function tighten_v2_text(text: string | null): string {
  if (text === null || text === undefined) return ""
  let s = String(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n")
  const lines = s.split("\n")
  const out: string[] = []
  for (const raw of lines) {
    const line = raw.trim().replace(/[ \t]{2,}/g, " ")
    if (!line) continue
    out.push(line)
  }
  return out.join("\n")
}

export function levelFromXp(xp: number): number {
  let level = 0
  let remaining = xp
  while (remaining >= xpToNext(level)) {
    remaining -= xpToNext(level)
    level++
  }
  return level
}

export function xpToNext(level: number): number {
  return 5 * level * level + 50 * level + 100
}

export function xpForLevel(level: number): number {
  let total = 0
  for (let n = 0; n < level; n++) total += xpToNext(n)
  return total
}

export function levelProgress(xp: number): { level: number; into: number; needed: number; total: number } {
  const level = levelFromXp(xp)
  const into = xp - xpForLevel(level)
  const needed = xpToNext(level)
  return { level, into, needed, total: xp }
}

export function formatDuration(seconds: number): string {
  seconds = Math.max(0, Math.floor(seconds))
  const h = Math.floor(seconds / 3600)
  const rem = seconds % 3600
  const m = Math.floor(rem / 60)
  const s = rem % 60
  const parts: string[] = []
  if (h) parts.push(`${h}h`)
  if (m || h) parts.push(`${m}m`)
  parts.push(`${s}s`)
  if (h >= 24) {
    const d = Math.floor(h / 24)
    const h2 = h % 24
    return `${d}d ${h2}h ${m}m`
  }
  return parts.join(" ")
}

export function progressBar(current: number, maximum: number, size = 10): string {
  let filled: number
  if (maximum <= 0) filled = size
  else filled = Math.max(0, Math.min(size, Math.round(size * current / maximum)))
  return "█".repeat(filled) + "░".repeat(Math.max(0, size - filled))
}

export function parseUserId(raw: string): number | null {
  const text = (raw || "").trim()
  const m = text.match(/^(?:<@!?(\d{15,20})>|(\d{15,20}))$/)
  if (!m) return null
  return Number(m[1] || m[2])
}

export function resolveMember(guild: any, raw: string): any | null {
  const text = (raw || "").trim()
  if (!text) return null
  const userId = parseUserId(text)
  if (userId !== null) {
    return guild.members.cache.get(userId) ?? null
  }
  const needle = text.replace(/^@/, "").toLowerCase()
  const exact: any[] = []
  const partial: any[] = []
  for (const member of guild.members.cache.values()) {
    const names = new Set([
      member.user.username.toLowerCase(),
      member.displayName.toLowerCase(),
      member.user.tag.toLowerCase(),
    ])
    const globalName = member.user.globalName
    if (globalName) names.add(globalName.toLowerCase())
    if (names.has(needle)) exact.push(member)
    else if ([...names].some((n) => n.startsWith(needle))) partial.push(member)
  }
  if (exact.length === 1) return exact[0]
  if (!exact.length && partial.length === 1) return partial[0]
  return null
}

export class _Field {
  name: string
  value: string
  inline: boolean
  constructor(name: string, value: string, inline = false) {
    this.name = name
    this.value = value
    this.inline = inline
  }
}

export class _Footer {
  text: string | null = null
  iconUrl: string | null = null
  constructor(text?: string | null, iconUrl?: string | null) {
    this.text = text ?? null
    this.iconUrl = iconUrl ?? null
  }
}

export class _Media {
  url: string | null = null
  constructor(url?: string | null) {
    this.url = url ?? null
  }
}

export class V2Card {
  title: string | null = null
  description: string | null = null
  color: number | null = null
  footer: _Footer = new _Footer()
  thumbnail: _Media = new _Media()
  image: _Media = new _Media()
  fields: _Field[] = []
  authorName: string | null = null
  authorIconUrl: string | null = null
  authorUrl: string | null = null
  url: string | null = null

  constructor(title?: string | null, description?: string | null, opts?: { color?: number | null; footer?: string | null; url?: string | null }) {
    this.title = title ?? null
    this.description = description ?? null
    this.color = opts?.color ?? null
    this.footer = new _Footer(opts?.footer ?? null)
    this.url = opts?.url ?? null
  }

  setFooter(text: string | null, iconUrl?: string | null): this {
    this.footer = new _Footer(text, iconUrl ?? null)
    return this
  }

  setThumbnail(url: string | null): this {
    this.thumbnail = new _Media(url)
    return this
  }

  setImage(url: string | null): this {
    this.image = new _Media(url)
    return this
  }

  setAuthor(name: string | null, iconUrl?: string | null, url?: string | null): this {
    this.authorName = name
    this.authorIconUrl = iconUrl ?? null
    this.authorUrl = url ?? null
    return this
  }

  addField(name: string, value: string, inline = false): this {
    this.fields.push(new _Field(name, value, inline))
    return this
  }

  setFieldAt(index: number, name: string, value: string, inline = false): this {
    if (index >= 0 && index < this.fields.length) {
      this.fields[index] = new _Field(name, value, inline)
    }
    return this
  }

  removeField(index: number): this {
    if (index >= 0 && index < this.fields.length) {
      this.fields.splice(index, 1)
    }
    return this
  }

  copy(): V2Card {
    const c = new V2Card(this.title, this.description, { color: this.color, footer: this.footer.text ?? undefined, url: this.url })
    c.fields = [...this.fields.map((f) => new _Field(f.name, f.value, f.inline))]
    c.footer = new _Footer(this.footer.text, this.footer.iconUrl)
    c.thumbnail = new _Media(this.thumbnail.url)
    c.image = new _Media(this.image.url)
    c.authorName = this.authorName
    c.authorIconUrl = this.authorIconUrl
    c.authorUrl = this.authorUrl
    return c
  }

  toEmbed(): EmbedBuilder {
    const e = new EmbedBuilder()
    if (this.title) e.setTitle(this.title)
    if (this.description) e.setDescription(this.description)
    if (this.color !== null) e.setColor(this.color)
    if (this.url) e.setURL(this.url)
    if (this.authorName || this.authorIconUrl || this.authorUrl) {
      e.setAuthor({ name: this.authorName ?? "", iconURL: this.authorIconUrl ?? undefined, url: this.authorUrl ?? undefined })
    }
    if (this.thumbnail.url) e.setThumbnail(this.thumbnail.url)
    if (this.image.url) e.setImage(this.image.url)
    for (const f of this.fields) e.addFields({ name: f.name, value: f.value, inline: f.inline })
    if (this.footer.text || this.footer.iconUrl) e.setFooter({ text: this.footer.text ?? "", iconURL: this.footer.iconUrl ?? undefined })
    return e
  }

  _text(): string {
    const parts: string[] = []
    if (this.authorName) parts.push(`**${this.authorName}**`)
    if (this.title) parts.push(`## ${this.title}`)
    if (this.description) parts.push(this.description)
    for (const f of this.fields) {
      if (f.name) parts.push(`**${f.name}**\n${f.value}`)
      else parts.push(f.value)
    }
    if (this.footer.text) parts.push(`-# ${this.footer.text}`)
    const cleaned = parts.map((p) => tighten_v2_text(p)).filter((p) => p)
    return cleaned.join("\n")
  }

  toLayout(): any {
    return { embeds: [this.toEmbed()] }
  }

  valueOf(): boolean {
    return true
  }

  get author(): { name: string | null; iconUrl: string | null; url: string | null } | null {
    if (this.authorName === null && this.authorIconUrl === null && this.authorUrl === null) return null
    return { name: this.authorName, iconUrl: this.authorIconUrl, url: this.authorUrl }
  }

  get colour(): number | null {
    return this.color
  }

  set colour(value: number | null) {
    this.color = value
  }
}

export function embed(title: string | null, description: string | null, opts?: { color?: number; footer?: string }): V2Card {
  return new V2Card(title, description, opts)
}

export function textLayout(text: string): V2Card {
  return embed("", tighten_v2_text(text) || "", { color: COLOR })
}

export function layout(): V2Card {
  return textLayout("")
}

export function formatTs(ts: number | null): string {
  if (!ts) return "—"
  return `<t:${Math.floor(ts)}:F>`
}
