import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"
import { MENU_GAMES, GAME_META } from "./banks"

export class Arcade extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".games")) return
      if (!message.guild) return
      try {
        const disabled = await this.bot.db.disabledGameKeys(message.guild.id)
        const available = MENU_GAMES.filter((g) => !disabled.has(g[0]))
        const desc = available.map((g) => `${g[1]} **${g[2]}** \u2022 .${g[0]}${GAME_META[g[0]]?.players ? ` \u2022 ${GAME_META[g[0]].players}` : ""}`).join("\n")
        await message.channel.send({ embeds: [embed("Games", desc || "No games available.", { color: COLOR }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Arcade(bot)
  await cog.setup()
}
