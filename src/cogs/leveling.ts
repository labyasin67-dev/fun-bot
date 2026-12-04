import { Events, Guild, User, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, levelFromXp, levelProgress, progressBar, formatDuration, xpForLevel } from "../utils"
import { postModlog } from "./channels"

const MESSAGE_COOLDOWN = 60
const MESSAGE_XP_MIN = 15
const MESSAGE_XP_MAX = 25
const VOICE_XP_PER_MINUTE = 10
const VOICE_TICK_SECONDS = 60

export class Leveling extends BaseCog {
  private _awarding: Set<string> = new Set()
  private voiceTimer: NodeJS.Timeout | null = null

  setup(): void {
    this.startVoiceLoop()

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild || !message.content) return
      if (this.isLevelsOff(message.guild.id)) return
      const countingId = await this.bot.db.getFeatureChannel(message.guild.id, "counting")
      if (countingId === message.channel.id) return
      const now = Date.now() / 1000
      const memberRow = await this.bot.db.ensureMember(message.guild.id, message.author.id)
      if (now - (Number(memberRow.last_message_xp ?? 0)) < MESSAGE_COOLDOWN) return
      const amount = Math.floor(Math.random() * (MESSAGE_XP_MAX - MESSAGE_XP_MIN + 1)) + MESSAGE_XP_MIN
      const [oldXp, newXp] = await this.bot.db.addXp(message.guild.id, message.author.id, amount, now * 1000)
      await this.handleLevelUp(message.guild, message.author, message.channel, oldXp, newXp)
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".rank") && !message.content.startsWith(".leaderboard") && !message.content.startsWith(".voicetime") && !message.content.startsWith(".voiceleaderboard") && !message.content.startsWith(".setlevelchannel") && !message.content.startsWith(".levelrole") && !message.content.startsWith(".addxp") && !message.content.startsWith(".removexp") && !message.content.startsWith(".setxp") && !message.content.startsWith(".setlvl")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]

      if (cmd === "rank") {
        if (this.isLevelsOff(message.guild.id)) {
          await message.channel.send({ embeds: [embed("Levelling is off", "Levelling is turned off in this server.", { color: WARNING }).toLayout()] })
          return
        }
        const target = message.mentions.members?.first() ?? message.member
        const row = await this.bot.db.ensureMember(message.guild.id, target.id)
        const xp = Number(row.xp)
        const voiceSeconds = Number(row.voice_seconds)
        const { level, into, needed } = levelProgress(xp)
        const rank = await this.bot.db.xpRank(message.guild.id, target.id)
        const voiceRank = await this.bot.db.voiceRank(message.guild.id, target.id)
        const bar = progressBar(into, needed)
        const card = embed(`${target.displayName}'s rank`, null, { color: COLOR })
        card.setThumbnail(target.user.displayAvatarURL() ?? null)
        card.addField("Level", `**${level}**`, true)
        card.addField("Rank", `**#${rank}**`, true)
        card.addField("XP", `**${xp.toLocaleString()}**`, true)
        card.addField("Progress", `${bar} ${into.toLocaleString()}/${needed.toLocaleString()}`, false)
        card.addField("Voice time", formatDuration(voiceSeconds), true)
        card.addField("Voice rank", `**#${voiceRank}**`, true)
        await message.channel.send({ embeds: [card.toLayout()] })
      } else if (cmd === "leaderboard") {
        if (this.isLevelsOff(message.guild.id)) {
          await message.channel.send({ embeds: [embed("Levelling is off", "Levelling is turned off in this server.", { color: WARNING }).toLayout()] })
          return
        }
        const rows = await this.bot.db.topXp(message.guild.id, 10)
        if (!rows.length) {
          await message.channel.send({ embeds: [embed("Leaderboard", "No one has earned XP yet. Chat or hop in voice to get started.", { color: COLOR }).toLayout()] })
          return
        }
        const medals: Record<number, string> = { 1: "🥇", 2: "🥈", 3: "🥉" }
        const lines = rows.map((row: any, i: number) => {
          const member = message.guild.members.cache.get(String(row.user_id))
          const name = member?.displayName ?? `User ${row.user_id}`
          const level = levelFromXp(Number(row.xp))
          const medal = medals[i + 1] ?? `\`${i + 1}.\``
          return `${medal} **${name}** — level ${level} · ${Number(row.xp).toLocaleString()} XP`
        })
        await message.channel.send({ embeds: [embed("XP Leaderboard", lines.join("\n"), { color: COLOR }).toLayout()] })
      } else if (cmd === "voicetime") {
        if (this.isLevelsOff(message.guild.id)) {
          await message.channel.send({ embeds: [embed("Levelling is off", "Levelling is turned off in this server.", { color: WARNING }).toLayout()] })
          return
        }
        const target = message.mentions.members?.first() ?? message.member
        const row = await this.bot.db.ensureMember(message.guild.id, target.id)
        const seconds = Number(row.voice_seconds)
        const rank = await this.bot.db.voiceRank(message.guild.id, target.id)
        await message.channel.send({ embeds: [embed(`${target.displayName}'s Voice Time`, `**${formatDuration(seconds)}** in voice (counted when not alone, AFK, or self-deafened).\nVoice rank: **#${rank}**`, { color: COLOR }).toLayout()] })
      } else if (cmd === "voiceleaderboard") {
        if (this.isLevelsOff(message.guild.id)) {
          await message.channel.send({ embeds: [embed("Levelling is off", "Levelling is turned off in this server.", { color: WARNING }).toLayout()] })
          return
        }
        const rows = await this.bot.db.topVoice(message.guild.id, 10)
        if (!rows.length || rows.every((r: any) => Number(r.voice_seconds) === 0)) {
          await message.channel.send({ embeds: [embed("Voice Leaderboard", "No voice time has been tracked yet.", { color: COLOR }).toLayout()] })
          return
        }
        const medals: Record<number, string> = { 1: "🥇", 2: "🥈", 3: "🥉" }
        const lines = rows.map((row: any, i: number) => {
          if (Number(row.voice_seconds) <= 0) return ""
          const member = message.guild.members.cache.get(String(row.user_id))
          const name = member?.displayName ?? `User ${row.user_id}`
          const medal = medals[i + 1] ?? `\`${i + 1}.\``
          return `${medal} **${name}** — ${formatDuration(Number(row.voice_seconds))}`
        }).filter(Boolean)
        await message.channel.send({ embeds: [embed("Voice Leaderboard", lines.join("\n"), { color: COLOR }).toLayout()] })
      } else if (cmd === "setlevelchannel") {
        if (!message.member.permissions.has("ManageGuild")) return
        const channelMatch = args[1]?.match(/<#(\d+)>/)
        const channelId = channelMatch ? Number(channelMatch[1]) : null
        await this.bot.db.setFeatureChannel(message.guild.id, "levelups", channelId)
        if (channelId) {
          const channel = message.guild.channels.cache.get(channelId)
          await message.channel.send({ embeds: [embed("Level-up Channel Set", `Level-ups will be posted in ${channel?.toString()}.`, { color: SUCCESS }).toLayout()] })
        } else {
          await message.channel.send({ embeds: [embed("Level-up Channel Cleared", "Level-ups from chatting will be posted in the same channel.", { color: SUCCESS }).toLayout()] })
        }
      } else if (cmd === "levelrole") {
        const sub = args[1]
        if (!message.member.permissions.has("ManageRoles")) return
        if (sub === "add") {
          const level = Number(args[2])
          const role = message.mentions.roles.first()
          if (!level || level < 1 || level > 1000 || !role) {
            await message.channel.send({ embeds: [embed("Invalid", "Usage: `.levelrole add <level> @role`", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
            return
          }
          await this.bot.db.setLevelRole(message.guild.id, level, role.id)
          await message.channel.send({ embeds: [embed("Level Role Set", `${role.toString()} will be given at **level ${level}**.`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        } else if (sub === "remove") {
          const level = Number(args[2])
          if (!level) {
            await message.channel.send({ embeds: [embed("Invalid", "Usage: `.levelrole remove <level>`", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
            return
          }
          const ok = await this.bot.db.removeLevelRole(message.guild.id, level)
          if (!ok) {
            await message.channel.send({ embeds: [embed("Nothing to Remove", `There is no level role at level ${level}.`, { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
            return
          }
          await message.channel.send({ embeds: [embed("Level Role Removed", `No role will be granted at level ${level} any more.`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        } else if (sub === "list") {
          const rows = await this.bot.db.levelRoles(message.guild.id)
          if (!rows.length) {
            await message.channel.send({ embeds: [embed("Level Roles", "None set. A mod can add some with `.levelrole add`.", { color: COLOR }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
            return
          }
          const lines = rows.map((row: any) => {
            const role = message.guild.roles.cache.get(row.role_id)
            const mention = role?.toString() ?? `\`${row.role_id}\` (deleted)`
            return `Level **${row.level}** — ${mention}`
          })
          await message.channel.send({ embeds: [embed("Level Roles", lines.join("\n"), { color: COLOR }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        } else {
          await message.channel.send({ embeds: [embed("Level Roles", "• `.levelrole add <level> @role` — grant a role at that level\n• `.levelrole remove <level>` — stop granting it\n• `.levelrole list` — show the current rewards", { color: COLOR }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        }
      } else if (cmd === "addxp") {
        if (!message.member.permissions.has("ManageGuild")) return
        const target = message.mentions.members?.first()
        const amount = Number(args[2])
        if (!target || target.user.bot) {
          await message.channel.send({ embeds: [embed("Can't do that", "Bots don't earn XP.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (!amount || amount <= 0 || amount > 1_000_000) {
          await message.channel.send({ embeds: [embed("Invalid Amount", "Amount must be between 1 and 1,000,000.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const [old, newXp] = await this.bot.db.addXp(message.guild.id, target.id, amount)
        if (newXp > old) await this.handleLevelUp(message.guild, target, message.channel, old, newXp)
        const { level } = levelProgress(newXp)
        await message.channel.send({ embeds: [embed("XP Added", `${target.toString()}: **${old.toLocaleString()}** → **${newXp.toLocaleString()}** XP · Level **${level}**`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: true, repliedUser: false } })
        await postModlog(this.bot, message.guild, "XP Added", `**Staff:** ${message.member.toString()}\n**Target:** ${target.toString()} (\`${target.id}\`)\n**Old:** ${old.toLocaleString()} → **New:** ${newXp.toLocaleString()}`, SUCCESS)
      } else if (cmd === "removexp") {
        if (!message.member.permissions.has("ManageGuild")) return
        const target = message.mentions.members?.first()
        const amount = Number(args[2])
        if (!target || target.user.bot) {
          await message.channel.send({ embeds: [embed("Can't do that", "Bots don't earn XP.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (!amount || amount <= 0 || amount > 1_000_000) {
          await message.channel.send({ embeds: [embed("Invalid Amount", "Amount must be between 1 and 1,000,000.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const row = await this.bot.db.ensureMember(message.guild.id, target.id)
        const oldXp = Number(row.xp)
        const newXp = Math.max(0, oldXp - amount)
        const [, setXp] = await this.bot.db.setXp(message.guild.id, target.id, newXp)
        const { level } = levelProgress(setXp)
        await message.channel.send({ embeds: [embed("XP Removed", `${target.toString()}: **${oldXp.toLocaleString()}** → **${setXp.toLocaleString()}** XP · Level **${level}**`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: true, repliedUser: false } })
        await postModlog(this.bot, message.guild, "XP Removed", `**Staff:** ${message.member.toString()}\n**Target:** ${target.toString()} (\`${target.id}\`)\n**Old:** ${oldXp.toLocaleString()} → **New:** ${setXp.toLocaleString()}`, WARNING)
      } else if (cmd === "setxp") {
        if (!message.member.permissions.has("ManageGuild")) return
        const target = message.mentions.members?.first()
        const amount = Number(args[2])
        if (!target || target.user.bot) {
          await message.channel.send({ embeds: [embed("Can't do that", "Bots don't earn XP.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (!amount || amount < 0 || amount > 1_000_000) {
          await message.channel.send({ embeds: [embed("Invalid Amount", "Amount must be between 0 and 1,000,000.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const [old, newXp] = await this.bot.db.setXp(message.guild.id, target.id, amount)
        if (newXp > old) await this.handleLevelUp(message.guild, target, message.channel, old, newXp)
        const { level } = levelProgress(newXp)
        await message.channel.send({ embeds: [embed("XP Set", `${target.toString()}: **${old.toLocaleString()}** → **${newXp.toLocaleString()}** XP · Level **${level}**`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: true, repliedUser: false } })
        await postModlog(this.bot, message.guild, "XP Set", `**Staff:** ${message.member.toString()}\n**Target:** ${target.toString()} (\`${target.id}\`)\n**Old:** ${old.toLocaleString()} → **New:** ${newXp.toLocaleString()}`, SUCCESS)
      } else if (cmd === "setlvl") {
        if (!message.member.permissions.has("ManageGuild")) return
        const target = message.mentions.members?.first()
        const level = Number(args[2])
        if (!target || target.user.bot) {
          await message.channel.send({ embeds: [embed("Can't do that", "Bots don't earn levels.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (!level || level < 0 || level > 1000) {
          await message.channel.send({ embeds: [embed("Invalid Level", "Level must be between 0 and 1000.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const targetXp = xpForLevel(level)
        const [old, newXp] = await this.bot.db.setXp(message.guild.id, target.id, targetXp)
        if (newXp > old) await this.handleLevelUp(message.guild, target, message.channel, old, newXp)
        const oldLevel = levelFromXp(old)
        const { level: newLevel } = levelProgress(newXp)
        await message.channel.send({ embeds: [embed("Level Set", `${target.toString()}: level **${oldLevel}** → **${newLevel}** (${newXp.toLocaleString()} XP)`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: true, repliedUser: false } })
        await postModlog(this.bot, message.guild, "Level Set", `**Staff:** ${message.member.toString()}\n**Target:** ${target.toString()} (\`${target.id}\`)\n**Level:** ${newLevel}`, SUCCESS)
      }
    })
  }

  isLevelsOff(guildId: number): boolean {
    return Boolean((this.bot as any).levelsOffGuilds?.has(guildId))
  }

  async handleLevelUp(guild: Guild, user: User, originChannel: any, oldXp: number, newXp: number): Promise<void> {
    if (this.isLevelsOff(Number(guild.id))) return
    const oldLevel = levelFromXp(oldXp)
    const newLevel = levelFromXp(newXp)
    if (newLevel <= oldLevel) return
    const member = guild.members.cache.get(user.id)
    if (member) await this.syncLevelRoles(member, newLevel)
    const levelupId = await this.bot.db.getFeatureChannel(Number(guild.id), "levelups")
    let channel: any = originChannel
    if (levelupId) {
      const found = guild.channels.cache.get(String(levelupId))
      if (found && found.isTextBased()) channel = found
    }
    if (!channel) return
    const card = embed("Level Up!", `${user.toString()} reached **level ${newLevel}**!`, { color: SUCCESS })
    try {
      await channel.send({ embeds: [card.toLayout()] })
    } catch {}
  }

  async syncLevelRoles(member: any, level: number): Promise<void> {
    const rows = await this.bot.db.levelRoles(member.guild.id)
    if (!rows.length || !member.guild.members.me) return
    const toAdd: any[] = []
    for (const row of rows) {
      if (Number(row.level) > level) continue
      const role = member.guild.roles.cache.get(row.role_id)
      if (!role || member.roles.cache.has(role.id) || role.position >= member.guild.members.me.roles.highest.position || role.managed) continue
      toAdd.push(role)
    }
    if (toAdd.length) {
      try { await member.roles.add(toAdd, "Level role") } catch {}
    }
  }

  private startVoiceLoop(): void {
    this.voiceTimer = setInterval(async () => {
      try {
        for (const guild of this.bot.guilds.cache.values()) {
          if (this.isLevelsOff(Number(guild.id))) continue
          for (const channel of guild.channels.cache.values()) {
            if (channel.type !== 2) continue
            const humans = channel.members.filter((m) => !m.user.bot)
            if (humans.size < 2) continue
            if (guild.afkChannelId && channel.id === guild.afkChannelId) continue
            for (const member of humans.values()) {
              const state = member.voice
              if (!state || state.selfDeaf) continue
              if (!state.channelId || state.channelId !== channel.id) continue
              const key = `${guild.id}:${member.id}`
              if (this._awarding.has(key)) continue
              this._awarding.add(key)
              try {
                const [oldXp, newXp] = await this.bot.db.addVoiceXpAndSeconds(Number(guild.id), Number(member.user.id), VOICE_XP_PER_MINUTE, VOICE_TICK_SECONDS)
                await this.handleLevelUp(guild, member.user, null, oldXp, newXp)
              } catch {}
              finally { this._awarding.delete(key) }
            }
          }
        }
      } catch {}
    }, VOICE_TICK_SECONDS * 1000)
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Leveling(bot)
  await cog.setup()
}
