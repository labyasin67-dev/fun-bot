import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class GameUI extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".gui")) return
      if (!message.guild) return
      await message.channel.send({ embeds: [embed("Game UI", "Game UI.", { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new GameUI(bot)
  await cog.setup()
}
