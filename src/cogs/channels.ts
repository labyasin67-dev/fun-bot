import { Events, Guild, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING } from "../utils"

export const FEATURES: Record<string, string> = {
  alts: "Alt-account alerts",
  modlog: "Moderation log (ban, kick, timeout, warn, purge)",
  levelups: "Level-up announcements",
  welcome: "Welcome messages",
  games: "Games (commands only work in these channels once set)",
  counting: "Counting",
  anonymous: "Anonymous — messages re-posted as Anonymous User #XXXX (locked fake profile)",
  troll: "Troll — trolled members' messages are transformed only in these channels (empty = everywhere)",
}

export const ALIASES: Record<string, string> = {
  alt: "alts", alert: "alts", alerts: "alts", audit: "alts",
  mod: "modlog", mods: "modlog", modlogs: "modlog", log: "modlog", logs: "modlog",
  level: "levelups", levelup: "levelups", levels: "levelups",
  game: "games", count: "counting",
  anon: "anonymous", anons: "anonymous",
  anonchannel: "anonymous", anonymouschannel: "anonymous", anonymouschannels: "anonymous",
  troll: "troll", trolls: "troll",
}

export const MULTI_FEATURES = new Set(["games", "anonymous", "troll"])

export const GAME_COMMANDS = new Set([
  "games", "uno", "rps", "wyr", "tod", "truth", "dare", "eightball",
  "buttonhunt", "diceduel", "backwards", "scramble", "celebrity", "landmark", "gtl",
  "pattern", "capital", "redlight", "missingemoji", "sequencehunt", "colorhunt",
  "emojieq", "flag", "reaction", "language", "word", "nickname", "trivia", "hilo",
])

export function normalizeFeature(raw: string): string | null {
  const key = raw.trim().toLowerCase()
  if (key in FEATURES) return key
  return ALIASES[key] ?? null
}

export function formatChannelList(guild: Guild, channelIds: number[]): string {
  if (!channelIds.length) return "Not set"
  const parts: string[] = []
  for (const channelId of channelIds) {
    const channel = guild.channels.cache.get(String(channelId))
    parts.push(channel ? channel.toString() : `#${channelId} (deleted)`)
  }
  return parts.join(", ")
}

export async function postModlog(bot: any, guild: Guild, title: string, description: string, color: number = COLOR): Promise<void> {
  try {
    await bot.db.addModLog(guild.id, title, description)
  } catch {}
  const channelId = await bot.db.getFeatureChannel(guild.id, "modlog")
  if (!channelId) return
  const channel = guild.channels.cache.get(channelId) as TextChannel | undefined
  if (!channel) return
  try {
    await channel.send({ embeds: [embed(title, description, { color }).toLayout()] })
  } catch {}
}

export class ChannelAssignments extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".setchannel") && !message.content.startsWith(".removechannel") && !message.content.startsWith(".channels")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("ManageGuild")) return

      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]

      if (cmd === "setchannel") {
        const feature = args[1]
        const channelArg = args.slice(2).join(" ")
        const key = normalizeFeature(feature ?? "")
        if (!key) {
          const names = Object.keys(FEATURES).map((n) => `\`${n}\``).join(", ")
          await message.channel.send({ embeds: [embed("Unknown Feature", `Use one of: ${names}.`, { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const raw = channelArg.trim()
        if (raw.toLowerCase() === "none" || raw.toLowerCase() === "off" || raw.toLowerCase() === "clear" || raw.toLowerCase() === "disable" || raw.toLowerCase() === "reset") {
          if (key === "counting") {
            await this.bot.db.updateSettings(message.guild.id, { counting_next: 1, counting_last_user: null })
          }
          await this.bot.db.setFeatureChannel(message.guild.id, key, null)
          await message.channel.send({ embeds: [embed("Channel Cleared", `**${key}** is no longer assigned to a channel.`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const channelMatch = raw.match(/<#(\d+)>/)
        if (!channelMatch) {
          await message.channel.send({ embeds: [embed("Invalid Channel", "Mention a text channel, or type `none` to clear the assignment.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        const channelId = Number(channelMatch[1])
        const channel = message.guild.channels.cache.get(channelId)
        if (!channel || channel.type !== 0) {
          await message.channel.send({ embeds: [embed("Invalid Channel", "Mention a text channel, or type `none` to clear the assignment.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (MULTI_FEATURES.has(key)) {
          const added = await this.bot.db.addFeatureChannel(message.guild.id, key, channelId)
          if (!added) {
            await message.channel.send({ embeds: [embed("Already Set", `${channel.toString()} is already a **${key}** channel.`, { color: WARNING }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
            return
          }
          const allIds = await this.bot.db.getFeatureChannels(message.guild.id, key)
          let extra = ""
          if (key === "anonymous") {
            try {
              const anonCog = this.bot.cogModules.get("Anonymous")
              if (anonCog && anonCog._ensureControlMessage) await anonCog._ensureControlMessage(channel as TextChannel)
            } catch {}
            extra = "\n\n👻 This channel is now anonymous."
          }
          await message.channel.send({ embeds: [embed("Channel Added", `Added ${channel.toString()} as a **${key}** channel.\nCurrent: ${formatChannelList(message.guild, allIds)}\nUse .removechannel ${key} ${channel.toString()} to remove one.${extra}`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        let extra = ""
        if (key === "counting") {
          const existing = await this.bot.db.getFeatureChannel(message.guild.id, "counting")
          if (!existing) {
            await this.bot.db.updateSettings(message.guild.id, { counting_next: 1, counting_last_user: null })
            extra = " Start at 1."
          }
        }
        await this.bot.db.setFeatureChannel(message.guild.id, key, channelId)
        await message.channel.send({ embeds: [embed("Channel Set", `**${key}** will use ${channel.toString()}.${extra}`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
      } else if (cmd === "removechannel") {
        const feature = args[1]
        const key = normalizeFeature(feature ?? "")
        if (!key) {
          const names = Object.keys(FEATURES).map((n) => `\`${n}\``).join(", ")
          await message.channel.send({ embeds: [embed("Unknown Feature", `Use one of: ${names}.`, { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (MULTI_FEATURES.has(key) && !args[2]) {
          await message.channel.send({ embeds: [embed("Channel Required", `Use .removechannel ${key} #channel to remove one ${key} channel, or .setchannel ${key} none to clear them all.`, { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (key === "counting" && !args[2]) {
          await this.bot.db.updateSettings(message.guild.id, { counting_next: 1, counting_last_user: null })
        }
        const channelMatch = args[2]?.match(/<#(\d+)>/)
        const channelId = channelMatch ? Number(channelMatch[1]) : null
        const removed = await this.bot.db.removeFeatureChannel(message.guild.id, key, channelId ?? undefined)
        if (!removed) {
          await message.channel.send({ embeds: [embed("Nothing to Remove", channelId ? "That channel isn't assigned to that feature." : `**${key}** has no channel set.`, { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        if (MULTI_FEATURES.has(key)) {
          const remaining = await this.bot.db.getFeatureChannels(message.guild.id, key)
          const leftover = formatChannelList(message.guild, remaining)
          await message.channel.send({ embeds: [embed("Channel Removed", `Removed that channel from **${key}**.\nCurrent: ${leftover}`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
          return
        }
        await message.channel.send({ embeds: [embed("Channel Cleared", `**${key}** is no longer assigned to a channel.`, { color: SUCCESS }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
      } else if (cmd === "channels") {
        const assigned = await this.bot.db.listFeatureChannels(message.guild.id)
        const lines: string[] = []
        for (const [key, label] of Object.entries(FEATURES)) {
          lines.push(`• **${key}** — ${formatChannelList(message.guild, assigned[key] ?? [])}\n  _${label}_`)
        }
        const channelsDesc = [
          lines.join("\n"),
          "",
          "Use .setchannel <feature> #channel to assign, or .setchannel <feature> none to clear.",
          ".setwelcome, .setlevelchannel, .setcounting and .altconfig channel stay in sync.",
          "Anonymous channels re-post every message via a locked webhook profile — see the Channels page on the dashboard.",
          "Troll effects only transform messages in troll channels, if any are set (.setchannel troll #channel).",
        ].join("\n")
        await message.channel.send({ embeds: [embed("Feature Channels", channelsDesc, { color: COLOR }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new ChannelAssignments(bot)
  await cog.setup()
}
