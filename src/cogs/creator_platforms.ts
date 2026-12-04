import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class CreatorPlatforms extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".creator")) return
      if (!message.guild) return
      await message.channel.send({ embeds: [embed("Creator Integration", "Creator upload alerts.", { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CreatorPlatforms(bot)
  await cog.setup()
}
