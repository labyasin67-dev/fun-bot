import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, WARNING, embed } from "../utils"
import { GuildMember } from "discord.js"

export class AuditLogs extends BaseCog {
  setup(): void {
    this.bot.on("guildMemberAdd", async (member: GuildMember) => {
      try {
        await this.bot.db.addModLog(Number(member.guild.id), "member_join", member.user.toString() + " joined", Number(member.user.id)).catch(() => {})
      } catch {}
    })
    this.bot.on("guildBanAdd", async (ban: { user: { id: string; toString(): string }; guild: { id: string } }) => {
      try {
        await this.bot.db.addModLog(Number(ban.guild.id), "ban", ban.user.toString() + " banned", Number(ban.user.id)).catch(() => {})
      } catch {}
    })
    this.bot.on("guildBanRemove", async (ban: { user: { id: string; toString(): string }; guild: { id: string } }) => {
      try {
        await this.bot.db.addModLog(Number(ban.guild.id), "unban", ban.user.toString() + " unbanned", Number(ban.user.id)).catch(() => {})
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new AuditLogs(bot)
  cog.setup()
}
