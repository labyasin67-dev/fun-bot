import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class Packages extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".package")) return
      if (!message.guild) return
      await message.channel.send({ embeds: [embed("Packages", "Premium packages.", { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Packages(bot)
  await cog.setup()
}
