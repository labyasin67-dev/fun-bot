import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class FunCommands extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0].toLowerCase()
      const target = message.mentions.members?.first()
      const actions: Record<string, string> = { slap: "slaps", kiss: "kisses", hug: "hugs", boop: "boops", pat: "pats", tickle: "tickles", bonk: "bonks", poke: "pokes", cuddle: "cuddles" }
      if (actions[cmd] && target) {
        await message.channel.send({ embeds: [embed(`${message.member.displayName} ${actions[cmd]} ${target.displayName}.`, `${target.toString()}`, { color: COLOR }).toEmbed()] })
        await this.bot.db.addFunSlap(message.guild.id, message.author.id, target.id, cmd)
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new FunCommands(bot)
  await cog.setup()
}
