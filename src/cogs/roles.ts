import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class Roles extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".selfrole")) return
      if (!message.guild) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "list") {
        try {
          const roles = await this.bot.db.selfRoles(message.guild.id)
          const desc = roles.map((r: any) => `• <@&${r.role_id}>`).join("\n") || "No self roles."
          await message.channel.send({ embeds: [embed("Self Roles", desc, { color: COLOR }).toEmbed()] })
        } catch {}
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Roles(bot)
  await cog.setup()
}
