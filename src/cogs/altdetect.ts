import { Events, Guild, User } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, DANGER, SUCCESS, WARNING, COLOR } from "../utils"

export class AltDetect extends BaseCog {
  setup(): void {
    this.bot.on(Events.GuildMemberAdd, async (member: any) => {
      if (member.user.bot) return
      try {
        const cfg = await this.bot.db.getAltConfig(member.guild.id)
        if (Number(cfg.enabled || 0) !== 1) return
        if (await this.bot.db.isAltWhitelisted(member.guild.id, member.id)) return
        const minAge = Number(cfg.min_age_days || 7)
        const now = Date.now()
        const created = member.user.createdAt.getTime()
        const joined = member.joinedAt?.getTime() ?? now
        const ageDays = (joined - created) / 86400000
        let score = 0
        const reasons: string[] = []
        if (ageDays < minAge) {
          score += 25
          reasons.push(`Account is ${Math.floor(ageDays)} days old`)
          if (ageDays < 1) { score += 15; reasons.push("Account created less than a day ago") }
          else if (ageDays < 3) { score += 8; reasons.push("Account under 3 days old") }
        }
        if (!member.user.avatar) { score += 15; reasons.push("Default avatar") }
        const delay = joined - created
        if (delay < 3600000) { score += 20; reasons.push("Joined within 1 hour of creation") }
        else if (delay < 86400000) { score += 10; reasons.push("Joined within 24h of creation") }
        score = Math.min(score, 100)
        const verdict = score >= 60 ? "High risk" : score >= 30 ? "Medium risk" : "Low risk"
        if (verdict === "Low risk") return
        const flagId = await this.bot.db.addAltFlag(member.guild.id, member.id, score, verdict, JSON.stringify(reasons), {
          username: member.user.username, display_name: member.displayName, avatar_url: member.user.displayAvatarURL(),
          account_created_at: created / 1000, joined_at: joined / 1000, action_taken: "logged", status: "in_server",
        })
        const logId = await this.bot.db.getFeatureChannel(member.guild.id, "alts")
        const logChannel = logId ? member.guild.channels.cache.get(logId) : null
        if (logChannel) {
          const color = verdict.startsWith("High") ? DANGER : WARNING
          await (logChannel as any).send({ embeds: [embed(`Suspicious join — ${verdict}`, `**User:** ${member.user.toString()}\n**Score:** ${score}/100 — ${verdict}`, { color }).toEmbed()] })
        }
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new AltDetect(bot)
  await cog.setup()
}
