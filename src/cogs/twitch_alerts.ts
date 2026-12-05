import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout } from "../utils"
import { Message, TextChannel, GuildMember } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export class TwitchAlerts extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".twitch")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]
      const channel = args[2] ?? ""

      if (!sub) {
        await channelSend(message.channel, embed(
          "Twitch Alerts",
          "Post live alerts when streamers you follow go live.\n\n"
          + "\u2022 `.twitch enable` \u2014 enable Twitch alerts for this server\n"
          + "\u2022 `.twitch disable` \u2014 disable Twitch alerts\n"
          + "\u2022 `.twitch channel <#channel>` \u2014 set the alert channel\n"
          + "\u2022 `.twitch add <streamer>` \u2014 add a streamer to track\n"
          + "\u2022 `.twitch remove <streamer>` \u2014 stop tracking a streamer\n"
          + "\u2022 `.twitch list` \u2014 show tracked streamers",
          { color: COLOR },
        ).toLayout())
        return
      }

      if (!message.member.permissions.has("ManageGuild")) {
        await channelSend(message.channel, embed("Permission denied", "You need Manage Server permission.", { color: DANGER }).toLayout())
        return
      }

      if (sub === "enable") {
        await this.enable(message)
      } else if (sub === "disable") {
        await this.disable(message)
      } else if (sub === "channel") {
        await this.setChannel(message, channel)
      } else if (sub === "add") {
        await this.addStreamer(message, channel)
      } else if (sub === "remove") {
        await this.removeStreamer(message, channel)
      } else if (sub === "list") {
        await this.listStreamers(message)
      } else {
        await channelSend(message.channel, textLayout("Unknown `.twitch` subcommand."))
      }
    })
  }

  private async enable(message: Message): Promise<void> {
    if (!message.guild) return
    await this.bot.db.setTwitchEnabled(Number(message.guild.id), true)
    await channelSend(message.channel, embed("Twitch alerts enabled", "Twitch live alerts are now active for this server.", { color: SUCCESS }).toLayout())
  }

  private async disable(message: Message): Promise<void> {
    if (!message.guild) return
    await this.bot.db.setTwitchEnabled(Number(message.guild.id), false)
    await channelSend(message.channel, embed("Twitch alerts disabled", "Twitch live alerts are now off for this server.", { color: SUCCESS }).toLayout())
  }

  private async setChannel(message: Message, channelRef: string): Promise<void> {
    if (!message.guild) return
    const chMatch = channelRef.match(/<#(\d+)>/)
    if (!chMatch) {
      await channelSend(message.channel, embed("Invalid channel", "Mention a channel like \`.twitch channel #alerts\`.", { color: DANGER }).toLayout())
      return
    }
    await this.bot.db.setTwitchChannel(Number(message.guild.id), Number(chMatch[1]))
    await channelSend(message.channel, embed("Twitch alert channel set", "Twitch alerts will be posted in <#" + chMatch[1] + ">.", { color: SUCCESS }).toLayout())
  }

  private async addStreamer(message: Message, streamer: string): Promise<void> {
    if (!message.guild) return
    const slug = streamer.trim().replace(/^@/, "").toLowerCase()
    if (!slug) {
      await channelSend(message.channel, embed("Invalid streamer", "Provide a streamer name.", { color: DANGER }).toLayout())
      return
    }
    const existing = await this.bot.db.getTrackedStreamers(Number(message.guild.id))
    if (existing?.some((s: any) => s.slug === slug)) {
      await channelSend(message.channel, embed("Already tracking", "You're already tracking **" + slug + "**.", { color: WARNING }).toLayout())
      return
    }
    await this.bot.db.addTrackedStreamer(Number(message.guild.id), slug)
    await channelSend(message.channel, embed("Streamer tracked", "Now tracking **" + slug + "**. You'll get an alert when they go live.", { color: SUCCESS }).toLayout())
  }

  private async removeStreamer(message: Message, streamer: string): Promise<void> {
    if (!message.guild) return
    const slug = streamer.trim().replace(/^@/, "").toLowerCase()
    const ok = await this.bot.db.removeTrackedStreamer(Number(message.guild.id), slug)
    if (!ok) {
      await channelSend(message.channel, embed("Not tracking", "You weren't tracking **" + slug + "**.", { color: WARNING }).toLayout())
      return
    }
    await channelSend(message.channel, embed("Streamer removed", "Stopped tracking **" + slug + "**.", { color: SUCCESS }).toLayout())
  }

  private async listStreamers(message: Message): Promise<void> {
    if (!message.guild) return
    const streamers = await this.bot.db.getTrackedStreamers(Number(message.guild.id)) ?? []
    if (!streamers.length) {
      await channelSend(message.channel, embed("No streamers", "You aren't tracking any streamers yet. Use `.twitch add <name>`.", { color: COLOR }).toLayout())
      return
    }
    const lines = streamers.map((s: any) => "\u2022 " + s.slug + " \u2014 " + (s.live ? "\u{1F7E2} live" : "\u{1F534} offline")).join("\n")
    await channelSend(message.channel, embed("Tracked streamers", lines, { color: COLOR }).toLayout())
  }

  async onStreamerLive(guildId: string, streamerSlug: string, streamInfo: { title: string; game: string; viewers: number; startedAt: string; thumbnailUrl: string }): Promise<void> {
    const gid = Number(guildId)
    const enabled = await this.bot.db.isTwitchEnabled(gid)
    if (!enabled) return
    const channelId = await this.bot.db.getTwitchChannel(gid)
    if (!channelId) return
    const guild = this.bot.guilds.cache.get(guildId)
    if (!guild) return
    const channel = guild.channels.cache.get(String(channelId))
    if (!channel || !channel.isTextBased()) return
    const e = embed(
      "\u{1F68E} Live on Twitch!",
      "**" + streamInfo.title + "**\nPlaying: " + streamInfo.game + "\nViewers: " + streamInfo.viewers + "\n\nWatch now: https://twitch.tv/" + streamerSlug,
      { color: COLOR },
    )
    e.setThumbnail(streamInfo.thumbnailUrl)
    e.setAuthor(streamerSlug)
    try { await channel.send(e.toLayout()) } catch {}
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new TwitchAlerts(bot)
  cog.setup()
}
