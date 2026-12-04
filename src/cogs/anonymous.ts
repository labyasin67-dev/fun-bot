import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class Anonymous extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild) return
      if (message.webhookId) return
      try {
        const ids = await this.bot.db.getFeatureChannels(message.guild.id, "anonymous")
        if (!ids.includes(message.channel.id)) return
        if (!message.content.trim() && !message.attachments.size) return
        await message.delete()
        const [anonNumber, avatarIdx] = await this.bot.db.getOrCreateAnonIdentity(message.guild.id, message.channel.id, message.author.id)
        const name = `Anonymous User #${anonNumber}`
        const avatarUrl = [`https://cdn.discordapp.com/embed/avatars/0.png`,`https://cdn.discordapp.com/embed/avatars/1.png`,`https://cdn.discordapp.com/embed/avatars/2.png`,`https://cdn.discordapp.com/embed/avatars/3.png`,`https://cdn.discordapp.com/embed/avatars/4.png`][avatarIdx % 5]
        const content = message.content.replace(/@everyone/gi, "@\u200Beveryone").replace(/@here/gi, "@\u200Bhere")
        const hooks = await message.channel.fetchWebhooks()
        let hook = hooks.find((h: any) => h.user?.id === this.bot.user?.id && h.name?.startsWith("Meowchi Anon"))
        if (!hook) hook = await message.channel.createWebhook({ name: "Meowchi Anon" })
        await hook.send({ content, username: name, avatarURL: avatarUrl, allowedMentions: { everyone: false, roles: false, users: true, repliedUser: false } })
        await this.bot.db.logAnonMessage(message.guild.id, message.channel.id, Number(hook.id), message.author.id, anonNumber, message.content)
        await this.bot.db.markAnonPosted(message.guild.id, message.channel.id, message.author.id)
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Anonymous(bot)
  await cog.setup()
}
