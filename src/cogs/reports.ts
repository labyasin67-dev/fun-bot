import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS, DANGER } from "../utils"

export class Reports extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".report")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const target = message.mentions.members?.first()
      const reason = args.slice(1).join(" ") || "No reason provided"
      try {
        const ticketId = await this.bot.db.createReportTicket({ guildId: message.guild.id, reporterId: message.author.id, reporterName: message.author.username, reportedUserId: target?.id, reportedName: target?.user.username, reason })
        await message.channel.send({ embeds: [embed("Report Filed", `Report #${ticketId} for ${target?.toString() ?? "unknown"}.\nReason: ${reason}`, { color: SUCCESS }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Reports(bot)
  await cog.setup()
}
