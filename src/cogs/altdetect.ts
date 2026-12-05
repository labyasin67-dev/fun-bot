import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, WARNING, embed } from "../utils"
import { Message, GuildMember, TextChannel } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

const MIN_SCORE = 60
const MED_SCORE = 30

export class AltDetect extends BaseCog {
  setup(): void {
    this.bot.on("guildMemberAdd", async (member: GuildMember) => {
      if (member.user.bot) return
      try {
        const cfg = await this.bot.db.getAltConfig(Number(member.guild.id))
        if (!cfg || Number(cfg.enabled || 0) !== 1) return
        if (await this.bot.db.isAltWhitelisted(Number(member.guild.id), Number(member.user.id))) return
        const minAge = Number(cfg.min_age_days || 7)
        const now = Date.now()
        const created = member.user.createdAt.getTime()
        const joined = member.joinedAt ? member.joinedAt.getTime() : now
        const ageDays = (joined - created) / 86400000
        let score = 0
        const reasons: string[] = []
        if (ageDays < minAge) {
          score += 25
          reasons.push("Account is " + Math.floor(ageDays) + " days old")
          if (ageDays < 1) { score += 15; reasons.push("Account created less than a day ago") }
          else if (ageDays < 3) { score += 8; reasons.push("Account under 3 days old") }
        }
        if (!member.user.avatar) { score += 15; reasons.push("Default avatar") }
        const delay = joined - created
        if (delay < 3600000) { score += 20; reasons.push("Joined within 1 hour of creation") }
        else if (delay < 86400000) { score += 10; reasons.push("Joined within 24h of creation") }
        score = Math.min(score, 100)
        const verdict = score >= MIN_SCORE ? "High risk" : score >= MED_SCORE ? "Medium risk" : "Low risk"
        if (verdict === "Low risk") return
        const flagId = await this.bot.db.addAltFlag(Number(member.guild.id), Number(member.user.id), score, verdict, JSON.stringify(reasons), {
          username: member.user.username,
          display_name: member.displayName,
          avatar_url: member.user.displayAvatarURL(),
          account_created_at: created / 1000,
          joined_at: joined / 1000,
          action_taken: "logged",
          status: "in_server",
        })
        const logId = await this.bot.db.getFeatureChannel(Number(member.guild.id), "alts")
        const logChannel = logId ? (member.guild.channels.cache.get(String(logId)) as { send: (o: any) => Promise<unknown> } | null) : null
        if (logChannel) {
            const color = verdict.startsWith("High") ? DANGER : WARNING
            const e = embed("Suspicious join \u2014 " + verdict, "**User:** " + member.user.toString() + "\n**Score:** " + score + "/100 \u2014 " + verdict, { color })
            if (reasons.length) e.addField("Reasons", reasons.join("\n"), false)
            e.addField("Account created", "<t:" + Math.floor(created / 1000) + ":R>", true)
            e.addField("Joined", "<t:" + Math.floor(joined / 1000) + ":R>", true)
            await logChannel.send(e.toLayout())
          }
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new AltDetect(bot)
  cog.setup()
}
