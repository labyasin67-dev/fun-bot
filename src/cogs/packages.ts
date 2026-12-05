import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout, V2Card } from "../utils"
import { Message } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await channel.send(opts as never)
  }
}

export interface PackageDef {
  key: string
  name: string
  days: number | null
  isTrial: boolean
  tagline: string
  emoji: string
  priceHint: string
}

export const PACKAGE_DEFS: Record<string, PackageDef> = {
  trial_7: { key: "trial_7", name: "7 Day Trial", days: 7, isTrial: true, tagline: "Try every premium feature for a week.", emoji: "\u{1F9EA}", priceHint: "Free" },
  trial_14: { key: "trial_14", name: "14 Day Trial", days: 14, isTrial: true, tagline: "Two weeks of full premium.", emoji: "\u{1F9EA}", priceHint: "Free" },
  month_1: { key: "month_1", name: "1 Month", days: 30, isTrial: false, tagline: "One month of premium.", emoji: "\u{1F4C5}", priceHint: "1 month" },
  year_1: { key: "year_1", name: "1 Year", days: 365, isTrial: false, tagline: "A full year of premium \u2014 best value.", emoji: "\u{1F4C6}", priceHint: "1 year" },
  lifetime: { key: "lifetime", name: "Lifetime Access", days: null, isTrial: false, tagline: "Premium forever. Never expires.", emoji: "\u{267F}\u{FE0F}", priceHint: "One-time" },
}

export const PACKAGE_ALIASES: Record<string, string> = {
  "7": "trial_7", "7d": "trial_7", "7day": "trial_7", "7-day": "trial_7", "trial7": "trial_7",
  "14": "trial_14", "14d": "trial_14", "14day": "trial_14", "14-day": "trial_14", "trial14": "trial_14",
  "1m": "month_1", "month": "month_1", "1month": "month_1", "1-month": "month_1",
  "1y": "year_1", "year": "year_1", "1year": "year_1", "1-year": "year_1",
  "life": "lifetime", "lifetime": "lifetime", "forever": "lifetime",
}

export function resolvePackageKey(raw: string | null): string | null {
  if (!raw) return null
  const key = String(raw).trim().toLowerCase().replace(/ /g, "").replace(/_/g, "")
  for (const k of Object.keys(PACKAGE_DEFS)) {
    if (k.replace(/_/g, "") === key) return k
  }
  if (key in PACKAGE_ALIASES) return PACKAGE_ALIASES[key]
  for (const [k, d] of Object.entries(PACKAGE_DEFS)) {
    if (d.name.toLowerCase().replace(/ /g, "") === key) return k
  }
  return null
}

export function endsAtFor(packageKey: string, startsAt: number | null = null): number | null {
  const d = PACKAGE_DEFS[packageKey]
  if (!d) return null
  if (d.days === null) return null
  if (startsAt === null) startsAt = Date.now() / 1000
  return startsAt + d.days * 86400
}

export function formatTimeLeft(endsAt: number | null, now: number | null = null): string {
  if (endsAt === null) return "Lifetime \u2014 never expires"
  if (now === null) now = Date.now() / 1000
  const delta = endsAt - now
  if (delta <= 0) {
    const ago = -delta
    if (ago < 3600) return "Expired " + Math.floor(ago / 60) + "m ago"
    if (ago < 86400) return "Expired " + Math.floor(ago / 3600) + "h ago"
    return "Expired " + Math.floor(ago / 86400) + "d ago"
  }
  if (delta < 3600) return Math.floor(delta / 60) + "m left"
  if (delta < 86400) {
    const h = Math.floor(delta / 3600)
    const m = Math.floor((delta % 3600) / 60)
    return m ? h + "h " + m + "m left" : h + "h left"
  }
  const d = Math.floor(delta / 86400)
  const h = Math.floor((delta % 86400) / 3600)
  if (d >= 30) return h === 0 ? d + "d left (~" + Math.floor(d / 30) + "mo)" : d + "d " + h + "h left"
  return h ? d + "d " + h + "h left" : d + "d left"
}

export function progressPct(startsAt: number, endsAt: number | null, now: number | null = null): number | null {
  if (endsAt === null) return null
  if (now === null) now = Date.now() / 1000
  const total = Math.max(1, endsAt - startsAt)
  const used = Math.max(0, Math.min(total, now - startsAt))
  return used / total
}

export function progressBar(pct: number | null, width = 12): string {
  if (pct === null) return "\u{267F}\u{FE0F} " + "\u2501".repeat(width)
  const filled = Math.round(pct * width)
  return "\u2588".repeat(filled) + "\u2591".repeat(Math.max(0, width - filled))
}

export interface PackageStatus {
  hasPackage: boolean
  key: string | null
  name: string
  emoji: string
  isTrial: boolean
  isLifetime: boolean
  timeLeft: string
  endsAt: number | null
  startsAt: number | null
  progress: number | null
  bar: string
  status: string
  grantedBy: number | null
  grantedVia: string | null
  note: string | null
}

export function packageStatus(guildId: number, row: any | null, now: number | null = null): PackageStatus {
  if (now === null) now = Date.now() / 1000
  if (row === null) {
    return {
      hasPackage: false,
      key: null,
      name: "Free",
      emoji: "\u{1F193}",
      isTrial: false,
      isLifetime: false,
      timeLeft: "No package",
      endsAt: null,
      startsAt: null,
      progress: null,
      bar: progressBar(null),
      status: "free",
      grantedBy: null,
      grantedVia: null,
      note: null,
    }
  }
  const key = String(row.package_key)
  const d = PACKAGE_DEFS[key]
  const endsAt = row.ends_at
  const startsAt = row.starts_at
  return {
    hasPackage: true,
    key,
    name: d ? d.name : key,
    emoji: d ? d.emoji : "\u{1F4E6}",
    isTrial: d ? d.isTrial : false,
    isLifetime: d ? d.days === null : false,
    timeLeft: formatTimeLeft(endsAt, now),
    endsAt,
    startsAt,
    progress: endsAt ? progressPct(startsAt, endsAt, now) : null,
    bar: endsAt ? progressBar(progressPct(startsAt, endsAt, now)) : progressBar(null),
    status: String(row.status),
    grantedBy: row.granted_by ?? null,
    grantedVia: row.granted_via ?? null,
    note: row.note ?? null,
  }
}

async function getActivePackage(guildId: number): Promise<any | null> {
  const res = await (globalThis as any).db?.query?.(
    `SELECT * FROM premium_grants WHERE guild_id = $1 AND (expires_at IS NULL OR expires_at > $2) AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1`,
    [guildId, Date.now() / 1000],
  )
  return res?.rows?.[0] ?? null
}

async function hasUsedAnyTrial(guildId: number): Promise<boolean> {
  const res = await (globalThis as any).db?.query?.(
    `SELECT 1 FROM premium_grants WHERE guild_id = $1 AND grant_type = 'trial' LIMIT 1`,
    [guildId],
  )
  return Boolean(res?.rows?.length)
}

async function grantPackage(opts: {
  guildId: number; packageKey: string; grantedBy: number; grantedVia: string; note: string | null; startsAt: number; endsAt: number | null;
}): Promise<void> {
  await (globalThis as any).db?.query?.(
    `INSERT INTO premium_grants (grant_type, guild_id, expires_at, note, granted_by, created_at)
     VALUES ($1, $2, $3, $4, $5, $6)`,
    [opts.packageKey, opts.guildId, opts.endsAt, opts.note, opts.grantedBy, opts.startsAt],
  )
}

async function hasUsedTrial(guildId: number, key: string): Promise<boolean> {
  const res = await (globalThis as any).db?.query?.(
    `SELECT 1 FROM premium_grants WHERE guild_id = $1 AND grant_type = $2 LIMIT 1`,
    [guildId, key],
  )
  return Boolean(res?.rows?.length)
}

async function revokePackage(guildId: number, grantedBy: number, note: string | null): Promise<boolean> {
  const res = await (globalThis as any).db?.query?.(
    `UPDATE premium_grants SET revoked_at = $1 WHERE guild_id = $2 AND revoked_at IS NULL`,
    [Date.now() / 1000, guildId],
  )
  return Boolean(res?.rowCount ?? 0 > 0)
}

async function getPackageHistory(guildId: number, limit: number): Promise<any[]> {
  const res = await (globalThis as any).db?.query?.(
    `SELECT * FROM premium_grants WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2`,
    [guildId, limit],
  )
  return res?.rows ?? []
}

function isOwner(bot: SocializeBot, userId: string): boolean {
  try {
    if (bot.ownerIds?.has(Number(userId))) return true
  } catch {}
  try {
    const ownerIds = bot.ownerIds ?? new Set<number>()
    if (ownerIds.has(Number(userId))) return true
  } catch {}
  return false
}

export class Packages extends BaseCog {
  async _sendStatus(message: Message, guildId: string): Promise<void> {
    const row = await getActivePackage(Number(guildId))
    const st = packageStatus(Number(guildId), row)
    if (!st.hasPackage) {
      const e = embed(
        "\u{1F4E6} Package \u2014 Free",
        "This server has no package.\nAsk the bot owner for a trial, or claim your one trial with \`.package trial 7\`.",
        { color: COLOR },
      )
      e.addField("Available packages", "\u{1F9EA} 7 Day Trial \u00B7 \u{1F9EA} 14 Day Trial\n\u{1F4C5} 1 Month \u00B7 \u{1F4C6} 1 Year \u00B7 \u{267F}\u{FE0F} Lifetime Access", false)
      await channelSend(message.channel,e.toLayout())
      return
    }
    let desc = st.emoji + " **" + st.name + "**\n" + st.bar + " " + st.timeLeft
    if (st.isTrial) desc += "\n\u{1F9EA} Trial \u2014 one per server."
    if (st.endsAt) {
      desc += "\nEnds <t:" + Math.floor(st.endsAt ?? 0) + ":R> \u00B7 Started <t:" + Math.floor(st.startsAt ?? 0) + ":R>"
    } else {
      desc += "\nNever expires."
    }
    const e = embed("\u{1F4E6} Package \u2014 " + st.name, desc, { color: st.status === "active" ? SUCCESS : WARNING })
    if (st.note) e.addField("Note", String(st.note).slice(0, 200), false)
    await channelSend(message.channel,e.toLayout())
  }

  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".package")) return
      if (!message.guild) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]

      if (!sub) {
        await this._sendStatus(message, message.guild.id)
        return
      }

      if (sub === "status") {
        await this._sendStatus(message, message.guild.id)
        return
      }

      if (sub === "list") {
        const lines: string[] = []
        for (const [, d] of Object.entries(PACKAGE_DEFS)) {
          const dur = d.days === null ? "Lifetime" : d.days + " days"
          const trial = d.isTrial ? " \u00B7 \u{1F9EA} trial (one per server)" : ""
          lines.push(d.emoji + " **" + d.name + "** \u2014 " + dur + trial + "\n" + d.tagline)
        }
        const e = embed("\u{1F4E6} Packages", lines.join("\n"), { color: COLOR })
        await channelSend(message.channel,e.toLayout())
        return
      }

      if (sub === "trial") {
        const days = args[2] ?? "7"
        const key = resolvePackageKey(days === "7" || days === "14" ? days : "trial_" + days)
        if (key !== "trial_7" && key !== "trial_14") {
          await channelSend(message.channel,embed("Invalid trial", "Use \`.package trial 7\` or \`.package trial 14\`.", { color: DANGER }).toLayout())
          return
        }
        const guildId = message.guild.id
        if (await hasUsedAnyTrial(Number(guildId))) {
          await channelSend(message.channel,embed("Trial already used", "This server has already used its one trial. Ask the bot owner for a package.", { color: DANGER }).toLayout())
          return
        }
        const active = await getActivePackage(Number(guildId))
        if (active !== null) {
          await channelSend(message.channel,embed("Already has a package", "This server already has an active package. Trials can't stack on top of it.", { color: DANGER }).toLayout())
          return
        }
        const now = Date.now() / 1000
        await grantPackage({
          guildId: Number(guildId),
          packageKey: key,
          grantedBy: Number(message.author.id),
          grantedVia: "discord-trial",
          note: "Trial claimed by server admin",
          startsAt: now,
          endsAt: endsAtFor(key, now),
        })
        await this._sendStatus(message, guildId)
        return
      }

      if (sub === "grant") {
        if (!isOwner(this.bot, message.author.id)) {
          await channelSend(message.channel,embed("Owner only", "Only the bot owner can grant packages.", { color: DANGER }).toLayout())
          return
        }
        const pkg = args[2]
        const guildIdStr = args[3]
        const key = resolvePackageKey(pkg)
        if (key === null) {
          await channelSend(message.channel,embed("Unknown package", "Unknown package `" + pkg + "`. Use \`.package list\` to see them.", { color: DANGER }).toLayout())
          return
        }
        let targetGid: number
        try {
          targetGid = guildIdStr ? Number(guildIdStr) : Number(message.guild.id)
        } catch {
          await channelSend(message.channel,embed("Invalid server", "Guild ID must be a number.", { color: DANGER }).toLayout())
          return
        }
        const d = PACKAGE_DEFS[key]
        if (d.isTrial && await hasUsedTrial(targetGid, key)) {
          await channelSend(message.channel,embed("Trial already used", "Server " + targetGid + " already used " + d.name + ". Grant a paid package instead, or revoke history via Dashboard.", { color: DANGER }).toLayout())
          return
        }
        const now = Date.now() / 1000
        await grantPackage({
          guildId: targetGid,
          packageKey: key,
          grantedBy: Number(message.author.id),
          grantedVia: "discord-owner",
          note: "Granted by owner via Discord",
          startsAt: now,
          endsAt: endsAtFor(key, now),
        })
        const st2 = packageStatus(targetGid, await getActivePackage(targetGid))
        const e = embed("\u{1F4E6} Package granted", d.emoji + " **" + d.name + "** granted to server `" + targetGid + "`.\n" + st2.bar + " " + st2.timeLeft, { color: SUCCESS })
        await channelSend(message.channel,e.toLayout())
        return
      }

      if (sub === "revoke") {
        if (!isOwner(this.bot, message.author.id)) {
          await channelSend(message.channel,embed("Owner only", "Only the bot owner can revoke packages.", { color: DANGER }).toLayout())
          return
        }
        const guildIdStr = args[2]
        let targetGid: number
        try {
          targetGid = guildIdStr ? Number(guildIdStr) : Number(message.guild.id)
        } catch {
          await channelSend(message.channel,embed("Invalid server", "Guild ID must be a number.", { color: DANGER }).toLayout())
          return
        }
        const ok = await revokePackage(targetGid, Number(message.author.id), "Revoked by owner via Discord")
        if (!ok) {
          await channelSend(message.channel,embed("No package", "Server `" + targetGid + "` has no active package to revoke.", { color: DANGER }).toLayout())
          return
        }
        await channelSend(message.channel,embed("\u{1F4E6} Package revoked", "Package for server `" + targetGid + "` has been revoked. It now falls back to Free.", { color: SUCCESS }).toLayout())
        return
      }

      if (sub === "history") {
        const rows = await getPackageHistory(Number(message.guild.id), 10)
        if (!rows || rows.length === 0) {
          await channelSend(message.channel,embed("\u{1F4E6} Package history", "No package history for this server yet.", { color: COLOR }).toLayout())
          return
        }
        const lines: string[] = []
        for (const r of rows) {
          const d = PACKAGE_DEFS[String(r.package_key)]
          const name = d ? d.name : String(r.package_key)
          const when = "<t:" + Math.floor(Number(r.created_at)) + ":R>"
          if (r.by_id) {
            lines.push("\u2022 **" + String(r.action).charAt(0).toUpperCase() + String(r.action).slice(1) + "** " + name + " \u2014 " + when + " (by <@" + r.by_id + "> )")
          } else {
            lines.push("\u2022 **" + String(r.action).charAt(0).toUpperCase() + String(r.action).slice(1) + "** " + name + " \u2014 " + when)
          }
        }
        await channelSend(message.channel,embed("\u{1F4E6} Package history", lines.join("\n"), { color: COLOR }).toLayout())
        return
      }

      await channelSend(message.channel,textLayout("Unknown \`.package\` subcommand. Use \`.package\`, \`.package status\`, \`.package list\`, \`.package trial <7|14>\`, \`.package grant <package> [guild_id]\`, \`.package revoke [guild_id]\`, or \`.package history\`."))
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Packages(bot)
  await cog.setup()
}
