import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, DANGER, SUCCESS } from "../utils"

export class DangerLevel extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".dangerlvl")) return
      if (!message.guild) return
      const cmd = message.content.slice(1).toLowerCase()
      if (cmd === "dangerlvloff") await message.channel.send({ embeds: [embed("Danger Level", "Disabled.", { color: DANGER }).toEmbed()] })
      else if (cmd === "dangerlvlon") await message.channel.send({ embeds: [embed("Danger Level", "Enabled.", { color: SUCCESS }).toEmbed()] })
      else if (cmd === "dangerlvlreset") await message.channel.send({ embeds: [embed("Danger Level", "Reset.", { color: SUCCESS }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new DangerLevel(bot)
  await cog.setup()
}
