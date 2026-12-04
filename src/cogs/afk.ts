import { Events, GuildMember, User } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, textLayout } from "../utils"

export class AFK extends BaseCog {
  private afk: Map<string, { reason: string; started: number }> = new Map()

  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild) return
      const content = (message.content || "").toLowerCase()
      if (content === ".afk" || content.startsWith(".afk ")) return
      const key = `${message.guildId}:${message.author.id}`
      if (this.afk.has(key)) {
        this.afk.delete(key)
        try { await message.channel.send(textLayout(`Welcome back, ${message.member?.displayName ?? message.author.username}.`)) } catch {}
      }
      const lines: string[] = []
      const seen = new Set<number>()
      for (const user of message.mentions.users.values()) {
        if (user.bot || user.id === message.author.id || seen.has(user.id)) continue
        const entry = this.afk.get(`${message.guildId}:${user.id}`)
        if (!entry) continue
        seen.add(user.id)
        lines.push(`${user.displayName ?? user.username} is AFK: ${entry.reason} (since <t:${Math.floor(entry.started)}:R>)`)
      }
      if (!lines.length) return
      try { await message.channel.send(textLayout(lines.join("\n"))) } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new AFK(bot)
  await cog.setup()
}
