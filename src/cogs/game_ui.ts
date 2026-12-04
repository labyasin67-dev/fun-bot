import { V2Card, COLOR, DANGER, SUCCESS, WARNING, tighten_v2_text } from "../utils"

export const MAX_TITLE = 256
export const MAX_DESCRIPTION = 4096
export const MAX_FIELD_NAME = 256
export const MAX_FIELD_VALUE = 1024
export const MAX_TOTAL = 6000

export const PHASES = ["play", "hint", "win", "lose", "timeout"] as const

export const PHASE_COLORS: Record<string, number> = {
  play: COLOR,
  hint: WARNING,
  win: SUCCESS,
  lose: DANGER,
  timeout: WARNING,
}

export const PHASE_EMOJI: Record<string, string> = {
  play: "\u{1F3AE}",
  hint: ":Light:",
  win: "\u{1F3C6}",
  lose: "\u{274C}",
  timeout: "\u{23F0}",
}

export function phaseColor(phase: string): number {
  return PHASE_COLORS[phase] ?? COLOR
}

export function phaseEmoji(phase: string): string {
  return PHASE_EMOJI[phase] ?? PHASE_EMOJI.play
}

function clip(text: string | null, limit: number): string {
  if (text == null) return ""
  const t = String(text)
  if (t.length <= limit) return t
  return t.slice(0, Math.max(0, limit - 1)) + "\u2026"
}

function styledTitle(title: string, emoji: string | null): string {
  const t = (title || "").trim()
  if (emoji && !t.startsWith(emoji)) return `${emoji} ${t}`
  return t
}

export function gameFooter(game: string, host: string | null = null, extra?: string): string {
  const parts: string[] = []
  if (game && game.trim()) parts.push(game.trim())
  if (extra) parts.push(extra)
  if (host) parts.push(`Started by ${host}`)
  return parts.join(" \u2022 ")
}

export function gameEmbed(
  title: string,
  description: string | null = null,
  opts?: {
    emoji?: string | null
    color?: number | null
    phase?: string
    footer?: string | null
    host?: string | null
    hostAvatar?: string | null
    thumbnail?: string | null
    image?: string | null
    fields?: Array<[string, string, boolean]>
    extra?: string
  }
): V2Card {
  const phase = opts?.phase ?? "play"
  const resolvedColor = opts?.color ?? phaseColor(phase)
  let emoji = opts?.emoji ?? phaseEmoji(phase)
  if (typeof emoji === "string" && emoji.startsWith(":") && emoji.endsWith(":")) {
    emoji = emoji.slice(1, -1)
  }
  let footer = opts?.footer
  if (footer == null && opts?.host != null) footer = gameFooter(title, opts.host, opts?.extra)
  const embed = new V2Card()
  embed.title = clip(styledTitle(title, emoji ?? ""), MAX_TITLE) || null
  embed.description = clip(tighten_v2_text(description ?? null) ?? null, MAX_DESCRIPTION) || null
  embed.color = resolvedColor
  if (footer != null) embed.setFooter(clip(tighten_v2_text(footer), 2048))
  if (opts?.host != null) {
    if (opts.hostAvatar) embed.setAuthor(opts.host, opts.hostAvatar)
    else embed.setAuthor(opts.host)
  }
  if (opts?.thumbnail) embed.setThumbnail(opts.thumbnail)
  if (opts?.image && phase !== "win" && phase !== "timeout") embed.setImage(opts.image)
  for (const [name, value, inline] of opts?.fields ?? []) {
    embed.addField(clip(tighten_v2_text(name), MAX_FIELD_NAME), clip(tighten_v2_text(value), MAX_FIELD_VALUE), inline)
  }
  return embed
}

export function countdownField(secondsOrEndTs: number): [number, string] {
  if (secondsOrEndTs > 100_000_000) {
    return [secondsOrEndTs, `\u{23F3} Ends <t:${secondsOrEndTs}:R>`]
  }
  const endTs = Math.ceil(Date.now() / 1000) + Math.max(1, Math.floor(secondsOrEndTs))
  return [endTs, `\u{23F3} Ends <t:${endTs}:R>`]
}

export function withCountdown(card: V2Card, endTs: number): void {
  const text = `\u{23F3} Ends <t:${endTs}:R>`
  for (let i = 0; i < card.fields.length; i++) {
    if (card.fields[i].name === "Time left") {
      card.fields[i] = { name: "Time left", value: text, inline: false }
      return
    }
  }
  card.addField("Time left", text, false)
}

export function clearCountdown(card: V2Card): void {
  for (let i = 0; i < card.fields.length; i++) {
    if (card.fields[i].name === "Time left") {
      card.fields.splice(i, 1)
      return
    }
  }
}

export function resultEmbed(
  game: string,
  description: string,
  opts?: {
    emoji?: string | null
    color?: number | null
    phase?: string
    answer?: string | null
    xp?: number | null
    playAgain?: string | null
    winnerAvatar?: string | null
    host?: string | null
    hostAvatar?: string | null
    footer?: string | null
  }
): V2Card {
  const lines = [description]
  if (opts?.answer) lines.push(`**Answer:** ${opts.answer}`)
  const embed = gameEmbed(game, lines.join("\n"), {
    emoji: opts?.emoji,
    color: opts?.color,
    phase: opts?.phase ?? "win",
    footer: opts?.footer,
    host: opts?.host,
    hostAvatar: opts?.hostAvatar,
    thumbnail: opts?.winnerAvatar,
  })
  if (opts?.xp != null) embed.addField("XP earned", `+${opts.xp} XP`, true)
  if (opts?.playAgain) embed.addField("Play again", clip(opts.playAgain, MAX_FIELD_VALUE), false)
  return embed
}

export const DEFAULT_PLAYERS = "1+ players"

export function gameMenuLine(
  emoji: string,
  title: string,
  command: string,
  players: string = DEFAULT_PLAYERS,
): string {
  let line = `${emoji} **${title}** \u2022 ${command}`
  if (players && players !== DEFAULT_PLAYERS) line += ` \u2022 ${players}`
  return line
}
