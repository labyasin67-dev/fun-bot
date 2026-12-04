import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, DANGER, SUCCESS, WARNING } from "../utils"

export class Moderation extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".ban") && !message.content.startsWith(".kick") && !message.content.startsWith(".timeout")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("BanMembers")) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]
      const target = message.mentions.members?.first()
      const reason = args.slice(2).join(" ") || "No reason provided"
      try {
        if (cmd === "ban" && target) { await target.ban({ reason }); await message.channel.send({ embeds: [embed("Banned", `${target.user.toString()} banned.\n${reason}`, { color: DANGER }).toEmbed()] }) }
        else if (cmd === "kick" && target) { await target.kick(reason); await message.channel.send({ embeds: [embed("Kicked", `${target.user.toString()} kicked.\n${reason}`, { color: WARNING }).toEmbed()] }) }
        else if (cmd === "timeout" && target) { await target.timeout(60000, reason); await message.channel.send({ embeds: [embed("Timed Out", `${target.user.toString()} timed out.\n${reason}`, { color: WARNING }).toEmbed()] }) }
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Moderation(bot)
  await cog.setup()
}
