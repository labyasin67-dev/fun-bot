import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER } from "../utils"

export class HelpCog extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".help")) return
      if (!message.guild) return
      await message.channel.send({ embeds: [embed("Help", "Use `.games`, `.ticket`, `.premium`, etc.", { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new HelpCog(bot)
  await cog.setup()
}
