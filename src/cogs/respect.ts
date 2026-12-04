import { Events, Guild, User, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, SAFE_MENTIONS, V2Card } from "../utils"

export const COOLDOWN_SECONDS = 600
export const DAILY_LIMIT = 3

const MENTION_RE = /<@!?(\d{15,25})>/

function paginate(items: any[], page: number, perPage: number = 10): [any[], number, number] {
  const total = Math.max(1, Math.ceil(items.length / perPage))
  page = Math.max(1, Math.min(page, total))
  const start = (page - 1) * perPage
  return [items.slice(start, start + perPage), total, page]
}

function cooldownRemaining(lastAt: number | null, now: number | null = null): number {
  if (!lastAt) return 0
  return Math.max(0, COOLDOWN_SECONDS - ((now ?? Date.now() / 1000) - lastAt))
}

function startOfDayUtc(ts?: number): number {
  const dt = new Date((ts ?? Date.now() / 1000) * 1000)
  dt.setUTCHours(0, 0, 0, 0)
  return dt.getTime() / 1000
}

function repsLeftToday(givenToday: number, limit = DAILY_LIMIT): number {
  return Math.max(0, limit - givenToday)
}

function formatScore(score: number): string {
  return score > 0 ? `+${score}` : String(score)
}

export class Respect extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild) return
      const parsed = parseRepCommand(message.content || "")
      if (!parsed) return
      const [delta, rest] = parsed
      const target = await this.resolveTarget(message.guild, rest || "")
      if (!target) {
        await message.channel.send({ embeds: [embed("Who?", "Say `+rep @user` or `-rep @user`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      if (target.id === message.author.id) {
        await message.channel.send({ embeds: [embed("Nice Try", "You can't rep yourself.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      if (target.user.bot) {
        await message.channel.send({ embeds: [embed("Bots", "Bots don't need rep.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      const [ok, remaining, daily] = await this.applyVote(message.guild.id, message.author.id, target.id, delta)
      if (daily) {
        await message.channel.send({ embeds: [embed("Out of Reps", `You've used all **${DAILY_LIMIT}** reps for today. Come back tomorrow.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      if (!ok) {
        const mins = Math.floor(remaining / 60)
        const secs = Math.floor(remaining % 60)
        await message.channel.send({ embeds: [embed("Slow Down", `You already gave rep to <@${target.id}> recently. Try again in **${mins}m ${secs}s**.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      const left = await this.repsLeft(message.guild.id, target.id)
      const avatarUrl = target.user.displayAvatarURL()
      const card = buildRepCard(message.author.mention, avatarUrl, delta, left)
      await sendRepView(message, message.guild.id, message.author.id, target.id, card)
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".respect") && !message.content.startsWith(".rep")) return
      if (!message.guild) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]
      if (!sub || sub === "top" || sub === "bottom" || sub === "leaderboard" || sub === "disrespected") {
        const direction = sub === "bottom" || sub === "disrespected" ? "bottom" : "top"
        const pageArg = args[2]
        const page = pageArg ? Number(pageArg) : 1
        await this.showBoard(message, message.guild, direction, page, message.author.id)
        return
      }
      const target = message.mentions.members?.first() ?? message.member
      const score = await this.getScore(message.guild.id, target.id)
      await message.channel.send({ embeds: [embed("Rep", `${target.toString()} has **${formatScore(score.score)}** rep.\nGiven: **${score.given}** · Received: **${score.received}**\n\nGive rep with \`+rep @user\` or \`-rep @user\`.`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
    })
  }

  async getScore(guildId: number, userId: number): Promise<{ score: number; given: number; received: number }> {
    const row = await this.bot.db.query("SELECT score, given, received FROM respect_scores WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    if (!row.rows.length) return { score: 0, given: 0, received: 0 }
    return { score: Number(row.rows[0].score), given: Number(row.rows[0].given), received: Number(row.rows[0].received) }
  }

  async lastVote(guildId: number, giverId: number, targetId: number): Promise<number | null> {
    const row = await this.bot.db.query("SELECT created_at FROM respect_log WHERE guild_id = $1 AND giver_id = $2 AND target_id = $3 ORDER BY created_at DESC LIMIT 1", [guildId, giverId, targetId])
    if (!row.rows.length) return null
    return Number(row.rows[0].created_at)
  }

  async givenToday(guildId: number, giverId: number, now?: number): Promise<number> {
    const since = startOfDayUtc(now)
    const row = await this.bot.db.query("SELECT COUNT(*) AS n FROM respect_log WHERE guild_id = $1 AND giver_id = $2 AND created_at >= $3", [guildId, giverId, since])
    return Number(row.rows[0].n)
  }

  async repsLeft(guildId: number, giverId: number, now?: number): Promise<number> {
    return repsLeftToday(await this.givenToday(guildId, giverId, now))
  }

  async applyVote(guildId: number, giverId: number, targetId: number, delta: number): Promise<[boolean, number, boolean]> {
    const remaining = cooldownRemaining(await this.lastVote(guildId, giverId, targetId))
    if (remaining > 0) return [false, remaining, false]
    if (await this.givenToday(guildId, giverId) >= DAILY_LIMIT) return [false, 0, true]
    const now = Date.now() / 1000
    await this.bot.db.query("INSERT INTO respect_log (guild_id, giver_id, target_id, delta, created_at) VALUES ($1, $2, $3, $4, $5)", [guildId, giverId, targetId, delta, now])
    await this.bot.db.query("INSERT INTO respect_scores (guild_id, user_id, score, given, received) VALUES ($1, $2, 0, 0, 0) ON CONFLICT (guild_id, user_id) DO NOTHING", [guildId, targetId])
    await this.bot.db.query("INSERT INTO respect_scores (guild_id, user_id, score, given, received) VALUES ($1, $2, 0, 0, 0) ON CONFLICT (guild_id, user_id) DO NOTHING", [guildId, giverId])
    await this.bot.db.query("UPDATE respect_scores SET score = score + $1, received = received + 1 WHERE guild_id = $2 AND user_id = $3", [delta, guildId, targetId])
    await this.bot.db.query("UPDATE respect_scores SET given = given + 1 WHERE guild_id = $1 AND user_id = $2", [guildId, giverId])
    return [true, 0, false]
  }

  async topRows(guildId: number, direction: string, limit = 1000): Promise<any[]> {
    const order = direction === "top" ? "score DESC, received DESC" : "score ASC, received DESC"
    const row = await this.bot.db.query(`SELECT user_id, score, given, received FROM respect_scores WHERE guild_id = $1 ORDER BY ${order} LIMIT $2`, [guildId, limit])
    return row.rows
  }

  async showBoard(dest: any, guild: Guild, direction: string, page: number, invokerId: number): Promise<void> {
    const rows = await this.topRows(Number(guild.id), direction, 1000)
    const [pageItems, total, clamped] = paginate(rows, page)
    const title = direction === "top" ? "Most Respected" : "Most Disrespected"
    const lines: string[] = []
    const start = (clamped - 1) * 10
    for (let i = 0; i < pageItems.length; i++) {
      const row = pageItems[i]
      const member = guild.members.cache.get(row.user_id)
      const name = member ? member.toString() : `<@${row.user_id}>`
      lines.push(`**${start + i + 1}.** ${name} — **${formatScore(Number(row.score))}** (${Number(row.received)} votes)`)
    }
    const body = lines.length ? lines.join("\n") : "No votes yet. Try `+rep @user`."
    await dest.channel.send({ embeds: [embed(`${title} — Page ${clamped}/${total}`, `${body}\n\nPage ${clamped}/${total}`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async resolveTarget(guild: Guild, rest: string): Promise<any | null> {
    const m = MENTION_RE.exec(rest)
    if (m) return guild.members.cache.get(m[1]) ?? null
    if (/^\d+$/.test(rest)) return guild.members.cache.get(rest) ?? null
    const lowered = rest.replace(/^@/, "").toLowerCase()
    for (const member of guild.members.cache.values()) {
      if (member.user.username.toLowerCase() === lowered || member.displayName.toLowerCase() === lowered) return member
    }
    return null
  }
}

function parseRepCommand(content: string): [number, string] | null {
  const text = (content || "").trim()
  const parts = text.split(/\s+/, 2)
  if (parts.length < 2) return null
  const first = parts[0].toLowerCase()
  if (first === "+rep") return [1, parts[1]]
  if (first === "-rep") return [-1, parts[1]]
  return null
}

function buildRepCard(giverMention: string, targetAvatarUrl: string, delta: number, repsLeft: number): V2Card {
  const word = delta > 0 ? "positive" : "negative"
  const icon = delta > 0 ? "💠" : "💔"
  const noun = repsLeft === 1 ? "rep" : "reps"
  const desc = `${icon} You were given 1 ${word} rep from ${giverMention}\nUse .rep to check your reputation | You have ${repsLeft} ${noun} left today`
  return embed("New Reputation", desc, { color: delta > 0 ? SUCCESS : DANGER }).setThumbnail(targetAvatarUrl)
}

export async function sendRepView(message: any, guildId: number, giverId: number, targetId: number, card: V2Card): Promise<void> {
  const plusBtn: any = { label: "+Rep Back", style: "success", emoji: "👍", disabled: false }
  const minusBtn: any = { label: "-Rep Back", style: "danger", emoji: "👎", disabled: false }
  const cog = message.bot?.cogModules?.get("Respect")
  async function handleRepBack(interaction: any, delta: number): Promise<void> {
    if (interaction.user.id !== targetId) {
      await interaction.response.sendMessage({ embeds: [embed("Not Yours", `Only <@${targetId}> can rep back on this one.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const [ok, remaining, daily] = await cog.applyVote(guildId, targetId, giverId, delta)
    if (daily) {
      await interaction.response.sendMessage({ embeds: [embed("Out of Reps", `You've used all **${DAILY_LIMIT}** reps for today. Come back tomorrow.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (!ok) {
      const mins = Math.floor(remaining / 60)
      const secs = Math.floor(remaining % 60)
      await interaction.response.sendMessage({ embeds: [embed("Slow Down", `You already gave rep to <@${giverId}> recently. Try again in **${mins}m ${secs}s**.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    plusBtn.disabled = true
    minusBtn.disabled = true
    const word = delta > 0 ? "+1" : "-1"
    await interaction.response.editMessage({ embeds: [card.toLayout()] })
    await interaction.followup.send({ embeds: [embed("Rep Back", `You gave **${word}** rep back to <@${giverId}>.`, { color: delta > 0 ? SUCCESS : WARNING }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
  }
  plusBtn.callback = (i: any) => handleRepBack(i, 1)
  minusBtn.callback = (i: any) => handleRepBack(i, -1)
  const view = {
    children: [
      { type: "TextDisplay", content: `<@${targetId}>` },
      card.toLayout(),
      { type: "ActionRow", components: [plusBtn, minusBtn] },
    ],
  }
  await message.channel.send({ embeds: [card.toLayout()], allowedMentions: SAFE_MENTIONS })
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Respect(bot)
  await cog.setup()
}
