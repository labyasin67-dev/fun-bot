import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { WARNING, embed, V2Card, textLayout } from "../utils"
import { ChannelGame, GameManager, DEFAULT_WIN_XP, launchChannelGame, destUser, endGameMessage, sendDest } from "./sessions"
import { gameEmbed, gameFooter, resultEmbed } from "./game_ui"
import { mergeCardAndView } from "./components_v2"
import { Message } from "discord.js"

const COLORS = ["red", "yellow", "green", "blue"] as const
const COLOR_EMOJI: Record<string, string> = { red: "\u{1F534}", yellow: "\u{1F7E8}", green: "\u{1F7E9}", blue: "\u{1F535}" }
const KIND_LABEL: Record<string, string> = { skip: "Skip", reverse: "Reverse", draw2: "+2", wild: "Wild", wild4: "Wild +4" }
const UNO_XP = 50
const TURN_SECONDS = 60
const MAX_PLAYERS = 10

function avatarUrl(user: { displayAvatar?: { url?: string } }): string | null {
  const avatar = user?.displayAvatar
  return avatar ? (avatar.url ?? null) : null
}

function getattr(obj: any, prop: string, def: any = null): any {
  return obj?.[prop] ?? def
}

export class Card {
  color: string | null
  kind: string

  constructor(color: string | null, kind: string) {
    this.color = color
    this.kind = kind
  }

  label(): string {
    if (this.kind === "wild" || this.kind === "wild4") return "\u2B1C " + KIND_LABEL[this.kind]
    return COLOR_EMOJI[this.color ?? "red"] + " " + (KIND_LABEL[this.kind] ?? this.kind)
  }

  playableOn(top: Card, currentColor: string, hand: Card[] | null = null): boolean {
    if (this.kind === "wild") return true
    if (this.kind === "wild4") {
      if (!hand) return true
      return !hand.some((other) => other !== this && other.kind !== "wild4" && other.playableOn(top, currentColor))
    }
    if (this.color === currentColor) return true
    return this.kind === top.kind && this.kind !== "wild" && this.kind !== "wild4"
  }
}

export function buildDeck(): Card[] {
  const deck: Card[] = []
  for (const color of COLORS) {
    deck.push(new Card(color, "0"))
    for (let n = 1; n <= 9; n++) {
      deck.push(new Card(color, String(n)), new Card(color, String(n)))
    }
    for (const kind of ["skip", "reverse", "draw2"]) {
      deck.push(new Card(color, kind), new Card(color, kind))
    }
  }
  for (let i = 0; i < 4; i++) deck.push(new Card(null, "wild"))
  for (let i = 0; i < 4; i++) deck.push(new Card(null, "wild4"))
  deck.sort(() => Math.random() - 0.5)
  return deck
}

export class UnoGame extends ChannelGame {
  static key = "uno"
  maxDuration = 3600

  started = false
  players: number[] = []
  hands: Map<number, Card[]> = new Map()
  drawPile: Card[] = []
  discard: Card[] = []
  currentColor = "red"
  turnIndex = 0
  direction = 1
  unoPending: number | null = null
  unoCalled = false
  message: { edit: (opts: any) => Promise<unknown> } | null = null
  lobbyView: any = null
  playView: any = null
  turnTask: any = null
  hostName = "Host"
  hostAvatar: string | null = null

  constructor(bot: SocializeBot, channel: any, hostId: number) {
    super(bot, channel, hostId)
    this.players = [hostId]
  }

  get currentId(): number {
    return this.players[this.turnIndex]
  }

  mention(userId: number): string {
    return "<@" + userId + ">"
  }

  top(): Card {
    return this.discard[this.discard.length - 1]
  }

  reshuffleIfNeeded(): void {
    if (this.drawPile.length) return
    if (this.discard.length <= 1) {
      this.drawPile = buildDeck()
      return
    }
    const top = this.discard.pop()!
    this.drawPile = this.discard
    this.discard = [top]
    this.drawPile.sort(() => Math.random() - 0.5)
  }

  drawCards(userId: number, n: number): Card[] {
    const taken: Card[] = []
    for (let i = 0; i < n; i++) {
      this.reshuffleIfNeeded()
      if (!this.drawPile.length) break
      taken.push(this.drawPile.pop()!)
    }
    const hand = this.hands.get(userId) ?? []
    hand.push(...taken)
    this.hands.set(userId, hand)
    return taken
  }

  lobbyEmbed(): V2Card {
    const names = this.players.map((uid) => "\u2022 " + this.mention(uid) + (uid === this.hostId ? " (host)" : "")).join("\n")
    return gameEmbed(
      "UNO lobby",
      "2\u201310 players. The host presses Start when you're ready.",
      { emoji: "\u{1F3B2}", phase: "play", host: this.hostName, hostAvatar: this.hostAvatar, footer: gameFooter("UNO lobby", this.hostName, { extra: this.players.length + "/" + MAX_PLAYERS + " players" }), fields: [["Players", names || "None yet", false]] },
    )
  }

  boardEmbed(): V2Card {
    const order = this.direction === 1 ? [...this.players] : [...this.players].reverse()
    const start = order.indexOf(this.currentId)
    const cycle = [...order.slice(start), ...order.slice(0, start)]
    const arrow = this.direction === 1 ? "\u2193 clockwise" : "\u2191 counter-clockwise"
    const counts = cycle.map((uid) => (uid === this.currentId ? "\u261E " : "\u2022 ") + this.mention(uid) + " \u2014 **" + (this.hands.get(uid) ?? []).length + "** card(s)").join("\n")
    let pending = ""
    if (this.unoPending && !this.unoCalled) {
      pending = "\n\n\u26A0 " + this.mention(this.unoPending) + " has one card and hasn't called UNO!"
    }
    return gameEmbed(
      "UNO",
      "Top card: **" + this.top().label() + "**\nColour in play: " + COLOR_EMOJI[this.currentColor] + "\nCurrent turn: " + this.mention(this.currentId) + "\nDirection: " + arrow,
      { emoji: "\u{1F3B2}", phase: "play", host: this.hostName, hostAvatar: this.hostAvatar, footer: gameFooter("UNO", this.hostName, { extra: this.players.length + " players" }), fields: [["Turn order", counts + pending, false]] },
    )
  }

  async begin(dest: any): Promise<void> {
    const user = destUser(dest)
    this.hostName = getattr(user, "displayName", user.name)
    this.hostAvatar = avatarUrl(user)
    this.lobbyView = new LobbyView(this)
    this.message = await sendDest(dest, { embeds: [this.lobbyEmbed().toEmbed()] })
  }

  async refresh(interaction: any = null, view: any = null): Promise<void> {
    if (!this.message) return
    const card = this.started ? this.boardEmbed() : this.lobbyEmbed()
    const useView = view ?? (this.started ? this.playView : this.lobbyView)
    try {
      if (interaction && interaction.response && !interaction.response.isDone?.()) {
        await interaction.response.editMessage(mergeCardAndView(card, useView))
      } else {
        await this.message.edit(mergeCardAndView(card, useView))
      }
    } catch {}
  }

  async addPlayer(interaction: any): Promise<void> {
    if (this.started || this.finished) {
      await interaction.response.sendMessage(textLayout("The game has already started."), { ephemeral: true })
      return
    }
    const uid = interaction.user.id
    if (this.players.includes(uid)) {
      await interaction.response.sendMessage(textLayout("You're already in the lobby."), { ephemeral: true })
      return
    }
    if (this.players.length >= MAX_PLAYERS) {
      await interaction.response.sendMessage(textLayout("The lobby is full (10 players)."), { ephemeral: true })
      return
    }
    this.players.push(uid)
    await this.refresh(interaction)
  }

  async removePlayer(interaction: any): Promise<void> {
    const uid = interaction.user.id
    if (!this.players.includes(uid)) {
      await interaction.response.sendMessage(textLayout("You're not in this game."), { ephemeral: true })
      return
    }
    if (!this.started) {
      if (uid === this.hostId && this.players.length > 1) {
        this.players.splice(this.players.indexOf(uid), 1)
        this.hostId = this.players[0]
      } else if (uid === this.hostId) {
        if (this.lobbyView) this.lobbyView.stop?.()
        await this.finish("UNO lobby closed \u2014 the host left.")
        return
      } else {
        this.players.splice(this.players.indexOf(uid), 1)
      }
      await this.refresh(interaction)
      return
    }
    const wasCurrent = uid === this.currentId
    const idx = this.players.indexOf(uid)
    this.players.splice(idx, 1)
    this.hands.delete(uid)
    if (this.unoPending === uid) this.unoPending = null
    if (this.players.length < 2) {
      if (this.playView) {
        for (const child of this.playView.children ?? []) {
          if (child?.disabled !== undefined || child?.constructor?.name === "Button") child.disabled = true
        }
        this.playView.stop?.()
      }
      await interaction.response.editMessage(mergeCardAndView(embed("UNO ended", interaction.user.mention + " left, and there aren't enough players to continue.", { color: WARNING }), this.playView))
      this._cancelTurn()
      await this.finish("UNO ended \u2014 " + interaction.user.mention + " left, and there aren't enough players to continue.")
      return
    }
    if (wasCurrent) {
      this.turnIndex = idx % this.players.length
      this._openCatchWindowClear()
    } else if (this.turnIndex > idx) {
      this.turnIndex -= 1
    }
    await this.refresh(interaction)
    if (wasCurrent) this._armTurnTimer()
  }

  async startGame(interaction: any): Promise<void> {
    if (interaction.user.id !== this.hostId) {
      await interaction.response.sendMessage(textLayout("Only the host can start the game."), { ephemeral: true })
      return
    }
    if (this.players.length < 2) {
      await interaction.response.sendMessage(textLayout("Need at least 2 players to start."), { ephemeral: true })
      return
    }
    if (this.started) {
      await interaction.response.sendMessage(textLayout("It's already started."), { ephemeral: true })
      return
    }
    this.started = true
    if (this.lobbyView) this.lobbyView.stop?.()
    this.drawPile = buildDeck()
    this.players.sort(() => Math.random() - 0.5)
    for (const uid of this.players) {
      this.hands.set(uid, [this.drawPile.pop()!, this.drawPile.pop()!, this.drawPile.pop()!, this.drawPile.pop()!, this.drawPile.pop()!, this.drawPile.pop()!, this.drawPile.pop()!])
    }
    let first = this.drawPile.pop()!
    while (first.kind === "wild4") {
      this.drawPile.push(first)
      this.drawPile.sort(() => Math.random() - 0.5)
      first = this.drawPile.pop()!
    }
    this.discard = [first]
    if (first.kind === "wild") {
      this.currentColor = COLORS[Math.floor(Math.random() * COLORS.length)]
    } else {
      this.currentColor = first.color ?? "red"
    }
    this.turnIndex = 0
    if (first.kind === "skip") {
      this.turnIndex = 1 % this.players.length
    } else if (first.kind === "reverse") {
      this.direction = -1
      this.turnIndex = 0
    } else if (first.kind === "draw2") {
      this.drawCards(this.currentId, 2)
      this.turnIndex = 1 % this.players.length
    }
    this.playView = new PlayView(this)
    await this.refresh(interaction, this.playView)
    this._armTurnTimer()
  }

  _cancelTurn(): void {
    if (this.turnTask) {
      clearTimeout(this.turnTask)
      this.turnTask = null
    }
  }

  _armTurnTimer(): void {
    this._cancelTurn()
    this.turnTask = setTimeout(async () => {
      await this._turnTimeout()
    }, TURN_SECONDS * 1000) as unknown as NodeJS.Timeout
  }

  _openCatchWindowClear(): void {
    this.unoPending = null
    this.unoCalled = false
  }

  async _turnTimeout(): Promise<void> {
    if (this.finished || !this.started) return
    const uid = this.currentId
    this.drawCards(uid, 1)
    this._openCatchWindowClear()
    this._advance()
    await this.refresh()
    this._armTurnTimer()
  }

  _advance(steps: number = 1): void {
    if (!this.players.length) return
    this.turnIndex = ((this.turnIndex + this.direction * steps) % this.players.length + this.players.length) % this.players.length
  }

  async callUno(interaction: any): Promise<void> {
    const uid = interaction.user.id
    if (!this.started || !this.players.includes(uid)) {
      await interaction.response.sendMessage(textLayout("You're not in this game."), { ephemeral: true })
      return
    }
    if ((this.hands.get(uid) ?? []).length !== 1) {
      await interaction.response.sendMessage(textLayout("You can only call UNO when you have exactly one card."), { ephemeral: true })
      return
    }
    this.unoPending = uid
    this.unoCalled = true
    await interaction.response.sendMessage(textLayout("UNO!"), { ephemeral: true })
    await this.refresh()
  }

  async catchUno(interaction: any): Promise<void> {
    const uid = interaction.user.id
    if (!this.started || !this.players.includes(uid)) {
      await interaction.response.sendMessage(textLayout("You're not in this game."), { ephemeral: true })
      return
    }
    if (!this.unoPending || this.unoCalled || this.unoPending === uid) {
      await interaction.response.sendMessage(textLayout("There's nobody to catch right now."), { ephemeral: true })
      return
    }
    const target = this.unoPending
    this.drawCards(target, 2)
    this._openCatchWindowClear()
    await interaction.response.sendMessage(textLayout("Caught " + this.mention(target) + " \u2014 they draw 2."), { ephemeral: true })
    await this.refresh()
  }

  async showHand(interaction: any): Promise<void> {
    const uid = interaction.user.id
    if (!this.started || !this.players.includes(uid)) {
      await interaction.response.sendMessage(textLayout("You're not in this game."), { ephemeral: true })
      return
    }
    const hand = this.hands.get(uid) ?? []
    const playable = hand.filter((c) => c.playableOn(this.top(), this.currentColor, hand))
    const lines = hand.map((c) => "\u2022 " + c.label())
    const e = gameEmbed(
      "Your hand",
      lines.length ? lines.join("\n") : "(no cards)",
      { emoji: "\u{1F3B2}", phase: "play", host: this.hostName, hostAvatar: this.hostAvatar, footer: gameFooter("UNO", this.hostName, { extra: "your hand" }) },
    )
    if (uid !== this.currentId) {
      await interaction.response.sendMessage(e.toLayout(), { ephemeral: true })
      return
    }
    await interaction.response.sendMessage(mergeCardAndView(e, new HandView(this, uid, playable)), { ephemeral: true })
  }

  async playCard(interaction: any, card: Card): Promise<void> {
    const uid = interaction.user.id
    if (!this.started || uid !== this.currentId) {
      await interaction.response.sendMessage(textLayout("It's not your turn."), { ephemeral: true })
      return
    }
    const hand = this.hands.get(uid) ?? []
    if (!hand.includes(card) || !card.playableOn(this.top(), this.currentColor, hand)) {
      await interaction.response.sendMessage(textLayout("You can't play that card."), { ephemeral: true })
      return
    }
    if (card.kind === "wild" || card.kind === "wild4") {
      await interaction.response.sendMessage("Choose a colour for your wild.", { view: new WildColorView(this, uid, card), ephemeral: true })
      return
    }
    await this._applyPlay(interaction, uid, card, card.color ?? this.currentColor)
  }

  async playWild(interaction: any, card: Card, color: string): Promise<void> {
    const uid = interaction.user.id
    if (uid !== this.currentId || !(this.hands.get(uid) ?? []).includes(card)) {
      await interaction.response.sendMessage(textLayout("You can't play that now."), { ephemeral: true })
      return
    }
    await this._applyPlay(interaction, uid, card, color)
  }

  async _applyPlay(interaction: any, uid: number, card: Card, color: string): Promise<void> {
    const hand = this.hands.get(uid) ?? []
    const idx = hand.indexOf(card)
    if (idx >= 0) hand.splice(idx, 1)
    if (card.kind === "wild" || card.kind === "wild4") {
      const wc = new Card(null, card.kind)
      this.discard.push(wc)
    } else {
      this.discard.push(card)
    }
    this.currentColor = color
    const remaining = hand.length
    if (remaining === 1) {
      this.unoPending = uid
      this.unoCalled = false
    } else {
      this._openCatchWindowClear()
    }
    if (remaining === 0) {
      this.finished = true
      this._cancelTurn()
      if (this.playView) {
        for (const child of this.playView.children ?? []) {
          if (child?.disabled !== undefined || child?.constructor?.name === "Button") child.disabled = true
        }
        this.playView.stop?.()
      }
      const awarded = await this.bot.gameSessions.awardXp?.(this.bot, interaction.user, this.channel, UNO_XP) ?? UNO_XP
      const e = resultEmbed(
        "UNO!",
        interaction.user.mention + " played " + card.label() + " and went out!",
        { emoji: "\u{1F3B2}", phase: "win", xp: awarded, playAgain: "Start a fresh lobby with .uno.", winnerAvatar: avatarUrl(interaction.user), host: this.hostName, hostAvatar: this.hostAvatar },
      )
      if (!interaction.response?.isDone?.()) {
        await interaction.response.editMessage(textLayout("You win!"))
      } else {
        try { await interaction.editOriginalResponse({ content: "You win!", embeds: [], components: [] }) } catch {}
      }
      if (this.message) {
        try { await this.message.edit(mergeCardAndView(e, this.playView)) } catch {}
      }
      await this.finish("\u{1F3C6} " + interaction.user.mention + " won UNO! (+[" + awarded + "] XP)")
      return
    }
    if (card.kind === "reverse") {
      if (this.players.length === 2) {
        this._advance(2)
      } else {
        this.direction *= -1
        this._advance(1)
      }
    } else if (card.kind === "skip") {
      this._advance(2)
    } else if (card.kind === "draw2") {
      this._advance(1)
      this.drawCards(this.currentId, 2)
      this._advance(1)
    } else if (card.kind === "wild4") {
      this._advance(1)
      this.drawCards(this.currentId, 4)
      this._advance(1)
    } else {
      this._advance(1)
    }
    if (!interaction.response?.isDone?.()) {
      await interaction.response.editMessage(textLayout("Played " + card.label() + "."))
    } else {
      try { await interaction.editOriginalResponse({ content: "Played " + card.label() + ".", embeds: [], components: [] }) } catch {}
    }
    await this.refresh()
    this._armTurnTimer()
  }

  async drawFromHand(interaction: any): Promise<void> {
    const uid = interaction.user.id
    if (uid !== this.currentId) {
      await interaction.response.sendMessage(textLayout("It's not your turn."), { ephemeral: true })
      return
    }
    const taken = this.drawCards(uid, 1)
    this._openCatchWindowClear()
    if (taken.length && taken[0].playableOn(this.top(), this.currentColor, this.hands.get(uid) ?? [])) {
      await interaction.response.sendMessage("You drew " + taken[0].label() + ". You can play it or keep it.", { view: new DrawnCardView(this, uid, taken[0]), ephemeral: true })
      return
    }
    const label = taken.length ? taken[0].label() : "nothing"
    this._advance(1)
    await interaction.response.sendMessage(textLayout("You drew " + label + ". Your turn is over."), { ephemeral: true })
    await this.refresh()
    this._armTurnTimer()
  }

  async keepDrawn(interaction: any): Promise<void> {
    if (interaction.user.id !== this.currentId) {
      await interaction.response.sendMessage(textLayout("It's not your turn."), { ephemeral: true })
      return
    }
    this._advance(1)
    await interaction.response.editMessage({ content: "Kept the card. Turn passed.", embeds: [], components: [] })
    await this.refresh()
    this._armTurnTimer()
  }
}

class LobbyView {
  game: UnoGame

  constructor(game: UnoGame) {
    this.game = game
  }

  async onTimeout(): Promise<void> {
    if (this.game.started || this.game.finished) return
    if (this.game.message) {
      try { await this.game.message.edit(embed("UNO lobby closed", "The lobby timed out.", { color: WARNING }).toLayout()) } catch {}
    }
    await this.game.finish("\u23F1 UNO lobby timed out.")
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const join = new ButtonBuilder().setCustomId("uno:join").setLabel("\u2795 Join").setStyle(ButtonStyle.Primary)
    const start = new ButtonBuilder().setCustomId("uno:start").setLabel("\u25B6\uFE0F Start").setStyle(ButtonStyle.Success)
    const leave = new ButtonBuilder().setCustomId("uno:leave").setLabel("\u25B2 Leave").setStyle(ButtonStyle.Secondary)
    return [new ActionRowBuilder().addComponents(join, start, leave)]
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    if (customId === "uno:join") {
      await this.game.addPlayer(interaction)
    } else if (customId === "uno:start") {
      await this.game.startGame(interaction)
    } else if (customId === "uno:leave") {
      await this.game.removePlayer(interaction)
    }
  }
}

class PlayView {
  game: UnoGame

  constructor(game: UnoGame) {
    this.game = game
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const hand = new ButtonBuilder().setCustomId("uno:hand").setLabel("\u{1F3B2} View Hand").setStyle(ButtonStyle.Primary)
    const uno = new ButtonBuilder().setCustomId("uno:uno").setLabel("\u{1F4D3} UNO!").setStyle(ButtonStyle.Success)
    const catchBtn = new ButtonBuilder().setCustomId("uno:catch").setLabel("\u{1F645} Catch").setStyle(ButtonStyle.Danger)
    const leave = new ButtonBuilder().setCustomId("uno:leave").setLabel("\u{1F6AA} Leave").setStyle(ButtonStyle.Secondary)
    return [new ActionRowBuilder().addComponents(hand, uno, catchBtn, leave)]
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    if (customId === "uno:hand") {
      await this.game.showHand(interaction)
    } else if (customId === "uno:uno") {
      await this.game.callUno(interaction)
    } else if (customId === "uno:catch") {
      await this.game.catchUno(interaction)
    } else if (customId === "uno:leave") {
      await this.game.removePlayer(interaction)
    }
  }
}

class HandView {
  game: UnoGame
  userId: number
  playable: Card[]

  constructor(game: UnoGame, userId: number, playable: Card[]) {
    this.game = game
    this.userId = userId
    this.playable = playable
  }

  build(): any {
    const { SelectBuilder, SelectOptionBuilder, ActionRowBuilder, ButtonBuilder, ButtonStyle } = require("discord.js")
    const rows: any[] = []
    if (this.playable.length) {
      const options = this.playable.slice(0, 25).map((card, i) => new SelectOptionBuilder().setLabel(card.label().slice(0, 100)).setValue(String(i)))
      const select = new SelectBuilder().setCustomId("uno:play_select").setPlaceholder("Play a card\u2026").setMinValues(1).setMaxValues(1).addOptions(options)
      rows.push(new ActionRowBuilder().addComponents(select))
    }
    const draw = new ButtonBuilder().setCustomId("uno:draw").setLabel("\u{1F3B2} Draw").setStyle(ButtonStyle.Secondary)
    rows.push(new ActionRowBuilder().addComponents(draw))
    return rows
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    if (customId === "uno:play_select") {
      if (interaction.user.id !== this.userId) {
        await interaction.response.sendMessage(textLayout("This isn't your hand."), { ephemeral: true })
        return
      }
      const idx = Number(interaction.values?.[0])
      const card = this.playable[idx]
      await this.game.playCard(interaction, card)
    } else if (customId === "uno:draw") {
      if (interaction.user.id !== this.userId) {
        await interaction.response.sendMessage(textLayout("This isn't your hand."), { ephemeral: true })
        return
      }
      await this.game.drawFromHand(interaction)
    }
  }
}

class WildColorView {
  game: UnoGame
  userId: number
  card: Card

  constructor(game: UnoGame, userId: number, card: Card) {
    this.game = game
    this.userId = userId
    this.card = card
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const rows: any[] = []
    for (const [color, label, style] of [
      ["red", "\u{1F534} Red", ButtonStyle.Danger],
      ["yellow", "\u{1F7E8} Yellow", ButtonStyle.Secondary],
      ["green", "\u{1F7E9} Green", ButtonStyle.Success],
      ["blue", "\u{1F535} Blue", ButtonStyle.Primary],
    ]) {
      const btn = new ButtonBuilder().setCustomId("uno:wild:" + color).setLabel(label).setStyle(style)
      rows.push(new ActionRowBuilder().addComponents(btn))
    }
    return rows
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    const m = customId.match(/^uno:wild:(.+)$/)
    if (!m) return
    if (interaction.user.id !== this.userId) {
      await interaction.response.sendMessage(textLayout("This isn't your play."), { ephemeral: true })
      return
    }
    await this.game.playWild(interaction, this.card, m[1])
  }
}

class DrawnCardView {
  game: UnoGame
  userId: number
  card: Card

  constructor(game: UnoGame, userId: number, card: Card) {
    this.game = game
    this.userId = userId
    this.card = card
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const play = new ButtonBuilder().setCustomId("uno:draw_play").setLabel("\u25B6\uFE0F Play it").setStyle(ButtonStyle.Success)
    const keep = new ButtonBuilder().setCustomId("uno:draw_keep").setLabel("\u270B Keep it").setStyle(ButtonStyle.Secondary)
    return [new ActionRowBuilder().addComponents(play, keep)]
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    if (interaction.user.id !== this.userId) {
      await interaction.response.sendMessage(textLayout("This isn't your card."), { ephemeral: true })
      return
    }
    if (customId === "uno:draw_play") {
      await this.game.playCard(interaction, this.card)
    } else if (customId === "uno:draw_keep") {
      await this.game.keepDrawn(interaction)
    }
  }
}

export class Uno extends BaseCog {
  constructor(bot: SocializeBot) {
    super(bot)
  }

  async startLobby(dest: any): Promise<void> {
    const guild = dest.guild
    if (guild && !(await this.bot.db.isGameEnabled(guild.id, "uno"))) {
      await sendDest(dest, { embeds: [embed("Game disabled", "UNO is disabled in this server.", { color: WARNING }).toEmbed()] })
      return
    }
    const factory = (bot: SocializeBot, channel: any, hostId: number) => new UnoGame(bot, channel, hostId)
    const game = await launchChannelGame(dest, this.bot, factory)
    if (!game) return
    try {
      await (game as UnoGame).begin(dest)
    } catch {
      await game.finish()
      throw new Error("UNO game failed to start")
    }
  }

  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".uno")) return
      if (!message.guild) return
      await this.startLobby(message)
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Uno(bot)
  cog.setup()
}
