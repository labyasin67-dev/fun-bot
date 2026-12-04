import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class Channels extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".setchannel")) return
      if (!message.guild || !message.member) return
      const parts = message.content.slice(".setchannel".length).trim().split(/\s+/)
      if (parts.length < 2) return
      const key = parts[0]
      const channelPart = parts.slice(1).join(" ")
      if (channelPart.toLowerCase() === "none") {
        await this.bot.db.setFeatureChannel(message.guild.id, key, null)
        await message.channel.send({ embeds: [embed("Channel cleared", `**${key}** cleared.`, { color: SUCCESS }).toEmbed()] })
        return
      }
      const m = channelPart.match(/<#(\d+)>/)
      if (!m) return
      const channelId = Number(m[1])
      const channel = message.guild.channels.cache.get(channelId)
      if (!channel) return
      await this.bot.db.setFeatureChannel(message.guild.id, key, channelId)
      await message.channel.send({ embeds: [embed("Channel set", `**${key}** → ${channel.toString()}.`, { color: SUCCESS }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Channels(bot)
  await cog.setup()
}
