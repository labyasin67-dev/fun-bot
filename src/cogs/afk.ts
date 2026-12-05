import { Events, Message } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, textLayout } from "../utils"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export interface AfkEntry {
  reason: string
  started: number
}

export class Afk extends BaseCog {
  private afk: Map<string, AfkEntry> = new Map()

  setup(): void {
    this.bot.on(Events.MessageCreate, async (message) => {
      if (message.author.bot || !message.guild) return
      const content = message.content ?? ""
      const lowered = content.toLowerCase()
      if (lowered === ".afk" || lowered.startsWith(".afk ")) return

      const key = `${message.guild.id}:${message.author.id}`
      if (this.afk.has(key)) {
        this.afk.delete(key)
        try {
          await channelSend(message.channel,textLayout(`Welcome back, ${message.author.displayName}.`))
        } catch {}
      }

      const lines: string[] = []
      const seen = new Set<string>()
      for (const user of message.mentions.users.values()) {
        if (user.bot || user.id === message.author.id || seen.has(user.id)) continue
        seen.add(user.id)
        const entry = this.afk.get(`${message.guild.id}:${user.id}`)
        if (!entry) continue
        lines.push(`${user.displayName} is AFK: ${entry.reason} (since <t:${Math.floor(entry.started)}:R>)`)
      }
      if (!lines) return
      try {
        await channelSend(message.channel,textLayout(lines.join("\n")))
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Afk(bot)
  cog.setup()
}
