import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS, DANGER } from "../utils"

export class Tickets extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".ticket")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]
      if (cmd === "open") {
        const subject = args.slice(2).join(" ") || "No subject"
        try {
          const channel = await message.guild.channels.create({ name: `ticket-${message.author.username}`, type: 0, topic: `Ticket by ${message.author.tag} — ${subject}` }) as any
          await channel.send({ embeds: [embed("Ticket Opened", `**User:** ${message.author.toString()}\n**Subject:** ${subject}`, { color: COLOR }).toEmbed()] })
          await message.channel.send({ embeds: [embed("Ticket Created", `${channel.toString()}`, { color: SUCCESS }).toEmbed()] })
        } catch {}
      } else if (cmd === "close") {
        if (message.channel.name?.startsWith("ticket-")) {
          await message.channel.send({ embeds: [embed("Ticket Closed", "Closed.", { color: DANGER }).toEmbed()] })
          setTimeout(() => message.channel.delete(), 3000)
        }
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Tickets(bot)
  await cog.setup()
}
