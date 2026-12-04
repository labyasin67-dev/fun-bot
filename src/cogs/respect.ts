import { Events, GuildMember } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS } from "../utils"

export class Respect extends BaseCog {
  private cooldowns: Map<string, number> = new Map()
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith("+respect") && !message.content.startsWith("-respect")) return
      if (!message.guild || !message.member) return
      const target = message.mentions.members?.first()
      if (!target || target.id === message.author.id) return
      const now = Date.now()
      const key = `${message.guildId}:${message.author.id}:${target.id}`
      const last = this.cooldowns.get(key)
      if (last && now - last < 600000) return
      this.cooldowns.set(key, now)
      const amount = message.content.startsWith("+") ? 1 : -1
      try {
        const row = await this.bot.db.getMember(message.guild.id, target.id)
        const old = Number(row?.xp ?? 0)
        await this.bot.db.addXp(message.guild.id, target.id, amount)
        await message.channel.send({ embeds: [embed("Respect", `${message.author.toString()} ${amount > 0 ? "gave" : "took"} respect from ${target.toString()}.`, { color: SUCCESS }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Respect(bot)
  await cog.setup()
}
