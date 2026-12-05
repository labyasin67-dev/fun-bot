import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout } from "../utils"
import { Message, TextChannel, GuildMember } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

const PLATFORM_LOGOS: Record<string, string> = {
  youtube: "\u{1F39A}\u{FE0F}",
  twitch: "\u{1F68E}",
  tiktok: "\u{1F3A7}",
  twitter: "\u{1F447}",
  x: "\u{1F6D2}",
  discord: "\u{1F682}",
  instagram: "\u{1F4F8}",
  facebook: "\u{1F4DD}",
  snapchat: "\u{1F4F2}",
  kick: "\u{1F696}",
  github: "\u{1F41A}",
  patreon: "\u{1F4B3}",
  ko_fi: "\u{2615}",
}

export class CreatorPlatforms extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".creator")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]
      const platform = args[2] ?? ""

      if (!sub) {
        await channelSend(message.channel, embed(
          "Creator Integration",
          "Connect your social platforms so followers get notified when you post/live.\n\n"
          + "\u2022 `.creator add <platform>` \u2014 link your channel\n"
          + "\u2022 `.creator remove <platform>` \u2014 unlink a platform\n"
          + "\u2022 `.creator list` \u2014 show your linked platforms\n\n"
          + "Platforms: YouTube, Twitch, TikTok, X, Discord, Instagram, Facebook, Snapchat, Kick, GitHub, Patreon, Ko-fi",
          { color: COLOR },
        ).toLayout())
        return
      }

      if (!message.member.permissions.has("ManageGuild")) {
        await channelSend(message.channel, embed("Permission denied", "You need Manage Server permission.", { color: DANGER }).toLayout())
        return
      }

      if (sub === "add") {
        await this.addPlatform(message, platform)
      } else if (sub === "remove") {
        await this.removePlatform(message, platform)
      } else if (sub === "list") {
        await this.listPlatforms(message)
      } else {
        await channelSend(message.channel, textLayout("Unknown `.creator` subcommand. Use `.creator`, `.creator add <platform>`, `.creator remove <platform>`, or `.creator list`."))
      }
    })
  }

  private async addPlatform(message: Message, platform: string): Promise<void> {
    if (!message.guild) return
    const key = platform.toLowerCase().trim()
    if (!(key in PLATFORM_LOGOS)) {
      await channelSend(message.channel, embed("Unknown platform", "I don't know platform `" + platform + "`.", { color: DANGER }).toLayout())
      return
    }
    const existing = await this.bot.db.getCreatorPlatform(Number(message.guild.id), Number(message.author.id))
    if (existing?.some((p: any) => p.platform === key)) {
      await channelSend(message.channel, embed("Already linked", "You already have " + PLATFORM_LOGOS[key] + " **" + platform + "** linked. Remove it first with \`.creator remove " + platform + "\`.", { color: WARNING }).toLayout())
      return
    }
    const maxLinks = await this.bot.db.maxCreatorLinks(Number(message.guild.id), Number(message.author.id))
    const count = await this.bot.db.countCreatorLinks(Number(message.guild.id), Number(message.author.id))
    if (maxLinks !== null && count >= maxLinks) {
      await channelSend(message.channel, embed("Limit reached", "You can only link " + maxLinks + " platforms per server. Remove one first.", { color: WARNING }).toLayout())
      return
    }
    await this.bot.db.addCreatorPlatform(Number(message.guild.id), Number(message.author.id), key, platform)
    await channelSend(message.channel, embed("Platform linked", PLATFORM_LOGOS[key] + " " + platform + " linked successfully. Use \`.creator list\` to see your platforms.", { color: SUCCESS }).toLayout())
  }

  private async removePlatform(message: Message, platform: string): Promise<void> {
    if (!message.guild) return
    const key = platform.toLowerCase().trim()
    if (!(key in PLATFORM_LOGOS)) {
      await channelSend(message.channel, embed("Unknown platform", "I don't know platform `" + platform + "`.", { color: DANGER }).toLayout())
      return
    }
    const ok = await this.bot.db.removeCreatorPlatform(Number(message.guild.id), Number(message.author.id), key)
    if (!ok) {
      await channelSend(message.channel, embed("Not linked", "You don't have " + platform + " linked.", { color: WARNING }).toLayout())
      return
    }
    await channelSend(message.channel, embed("Platform removed", PLATFORM_LOGOS[key] + " " + platform + " unlinked.", { color: SUCCESS }).toLayout())
  }

  private async listPlatforms(message: Message): Promise<void> {
    if (!message.guild) return
    const links = await this.bot.db.getCreatorPlatform(Number(message.guild.id), Number(message.author.id)) ?? []
    if (!links.length) {
      await channelSend(message.channel, embed("No platforms", "You haven't linked any platforms yet. Use `.creator add <platform>`.", { color: COLOR }).toLayout())
      return
    }
    const lines = links.map((p: any) => (PLATFORM_LOGOS[p.platform] ?? "\u2753") + " **" + p.platform + "** \u2014 `" + (p.handle ?? p.username) + "`").join("\n")
    await channelSend(message.channel, embed("Your creator platforms", lines, { color: COLOR }).toLayout())
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CreatorPlatforms(bot)
  cog.setup()
}
