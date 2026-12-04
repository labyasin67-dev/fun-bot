import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING } from "../utils"

export class AuditLogs extends BaseCog {
  setup(): void {
    this.bot.on(Events.GuildMemberAdd, (member: any) => {
      try {
        this.bot.db.addModLog(member.guild.id, "member_join", `${member.user.toString()} joined`, member.user.id).catch(() => {})
      } catch {}
    })
    this.bot.on(Events.GuildBanAdd, (ban: any) => {
      try {
        this.bot.db.addModLog(ban.guild.id, "ban", `${ban.user.toString()} banned`, ban.user.id).catch(() => {})
      } catch {}
    })
    this.bot.on(Events.GuildBanRemove, (ban: any) => {
      try {
        this.bot.db.addModLog(ban.guild.id, "unban", `${ban.user.toString()} unbanned`, ban.user.id).catch(() => {})
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new AuditLogs(bot)
  await cog.setup()
}
