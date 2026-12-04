import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS, WARNING, levelFromXp } from "../utils"

export class Leveling extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild) return
      try {
        const row = await this.bot.db.getMember(message.guild.id, message.author.id)
        const oldXp = Number(row?.xp ?? 0)
        const [, newXp] = await this.bot.db.addXp(message.guild.id, message.author.id, Math.floor(Math.random() * 11) + 15)
        const newLevel = levelFromXp(newXp)
        const oldLevel = levelFromXp(oldXp)
        if (newLevel > oldLevel) {
          const chId = await this.bot.db.getFeatureChannel(message.guild.id, "levelups")
          if (chId) {
            const ch = message.guild.channels.cache.get(chId)
            if (ch) await (ch as any).send({ embeds: [embed("Level Up!", `${message.member.toString()} reached level **${newLevel}**!`, { color: SUCCESS }).toEmbed()] })
          }
        }
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Leveling(bot)
  await cog.setup()
}
