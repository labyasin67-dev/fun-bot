import { Client, Collection, Message } from "discord.js"
import { SocializeBot } from "./types"
import { V2Card, embed } from "./utils"

export abstract class BaseCog {
  bot: SocializeBot
  commands: Collection<string, any> = new Collection()

  constructor(bot: SocializeBot) {
    this.bot = bot
  }

  abstract setup(): void | Promise<void>

  protected sendEmbed(channel: any, title: string, description: string | null, opts?: { color?: number }): Promise<any> {
    const card = embed(title, description, opts)
    return channel.send({ embeds: [card.toEmbed()] })
  }

  protected errorEmbed(title: string, description: string): V2Card {
    return embed(title, description, { color: 0xED4245 })
  }

  protected successEmbed(title: string, description: string): V2Card {
    return embed(title, description, { color: 0x57F287 })
  }

  protected warningEmbed(title: string, description: string): V2Card {
    return embed(title, description, { color: 0xFEE75C })
  }
}
