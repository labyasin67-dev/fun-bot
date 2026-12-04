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
  play: "🎮",
  hint: ":Light:",
  win: "🏆",
  lose: "❌",
  timeout: "⏰",
}

export function phaseColor(phase: string): number {
  return PHASE_COLORS[phase] ?? COLOR
}

export function phaseEmoji(phase: string): string {
  return PHASE_EMOJI[phase] ?? PHASE_EMOJI.play
}

function _clip(text: string | null, limit: number): string {
  if (text === null || text === undefined) return ""
  const s = String(text)
  if (s.length <= limit) return s
  return s.slice(0, Math.max(0, limit - 1)) + "…"
}

function _styledTitle(title: string, emoji: string | null): string {
  const t = (title || "").trim()
  if (emoji && !t.startsWith(emoji)) return `${emoji} ${t}`
  return t
}

export function gameFooter(game: string, host: string | null = null, opts?: { extra?: string | null }): string {
  const parts: string[] = []
  if (game && game.trim()) parts.push(game.trim())
  if (opts?.extra) parts.push(opts.extra)
  if (host) parts.push(`Started by ${host}`)
  return parts.join(" • ")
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
  }
): V2Card {
  const phase = opts?.phase ?? "play"
  const resolvedColor = opts?.color ?? phaseColor(phase)
  let emoji = opts?.emoji ?? phaseEmoji(phase)
  if (typeof emoji === "string" && emoji.startsWith(":") && emoji.endsWith(":")) {
    emoji = emoji.slice(1, -1)
  }

  let footer = opts?.footer
  if (footer == null && opts?.host != null) footer = gameFooter(title, opts.host)

  const card = new V2Card(
    _clip(_styledTitle(title, emoji ?? ""), MAX_TITLE) || null,
    _clip(tighten_v2_text(description ?? null) ?? null, MAX_DESCRIPTION) || null,
    { color: resolvedColor, footer: footer ?? undefined },
  )
  if (opts?.host != null) {
    if (opts.hostAvatar) card.setAuthor(opts.host, opts.hostAvatar)
    else card.setAuthor(opts.host)
  }
  if (opts?.thumbnail) card.setThumbnail(opts.thumbnail)
  if (opts?.image && phase !== "win" && phase !== "timeout") card.setImage(opts.image)
  for (const [name, value, inline] of opts?.fields ?? []) {
    card.addField(_clip(tighten_v2_text(name), MAX_FIELD_NAME), _clip(tighten_v2_text(value), MAX_FIELD_VALUE), inline)
  }
  return card
}

export function countdownField(secondsOrEndTs: number): [number, string] {
  if (secondsOrEndTs > 100_000_000) {
    return [secondsOrEndTs, `⏳ Ends <t:${secondsOrEndTs}:R>`]
  }
  const endTs = Math.ceil(Date.now() / 1000) + Math.max(1, Math.floor(secondsOrEndTs))
  return [endTs, `⏳ Ends <t:${endTs}:R>`]
}

export function withCountdown(card: V2Card, endTs: number): void {
  const text = `⏳ Ends <t:${endTs}:R>`
  for (let i = 0; i < card.fields.length; i++) {
    if (card.fields[i].name === "Time left") {
      card.setFieldAt(i, "Time left", text, false)
      return
    }
  }
  card.addField("Time left", text, false)
}

export function clearCountdown(card: V2Card): void {
  for (let i = 0; i < card.fields.length; i++) {
    if (card.fields[i].name === "Time left") {
      card.removeField(i)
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
  if (opts?.playAgain) embed.addField("Play again", _clip(opts.playAgain, MAX_FIELD_VALUE), false)
  return embed
}

export const DEFAULT_PLAYERS = "1+ players"

export function gameMenuLine(
  emoji: string,
  title: string,
  command: string,
  players: string = DEFAULT_PLAYERS,
): string {
  let line = `${emoji} **${title}** · ${command}`
  if (players && players !== DEFAULT_PLAYERS) line += ` · ${players}`
  return line
}

export function gamesMenuEmbed(
  games: Array<[string, string, string, string]>,
  categories: Array<{ key: string; label: string; games: string[] }>,
  meta: Record<string, { players?: string }>,
  opts?: { commandFor?: (key: string) => string; title?: string },
): V2Card {
  const commandFor = opts?.commandFor ?? ((key: string) => `.${key}`)
  const title = opts?.title ?? "Choose a game to drop"
  const embed = gameEmbed(title, undefined, { emoji: "🎮", phase: "play" })
  for (const cat of categories) {
    const items = games.filter((g) => cat.games.includes(g[0]))
    if (!items.length) continue
    const lines = items.map((g) => {
      const [key, emoji, gameTitle, _blurb] = g
      return gameMenuLine(emoji, gameTitle, commandFor(key), meta[key]?.players)
    })
    embed.addField(`**${cat.label}**`, lines.join("\n"), false)
  }
  return embed
}
