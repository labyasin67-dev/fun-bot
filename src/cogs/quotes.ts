import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class Quotes extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".quote")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "random") {
        try {
          const row = await this.bot.db.randomQuote(message.guild.id)
          if (!row) { await message.channel.send({ embeds: [embed("No Quotes", "No quotes saved.", { color: DANGER }).toEmbed()] }); return }
          await message.channel.send({ embeds: [embed("Quote", `**${row.author_name}:** ${row.content}`, { color: COLOR }).toEmbed()] })
        } catch {}
      } else if (sub === "list") {
        try {
          const quotes = await this.bot.db.listQuotes(message.guild.id, undefined, 0, 8)
          const desc = quotes.map((q: any) => `**#${q.guild_quote_id}** ${q.author_name}`).join("\n") || "No quotes."
          await message.channel.send({ embeds: [embed("Quotes", desc, { color: COLOR }).toEmbed()] })
        } catch {}
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Quotes(bot)
  await cog.setup()
}
