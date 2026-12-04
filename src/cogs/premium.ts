import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class PremiumCog extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".premium")) return
      if (!message.guild) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "status") {
        try {
          const sub = await this.bot.db.getSubscriptionForGuild(message.guild.id)
          await message.channel.send({ embeds: [embed("Premium Status", sub ? `Plan: ${sub.plan}\nStatus: ${sub.status}` : "Not subscribed.", { color: sub ? SUCCESS : DANGER }).toEmbed()] })
        } catch { await message.channel.send({ embeds: [embed("Premium Status", "Error checking status.", { color: DANGER }).toEmbed()] }) }
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new PremiumCog(bot)
  await cog.setup()
}
