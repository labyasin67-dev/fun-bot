import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class WordBank extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".word")) return
      if (!message.guild) return
      await message.channel.send({ embeds: [embed("Word Game", "Word game commands.", { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new WordBank(bot)
  await cog.setup()
}
