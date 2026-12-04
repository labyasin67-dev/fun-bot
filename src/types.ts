import { Client, Collection, GatewayIntentBits, Partials } from "discord.js"
import { Database } from "./database"
import { GameManager } from "./cogs/sessions"

export interface SocializeBot extends Client {
  db: Database
  cogModules: Map<string, any>
  ownerIds: Set<number>
  appOwnerIds: Set<number>
  levelsOffGuilds: Set<number>
  stripePrices: Record<string, string>
  stripeCredentials: any
  gameSessions: GameManager
}

export function createBot(token: string, db: Database, ownerIds: Set<number>): SocializeBot {
  const client = new Client({
    intents: [
      GatewayIntentBits.Guilds,
      GatewayIntentBits.GuildMembers,
      GatewayIntentBits.GuildMessages,
      GatewayIntentBits.MessageContent,
      GatewayIntentBits.GuildVoiceStates,
      GatewayIntentBits.GuildMessageReactions,
    ],
    partials: [Partials.Message, Partials.Channel, Partials.Reaction, Partials.User, Partials.GuildMember],
  }) as SocializeBot

  client.db = db
  client.cogModules = new Map()
  client.ownerIds = ownerIds
  client.appOwnerIds = new Set(ownerIds)
  client.levelsOffGuilds = new Set()
  client.stripePrices = {}
  client.gameSessions = new GameManager()

  return client
}

export function registerCog(bot: SocializeBot, name: string, module: any): void {
  bot.cogModules.set(name, module)
}

export function getCog(bot: SocializeBot, name: string): any | undefined {
  return bot.cogModules.get(name)
}
