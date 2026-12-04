import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class Arcade extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".games")) return
      if (!message.guild) return
      try {
        const disabled = await this.bot.db.disabledGameKeys(message.guild.id)
        const games = [
          { key: "trivia", title: "Trivia", emoji: "❓" },
          { key: "rps", title: "Rock Paper Scissors", emoji: "✊" },
          { key: "uno", title: "UNO", emoji: "🃏" },
        ].filter((g) => !disabled.has(g.key))
        const desc = games.map((g) => `${g.emoji} **${g.title}** — .${g.key}`).join("\n")
        await message.channel.send({ embeds: [embed("Games", desc, { color: COLOR }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Arcade(bot)
  await cog.setup()
}
