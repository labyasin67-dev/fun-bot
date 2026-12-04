import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR } from "../utils"

export class Welcome extends BaseCog {
  setup(): void {
    this.bot.on(Events.GuildMemberAdd, async (member: any) => {
      try {
        const channelId = await this.bot.db.getFeatureChannel(member.guild.id, "welcome")
        if (!channelId) return
        const settings = await this.bot.db.getSettings(member.guild.id)
        const message = (settings?.welcome_message || `Welcome to the server, {mention}!`)
          .replace("{mention}", member.toString())
          .replace("{user}", member.user.username)
          .replace("{server}", member.guild.name)
          .replace("{membercount}", String(member.guild.memberCount))
        const channel = member.guild.channels.cache.get(channelId)
        if (channel && channel.isText) await (channel as any).send(message)
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Welcome(bot)
  await cog.setup()
}
