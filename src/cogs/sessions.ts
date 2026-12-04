import { V2Card, embed, COLOR, SUCCESS, DANGER, WARNING } from "../utils"

export const DEFAULT_WIN_XP = 25

export function truncateV2(text: string | null, limit: number): string {
  if (!text) return ""
  if (text.length <= limit) return text
  return text.slice(0, Math.max(0, limit - 1)) + "\u2026"
}

export class ChannelGame {
  key = "game"
  maxDuration = 180
  bot: any
  channel: any
  channelId: number
  hostId: number
  finished = false
  task: NodeJS.Timeout | null = null
  startedAt: number
  message: any = null
  menuMessage: any = null
  private _cleaned = false

  constructor(bot: any, channel: any, hostId: number) {
    this.bot = bot
    this.channel = channel
    this.channelId = getattr(channel, "id", 0)
    this.hostId = hostId
    this.startedAt = Date.now()
  }

  getattr(obj: any, prop: string, def: any = undefined): any {
    return obj?.[prop] ?? def
  }

  isStale(): boolean {
    return Date.now() - this.startedAt > (this.maxDuration + 30) * 1000
  }

  async onMessage(message: any): Promise<boolean> {
    return false
  }

  async cancel(reason?: string): Promise<void> {
    await this.finish()
  }

  async finish(result?: string): Promise<void> {
    this.finished = true
    this.bot.gameSessions.end(this.channelId)
    if (this.task && typeof this.task.refresh !== "undefined") {
      clearInterval(this.task as unknown as NodeJS.Timeout)
    }
    if (this._cleaned) return
    this._cleaned = true
  }
}

export class GameManager {
  private games: Map<number, ChannelGame> = new Map()
  private menus: Map<number, any> = new Map()

  rememberMenu(channelId: number, message: any): void {
    if (message != null) this.menus.set(channelId, message)
  }

  takeMenu(channelId: number): any | null {
    return this.menus.get(channelId) ?? null
  }

  peek(channelId: number): ChannelGame | null {
    return this.games.get(channelId) ?? null
  }

  get(channelId: number): ChannelGame | null {
    const game = this.games.get(channelId)
    if (game == null) return null
    if (game.finished || game.isStale()) {
      this.games.delete(channelId)
      return null
    }
    return game
  }

  start(game: ChannelGame): boolean {
    const existing = this.games.get(game.channelId)
    if (existing != null && !existing.finished && !existing.isStale()) return false
    if (existing != null) this.games.delete(game.channelId)
    game.startedAt = Date.now()
    this.games.set(game.channelId, game)
    return true
  }

  end(channelId: number): void {
    this.games.delete(channelId)
  }
}

export async function gameWinXp(bot: any, guildId: number): Promise<number> {
  const getSettings = bot?.db?.getGameSettings
  if (typeof getSettings === "function") {
    try {
      const row = await getSettings(guildId)
      return Number(row?.win_xp || 0) || DEFAULT_WIN_XP
    } catch {
      return DEFAULT_WIN_XP
    }
  }
  return DEFAULT_WIN_XP
}

export async function awardXp(bot: any, user: any, channel: any, amount: number): Promise<number> {
  const guild = channel?.guild ?? user?.guild
  if (!guild) return 0
  if (bot.levelsOffGuilds?.has(Number(guild.id))) return 0
  if (amount === DEFAULT_WIN_XP) amount = await gameWinXp(bot, Number(guild.id))
  const [, newXp] = await bot.db.addXp(Number(guild.id), Number(user.id), amount)
  const leveling = bot.getCog("Leveling")
  if (leveling) await leveling._handleLevelUp?.(guild, user, channel, newXp - amount, newXp)
  return amount
}

export async function refuseIfBusy(ctx: any, bot: any): Promise<boolean> {
  const channel = ctx.channel
  const channelId = getattr(ctx, "id", null) ?? getattr(channel, "id", null)
  if (channelId == null) return false
  const existing = bot.gameSessions.get(channelId)
  if (existing == null) return false
  const msg = "There's already a game running in this channel. Finish it or wait for it to end."
  if (ctx.isInteraction) {
    if (ctx.responseDone) {
      await ctx.followup({ content: msg, ephemeral: true })
    } else {
      await ctx.response({ content: msg, ephemeral: true })
    }
  } else {
    await ctx.send({ content: msg, ephemeral: true })
  }
  return true
}

function getattr(obj: any, prop: string, def: any = undefined): any {
  return obj?.[prop] ?? def
}

export function destUser(dest: any): any {
  return dest.interaction ? dest.interaction.user : dest.author
}

export async function endGameMessage(message: any, resultCard: V2Card, view?: any, v1 = false): Promise<void> {
  if (view) {
    try { await message.edit({ view }) } catch {}
  }
  try {
    if (v1) {
      await message.channel.send({ embeds: [resultCard.toEmbed()] })
    } else {
      await message.channel.send({ embeds: [resultCard.toEmbed()] })
    }
  } catch {}
}

export async function sendDest(dest: any, kwargs: any = {}): Promise<any> {
  const v1 = kwargs.v1
  delete kwargs.v1
  if (v1) {
    const embedVal = kwargs.embed
    if (embedVal != null) kwargs.embed = embedVal.toEmbed ? embedVal.toEmbed() : embedVal
    const embedsVal = kwargs.embeds
    if (embedsVal != null) kwargs.embeds = embedsVal.map((e: any) => e.toEmbed ? e.toEmbed() : e)
  }
  const view = kwargs.view
  delete kwargs.view
  const embed = kwargs.embed
  delete kwargs.embed
  const embeds = kwargs.embeds
  delete kwargs.embeds
  const sendKwargs = { ...kwargs }
  if (view != null) sendKwargs.embeds = view ? [{ embeds: [view.toEmbed ? view.toEmbed() : view] }] : []
  if (embed != null) sendKwargs.embeds = [embed.toEmbed ? embed.toEmbed() : embed]
  if (embeds != null) sendKwargs.embeds = embeds.map((e: any) => e.toEmbed ? e.toEmbed() : e)
  if (dest.interaction) {
    if (dest.responseDone) {
      return await dest.followup.send(sendKwargs)
    }
    await dest.response.sendMessage(sendKwargs)
    return await dest.originalResponse()
  }
  sendKwargs.ephemeral = undefined
  return await dest.send(sendKwargs)
}

export async function sendFileMessage(dest: any, file: any): Promise<any> {
  if (dest.interaction) {
    if (dest.responseDone) return await dest.followup.send({ files: [file] })
    await dest.response.sendMessage({ files: [file] })
    return await dest.originalResponse()
  }
  return await dest.send({ files: [file] })
}

export async function launchChannelGame(dest: any, bot: any, factory: any): Promise<ChannelGame | null> {
  if (await refuseIfBusy(dest, bot)) return null
  const channel = dest.channel
  const user = destUser(dest)
  const game = factory(bot, channel, user.id)
  game.menuMessage = bot.gameSessions.takeMenu(getattr(channel, "id", 0))
  if (!bot.gameSessions.start(game)) {
    if (dest.interaction && !dest.responseDone) {
      await dest.response({ content: "There's already a game running in this channel.", ephemeral: true })
    } else if (!dest.interaction) {
      await dest.send({ content: "There's already a game running in this channel.", ephemeral: true })
    }
    return null
  }
  return game
}
