import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class Troll extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild) return
      if (message.webhookId) return
      const content = message.content || ""
      if (content.startsWith(".") || content.startsWith("/") || content.startsWith("!") || content.startsWith("+")) return
      try {
        const row = await this.bot.db.query("SELECT * FROM troll_effects WHERE guild_id = $1 AND user_id = $2 AND expires_at > $3", [message.guildId, message.author.id, Date.now() / 1000])
        if (!row.rows.length) return
        const effect = row.rows[0].effect
        let transformed = content
        if (effect === "reversed") transformed = content.split("").reverse().join("")
        else if (effect === "invisible") transformed = `||${content}||`
        else if (effect === "rickroller") transformed = "Never gonna give you up"
        if (transformed === content) return
        await message.delete()
        await message.channel.send(transformed, { username: message.author.displayName, avatarURL: message.author.displayAvatarURL() })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Troll(bot)
  await cog.setup()
}
