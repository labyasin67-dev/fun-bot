import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, NO_MENTIONS, embed, textLayout } from "../utils"
import { Message, TextChannel } from "discord.js"

export class Anonymous extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (message.author.bot || !message.guild) return
      if (message.webhookId) return
      try {
        const channel = message.channel as TextChannel
        const ids = await this.bot.db.getFeatureChannels(Number(message.guild.id), "anonymous")
        if (!ids.includes(Number(channel.id))) return
        if (!message.content.trim() && !message.attachments.size) return
        await message.delete()
        const [anonNumber, avatarIdx] = await this.bot.db.getOrCreateAnonIdentity(Number(message.guild.id), Number(channel.id), Number(message.author.id))
        const name = "Anonymous User #" + anonNumber
        const avatarUrls = [
          "https://cdn.discordapp.com/embed/avatars/0.png",
          "https://cdn.discordapp.com/embed/avatars/1.png",
          "https://cdn.discordapp.com/embed/avatars/2.png",
          "https://cdn.discordapp.com/embed/avatars/3.png",
          "https://cdn.discordapp.com/embed/avatars/4.png",
        ]
        const avatarUrl = avatarUrls[avatarIdx % 5]
        const content = message.content.replace(/@everyone/gi, "@\u200Beveryone").replace(/@here/gi, "@\u200Bhere")
        const hooks = await channel.fetchWebhooks()
        let hook = hooks.find((h: any) => h.user?.id === this.bot.user?.id && h.name?.startsWith("Meowchi Anon"))
        if (!hook) hook = await channel.createWebhook({ name: "Meowchi Anon" })
        await hook.send({ content, username: name, avatarURL: avatarUrl, allowedMentions: { roles: [], users: [], repliedUser: false } })
        await this.bot.db.logAnonMessage(Number(message.guild.id), Number(channel.id), Number(hook.id), Number(message.author.id), anonNumber, message.content)
        await this.bot.db.markAnonPosted(Number(message.guild.id), Number(channel.id), Number(message.author.id))
      } catch {}
    })
  }

  setupCommandHandlers(): void {
    // Handled via .anon register command in dashboard
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Anonymous(bot)
  cog.setup()
}
