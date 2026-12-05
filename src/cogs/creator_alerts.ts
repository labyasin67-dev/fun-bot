import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout } from "../utils"
import { Message, TextChannel, GuildMember } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export class CreatorAlerts extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".creatoralerts") && !message.content.startsWith(".calerts")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]

      if (!sub) {
        await channelSend(message.channel, embed(
          "Creator Alerts",
          "Get notified when creators you follow go live or post.\n\n"
          + "\u2022 `.creatoralerts enable <platform>` \u2014 turn on alerts\n"
          + "\u2022 `.creatoralerts disable <platform>` \u2014 turn off alerts\n"
          + "\u2022 `.creatoralerts list` \u2014 show your alert subscriptions\n"
          + "\u2022 `.creatoralerts channel <#channel>` \u2014 set where alerts are posted",
          { color: COLOR },
        ).toLayout())
        return
      }

      if (!message.member.permissions.has("ManageGuild")) {
        await channelSend(message.channel, embed("Permission denied", "You need Manage Server permission.", { color: DANGER }).toLayout())
        return
      }

      const platform = args[2] ?? ""

      if (sub === "enable") {
        await this.enableAlert(message, platform)
      } else if (sub === "disable") {
        await this.disableAlert(message, platform)
      } else if (sub === "list") {
        await this.listAlerts(message)
      } else if (sub === "channel") {
        await this.setChannel(message)
      } else {
        await channelSend(message.channel, textLayout("Unknown `.creatoralerts` subcommand."))
      }
    })
  }

  private async enableAlert(message: Message, platform: string): Promise<void> {
    if (!message.guild) return
    const key = platform.toLowerCase().trim()
    const hasLink = await this.bot.db.hasCreatorPlatform(Number(message.guild.id), Number(message.author.id), key)
    if (!hasLink) {
      await channelSend(message.channel, embed("Not linked", "Link " + platform + " first with \`.creator add " + platform + "\`.", { color: DANGER }).toLayout())
      return
    }
    await this.bot.db.enableCreatorAlert(Number(message.guild.id), Number(message.author.id), key)
    await channelSend(message.channel, embed("Alerts enabled", platform + " alerts enabled.", { color: SUCCESS }).toLayout())
  }

  private async disableAlert(message: Message, platform: string): Promise<void> {
    if (!message.guild) return
    const key = platform.toLowerCase().trim()
    await this.bot.db.disableCreatorAlert(Number(message.guild.id), Number(message.author.id), key)
    await channelSend(message.channel, embed("Alerts disabled", platform + " alerts disabled.", { color: SUCCESS }).toLayout())
  }

  private async listAlerts(message: Message): Promise<void> {
    if (!message.guild) return
    const alerts = await this.bot.db.getCreatorAlerts(Number(message.guild.id), Number(message.author.id)) ?? []
    if (!alerts.length) {
      await channelSend(message.channel, embed("No alerts", "You have no creator alert subscriptions.", { color: COLOR }).toLayout())
      return
    }
    const lines = alerts.map((a: any) => "\u2022 " + a.platform + " \u2014 " + (a.enabled ? "\u{1F7E2} on" : "\u{1F534} off")).join("\n")
    await channelSend(message.channel, embed("Your creator alerts", lines, { color: COLOR }).toLayout())
  }

  private async setChannel(message: Message): Promise<void> {
    if (!message.guild) return
    const chMatch = message.content.match(/<#(\d+)>/)
    if (!chMatch) {
      await channelSend(message.channel, embed("Invalid channel", "Mention a channel like \`.creatoralerts channel #alerts\`.", { color: DANGER }).toLayout())
      return
    }
    await this.bot.db.setCreatorAlertChannel(Number(message.guild.id), Number(chMatch[1]))
    await channelSend(message.channel, embed("Alert channel set", "Creator alerts will be posted in <#" + chMatch[1] + ">.", { color: SUCCESS }).toLayout())
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CreatorAlerts(bot)
  cog.setup()
}
