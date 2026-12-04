import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS, DANGER } from "../utils"

export class CustomRoles extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".role")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "create") {
        const name = args.slice(1).join(" ") || "Custom Role"
        try {
          const role = await message.guild.roles.create({ name, color: 0x5865F2 })
          await this.bot.db.addCustomRole(message.guild.id, message.author.id, role.id)
          await message.channel.send({ embeds: [embed("Custom Role Created", `${role.toString()}`, { color: SUCCESS }).toEmbed()] })
        } catch { await message.channel.send({ embeds: [embed("Error", "Could not create role.", { color: DANGER }).toEmbed()] }) }
      } else if (sub === "delete") {
        const row = await this.bot.db.getCustomRole(message.guild.id, message.author.id)
        if (!row) { await message.channel.send({ embeds: [embed("No Role", "You don't have a custom role.", { color: DANGER }).toEmbed()] }); return }
        await this.bot.db.deleteCustomRole(message.guild.id, message.author.id)
        const role = message.guild.roles.cache.get(row.role_id)
        if (role) await role.delete()
        await message.channel.send({ embeds: [embed("Custom Role Deleted", "Role removed.", { color: SUCCESS }).toEmbed()] })
      } else if (sub === "info") {
        const row = await this.bot.db.getCustomRole(message.guild.id, message.author.id)
        if (!row) { await message.channel.send({ embeds: [embed("No Role", "You don't have a custom role.", { color: DANGER }).toEmbed()] }); return }
        const role = message.guild.roles.cache.get(row.role_id)
        await message.channel.send({ embeds: [embed("Custom Role Info", `**Role:** ${role?.toString() ?? "Unknown"}`, { color: COLOR }).toEmbed()] })
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CustomRoles(bot)
  await cog.setup()
}
