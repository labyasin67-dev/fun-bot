import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, V2Card, textLayout } from "../utils"
import { Message, VoiceState, VoiceBasedChannel, GuildMember, ChannelType, Collection } from "discord.js"
import { mergeCardAndView } from "./components_v2"

const JTC_CHANNEL_NAME = "\u2795 Join to Create"
const JTC_CATEGORY_NAME = "Voice Channels"

function humansIn(channel: VoiceBasedChannel): GuildMember[] {
  return Array.from(channel.members.values()).filter((m) => !m.user.bot)
}

async function channelSend(channel: Message["channel"], opts: unknown, extra?: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown, e?: unknown) => Promise<unknown>)(opts, extra)
  }
}

export class RenameModal {
  private cog: any
  private channel: VoiceBasedChannel

  constructor(cog: any, channel: VoiceBasedChannel) {
    this.cog = cog
    this.channel = channel
  }

  build(): any {
    const { TextInputBuilder, TextInputStyle, ModalBuilder, ActionRowBuilder } = require("discord.js")
    const input = new TextInputBuilder()
      .setCustomId("vc_name")
      .setLabel("New name")
      .setPlaceholder("e.g. Movie night")
      .setMinLength(1)
      .setMaxLength(100)
      .setRequired(true)
      .setStyle(TextInputStyle.Short)
    input.setDefault(this.channel.name)
    const row = new ActionRowBuilder().addComponents(input)
    return new ModalBuilder().setCustomId("vc_rename_modal").setTitle("Rename voice channel").addComponents(row)
  }

  async onSubmit(interaction: any): Promise<void> {
    await this.cog.renameChannel(interaction, this.channel, String(interaction.fields?.getTextInputValue?.("vc_name")).trim())
  }
}

export class LimitModal {
  private cog: any
  private channel: VoiceBasedChannel

  constructor(cog: any, channel: VoiceBasedChannel) {
    this.cog = cog
    this.channel = channel
  }

  build(): any {
    const { TextInputBuilder, TextInputStyle, ModalBuilder, ActionRowBuilder } = require("discord.js")
    const input = new TextInputBuilder()
      .setCustomId("vc_limit")
      .setLabel("Limit (0 for unlimited)")
      .setPlaceholder("0\u201399")
      .setMinLength(1)
      .setMaxLength(2)
      .setRequired(true)
      .setStyle(TextInputStyle.Short)
    input.setDefault(String(this.channel.userLimit ?? 0))
    const row = new ActionRowBuilder().addComponents(input)
    return new ModalBuilder().setCustomId("vc_limit_modal").setTitle("Set a user limit").addComponents(row)
  }

  async onSubmit(interaction: any): Promise<void> {
    const raw = String(interaction.fields?.getTextInputValue?.("vc_limit")).trim()
    if (!/^\d+$/.test(raw)) {
      await interaction.response.sendMessage(textLayout("Enter a number from 0 to 99."), { ephemeral: true })
      return
    }
    await this.cog.setLimit(interaction, this.channel, Number(raw))
  }
}

export class VoiceControlView {
  private cog: any

  constructor(cog: any) {
    this.cog = cog
  }

  private _channel(interaction: any): VoiceBasedChannel | null {
    const ch = interaction.channel
    return ch && ch.type === ChannelType.GuildVoice ? ch : null
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder, UserSelectMenuBuilder } = require("discord.js")
    const lock = new ButtonBuilder().setCustomId("jtc:lock").setLabel("Lock").setEmoji("\u{1F512}").setStyle(ButtonStyle.Secondary)
    const unlock = new ButtonBuilder().setCustomId("jtc:unlock").setLabel("Unlock").setEmoji("\u{1F513}").setStyle(ButtonStyle.Secondary)
    const limit = new ButtonBuilder().setCustomId("jtc:limit").setLabel("Limit").setEmoji("\u{1F465}").setStyle(ButtonStyle.Secondary)
    const rename = new ButtonBuilder().setCustomId("jtc:rename").setLabel("Rename").setEmoji("\u{270F}\u{FE0F}").setStyle(ButtonStyle.Secondary)
    const claim = new ButtonBuilder().setCustomId("jtc:claim").setLabel("Claim").setEmoji("\u{1F451}").setStyle(ButtonStyle.Primary)
    const row1 = new ActionRowBuilder().addComponents(lock, unlock, limit, rename, claim)

    const kick = new UserSelectMenuBuilder().setCustomId("jtc:kick").setPlaceholder("Kick a member\u2026").setMinValues(1).setMaxValues(1)
    const row2 = new ActionRowBuilder().addComponents(kick)

    const permit = new UserSelectMenuBuilder().setCustomId("jtc:permit").setPlaceholder("Permit a member (when locked)\u2026").setMinValues(1).setMaxValues(1)
    const row3 = new ActionRowBuilder().addComponents(permit)

    return [row1, row2, row3]
  }

  async handleInteraction(interaction: any): Promise<void> {
    const customId = interaction.customId
    const channel = this._channel(interaction)
    if (channel === null) {
      await interaction.response.sendMessage(textLayout("Use this in the voice channel chat."), { ephemeral: true })
      return
    }

    if (customId === "jtc:lock") {
      await this.cog.lockChannel(interaction, channel)
    } else if (customId === "jtc:unlock") {
      await this.cog.unlockChannel(interaction, channel)
    } else if (customId === "jtc:limit") {
      const err = await this.cog.ownerError(interaction.user, channel)
      if (err) {
        await interaction.response.sendMessage(textLayout(err), { ephemeral: true })
        return
      }
      await interaction.response.showModal(new LimitModal(this.cog, channel).build())
    } else if (customId === "jtc:rename") {
      const err = await this.cog.ownerError(interaction.user, channel)
      if (err) {
        await interaction.response.sendMessage(textLayout(err), { ephemeral: true })
        return
      }
      await interaction.response.showModal(new RenameModal(this.cog, channel).build())
    } else if (customId === "jtc:claim") {
      await this.cog.claimChannel(interaction, channel)
    } else if (customId === "jtc:kick") {
      const user = interaction.values?.[0]
      if (!user) return
      const member = channel.guild.members.cache.get(user.id)
      if (!member) {
        await interaction.response.sendMessage(textLayout("I couldn't find that member."), { ephemeral: true })
        return
      }
      await this.cog.kickMember(interaction, channel, member)
    } else if (customId === "jtc:permit") {
      const user = interaction.values?.[0]
      if (!user) return
      const member = channel.guild.members.cache.get(user.id)
      if (!member) {
        await interaction.response.sendMessage(textLayout("I couldn't find that member."), { ephemeral: true })
        return
      }
      await this.cog.permitMember(interaction, channel, member)
    }
  }
}

export class Voice extends BaseCog {
  private _locks: Map<number, Promise<void>> = new Map()
  private _cleaned = false

  guildLock(guildId: number): Promise<void> {
    let p = this._locks.get(guildId)
    if (!p) {
      p = (async () => {})()
      this._locks.set(guildId, p)
    }
    return p
  }

  async cogLoad(): Promise<void> {
    // Persistent view registration would go here
  }

  async onReady(): Promise<void> {
    if (this._cleaned) return
    this._cleaned = true
    await this._cleanupTempChannels()
  }

  async _cleanupTempChannels(): Promise<void> {
    const rows = await this.bot.db.allTempVoice()
    for (const row of rows) {
      const guild = this.bot.guilds.cache.get(String(row.guild_id))
      const channel = guild?.channels.cache.get(String(row.channel_id))
      if (!channel || channel.type !== ChannelType.GuildVoice) {
        await this.bot.db.deleteTempVoice(Number(row.channel_id))
        continue
      }
      if (humansIn(channel).length === 0) {
        try { await channel.delete("Empty temporary voice channel (startup cleanup)") } catch {}
        await this.bot.db.deleteTempVoice(Number(channel.id))
      }
    }
  }

  async ownerError(user: { id: string }, channel: VoiceBasedChannel): Promise<string | null> {
    const row = await this.bot.db.getTempVoice(Number(channel.id))
    if (!row) return "This isn't a temporary voice channel I created."
    if (user.id === String(row.owner_id)) return null
    const member = channel.guild.members.cache.get(user.id)
    if (member && member.permissions.has("ManageChannels")) return null
    return "Only the channel owner can do that."
  }

  panelEmbed(channel: VoiceBasedChannel, ownerId: string): V2Card {
    const e = embed(
      "Voice channel controls",
      "Owner: <@" + ownerId + ">\n\n" +
      "Use the buttons below, or:\n" +
      "`.vc lock` \u00B7 `.vc unlock` \u00B7 `.vc limit <n>` \u00B7 `.vc rename <name>`\n" +
      "`.vc kick @user` \u00B7 `.vc permit @user` \u00B7 `.vc claim`",
    )
    e.addField("Channel", channel.toString(), true)
    const limit = channel.userLimit ? String(channel.userLimit) : "Unlimited"
    e.addField("Limit", limit, true)
    return e
  }

  private async _reply(dest: { response?: { isDone: () => boolean; followup: { send: (opts: any) => Promise<unknown> }; sendMessage: (opts: any) => Promise<unknown> }; send?: (opts: any) => Promise<unknown>; channel: any }, opts: { card?: V2Card | null; content?: string | null; ephemeral?: boolean }): Promise<void> {
    const card = opts.card ?? null
    const embedObj = card ? card.toEmbed() : null
    const sendOpts = { embeds: embedObj ? [embedObj] : [], ephemeral: opts.ephemeral }
    if (dest.response && !dest.response.isDone()) {
      await dest.response.sendMessage(sendOpts)
    } else if (dest.send) {
      await dest.send(sendOpts)
    } else if ("send" in dest.channel) {
      await dest.channel.send?.(sendOpts)
    }
  }

  async setupjtc(ctx: { guild: any; member: any; interaction?: { defer: () => Promise<void> }; channel: Message["channel"]; defer?: () => Promise<void>; send: (opts: any) => Promise<unknown> }, channel: VoiceBasedChannel | null, category: any | null): Promise<void> {
    const guild = ctx.guild
    const me = guild.members.cache.get(guild.members.me?.id ?? "")
    if (ctx.interaction) await ctx.interaction.defer()

    if (!category && channel && (channel.type as ChannelType) === ChannelType.GuildCategory) category = channel
    if (!category) {
      category = await guild.channels.create({ name: JTC_CATEGORY_NAME, type: ChannelType.GuildCategory, reason: "Join to Create setup" })
    }
    if (!channel) {
      channel = await guild.channels.create({ name: JTC_CHANNEL_NAME, type: ChannelType.GuildVoice, parent: category.id, reason: "Join to Create setup" })
    } else if (channel && channel.parentId && category && channel.parentId !== category.id) {
      try { await channel.edit({ parent: category.id, reason: "Join to Create setup" }) } catch {}
    }
    if (!channel || !category) return

    await this.bot.db.updateSettings(Number(guild.id), { jtc_channel_id: Number(channel.id), jtc_category_id: category.id })
    if ("send" in ctx.channel) {
      await ctx.channel.send(embed(
        "Join to Create is ready",
        "Members who join " + channel.toString() + " will get their own temporary voice channel in **\u002A" + category.name + "\u002A**.\nOwners can use \`.vc\` commands or the control panel posted in the channel chat.",
        { color: SUCCESS },
      ).toLayout())
    }
  }

  async onVoiceStateUpdate(oldState: VoiceState, newState: VoiceState): Promise<void> {
    const member = newState.member
    if (!member || member.user.bot) return
    const oldCh = oldState.channel
    const newCh = newState.channel
    if (oldCh === newCh) return

    const settings = await this.bot.db.getSettings(Number(member.guild.id))
    const jtcId = settings?.jtc_channel_id ? Number(settings.jtc_channel_id) : null

    if (newCh && jtcId && Number(newCh.id) === jtcId) {
      await this._createOrTransfer(member, settings)
    }

    if (oldCh && oldCh !== newCh) {
      await this._maybeDeleteEmpty(oldCh)
    }
  }

  async _createOrTransfer(member: GuildMember, settings: any): Promise<void> {
    const guild = member.guild
    const existing = await this.bot.db.tempVoiceForOwner(Number(guild.id), Number(member.user.id))
    if (existing) {
      const channel = guild.channels.cache.get(String(existing.channel_id))
      if (channel && channel.type === ChannelType.GuildVoice) {
        try { await member.voice?.setChannel(channel) } catch {}
        return
      } else {
        await this.bot.db.deleteTempVoice(Number(existing.channel_id))
      }
    }

    const categoryId = settings?.jtc_category_id ? Number(settings.jtc_category_id) : null
    let category = categoryId ? guild.channels.cache.get(String(categoryId)) : null
    if (!category) {
      const jtc = settings?.jtc_channel_id ? guild.channels.cache.get(String(settings.jtc_channel_id)) : null
      category = jtc && jtc.type === ChannelType.GuildVoice ? jtc.parent : null
    }

    const name = member.displayName.slice(0, 80) + "'s Channel"
    const me = guild.members.me
    const overwrites: Record<string, any> = {}
    overwrites[guild.id] = { connect: true, viewChannel: true }
    overwrites[member.user.id] = { connect: true, speak: true, stream: true, viewChannel: true, manageChannels: true, moveMembers: true, muteMembers: true, deafenMembers: true }
    if (me) {
      overwrites[me.id] = { connect: true, viewChannel: true, manageChannels: true, moveMembers: true, sendMessages: true, embedLinks: true, readMessageHistory: true }
    }
    let channel: VoiceBasedChannel | null = null
    try {
      channel = await guild.channels.create({ name, type: ChannelType.GuildVoice, parent: category?.id, permissionOverwrites: Object.entries(overwrites).map(([id, perm]) => ({ id, allow: perm.allow, deny: perm.deny })), reason: "Join to Create for " + member.displayName })
    } catch {
      return
    }
    if (!channel) return

    await this.bot.db.addTempVoice(Number(channel.id), Number(guild.id), Number(member.user.id), null)
    try { await member.voice?.setChannel(channel) } catch {}

    try {
      const msg = await channel.send({ embeds: [mergeCardAndView(this.panelEmbed(channel, member.user.id), undefined)] })
      await this.bot.db.setPanelMessage(Number(channel.id), Number(msg.id))
    } catch {}
  }

  async _maybeDeleteEmpty(channel: VoiceBasedChannel): Promise<void> {
    const row = await this.bot.db.getTempVoice(Number(channel.id))
    if (!row) return
    if (humansIn(channel).length > 0) return

    const fresh = channel.guild.channels.cache.get(channel.id)
    if (!fresh || fresh.type !== ChannelType.GuildVoice || humansIn(fresh).length > 0) return
    try { await fresh.delete("Temporary voice channel empty") } catch {}
    await this.bot.db.deleteTempVoice(Number(channel.id))
  }

  async _resolveTemp(dest: { user: { id: string }; guild: any; channel: { send?: (opts: any) => Promise<unknown> }; response?: { isDone: () => boolean; followup: { send: (opts: any) => Promise<unknown> }; sendMessage: (opts: any) => Promise<unknown> } }, guild: any): Promise<{ channel: VoiceBasedChannel | null }> {
    const user = dest.user
    if (!guild) {
      await this._reply(dest, { card: embed("Server only", "Use this in a server.", { color: DANGER }), ephemeral: true })
      return { channel: null }
    }
    const member = guild.members.cache.get(user.id)
    let channel = member?.voice?.channel
    if (channel && channel.type === ChannelType.GuildVoice) {
      const row = await this.bot.db.getTempVoice(Number(channel.id))
      if (row) return { channel }
    }
    const owned = await this.bot.db.tempVoiceForOwner(Number(guild.id), Number(user.id))
    if (owned) {
      const found = guild.channels.cache.get(String(owned.channel_id))
      if (found && found.type === ChannelType.GuildVoice) return { channel: found }
    }
    await this._reply(dest, { card: embed("No temporary channel", "Join the Join to Create voice channel first, then use this from your personal channel.", { color: DANGER }), ephemeral: true })
    return { channel: null }
  }

  async lockChannel(dest: any, channel: VoiceBasedChannel): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    const row = await this.bot.db.getTempVoice(Number(channel.id))
    const ownerId = row ? String(row.owner_id) : user.id
    const owner = channel.guild.members.cache.get(ownerId)
    const overwrites: Record<string, any> = {}
    for (const p of channel.permissionOverwrites.cache.values()) {
      overwrites[p.id] = { allow: p.allow, deny: p.deny }
    }
    overwrites[channel.guild.id] = { connect: false, viewChannel: true }
    if (owner) {
      const current = overwrites[owner.id] || {}
      current.connect = true
      current.viewChannel = true
      overwrites[owner.id] = current
    }
    try {
      await channel.edit({ permissionOverwrites: Object.entries(overwrites).map(([id, perm]) => ({ id, allow: perm.allow, deny: perm.deny })), reason: "Lock temporary voice channel" })
    } catch (e: any) {
      await this._reply(dest, { card: embed("Couldn't lock", String(e), { color: DANGER }), ephemeral: true })
      return
    }
    await this.bot.db.setTempLocked(Number(channel.id), true)
    await this._reply(dest, { card: embed("Channel locked", channel.toString() + " is locked. Use \`.vc permit @user\` to let someone in.", { color: SUCCESS }), ephemeral: true })
  }

  async unlockChannel(dest: any, channel: VoiceBasedChannel): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    const overwrites: Record<string, any> = {}
    for (const p of channel.permissionOverwrites.cache.values()) {
      overwrites[p.id] = { allow: p.allow, deny: p.deny }
    }
    overwrites[channel.guild.id] = { connect: true, viewChannel: true }
    try {
      await channel.edit({ permissionOverwrites: Object.entries(overwrites).map(([id, perm]) => ({ id, allow: perm.allow, deny: perm.deny })), reason: "Unlock temporary voice channel" })
    } catch (e: any) {
      await this._reply(dest, { card: embed("Couldn't unlock", String(e), { color: DANGER }), ephemeral: true })
      return
    }
    await this.bot.db.setTempLocked(Number(channel.id), false)
    await this._reply(dest, { card: embed("Channel unlocked", channel.toString() + " is open again.", { color: SUCCESS }), ephemeral: true })
  }

  async setLimit(dest: any, channel: VoiceBasedChannel, limit: number): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    if (limit < 0 || limit > 99) {
      await this._reply(dest, { card: embed("Invalid limit", "Use a number from 0 to 99. 0 means unlimited.", { color: DANGER }), ephemeral: true })
      return
    }
    try { await channel.edit({ userLimit: limit, reason: "Temporary voice channel limit" }) } catch (e: any) {
      await this._reply(dest, { card: embed("Couldn't set the limit", String(e), { color: DANGER }), ephemeral: true })
      return
    }
    const text = limit === 0 ? "Unlimited" : String(limit)
    await this._reply(dest, { card: embed("Limit updated", channel.toString() + " now has a user limit of **" + text + "**.", { color: SUCCESS }), ephemeral: true })
  }

  async renameChannel(dest: any, channel: VoiceBasedChannel, name: string): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    name = name.trim().slice(0, 100)
    if (!name) {
      await this._reply(dest, { card: embed("Invalid name", "Give the channel a name.", { color: DANGER }), ephemeral: true })
      return
    }
    try { await channel.edit({ name, reason: "Temporary voice channel rename" }) } catch (e: any) {
      await this._reply(dest, { card: embed("Couldn't rename", String(e), { color: DANGER }), ephemeral: true })
      return
    }
    await this._reply(dest, { card: embed("Renamed", "The channel is now **" + name + "**.", { color: SUCCESS }), ephemeral: true })
  }

  async kickMember(dest: any, channel: VoiceBasedChannel, target: GuildMember): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    if (target.user.id === user.id) {
      await this._reply(dest, { content: "You can't kick yourself. Just leave the channel.", ephemeral: true })
      return
    }
    if (!target.voice || !target.voice.channel || target.voice.channel.id !== channel.id) {
      await this._reply(dest, { content: target.toString() + " isn't in this channel.", ephemeral: true })
      return
    }
    try { await target.voice.setChannel(null, "Kicked from temporary VC by " + user.username) } catch {
      await this._reply(dest, { card: embed("Couldn't kick", "I need the **Move Members** permission.", { color: DANGER }), ephemeral: true })
      return
    }
    await this._reply(dest, { card: embed("Member kicked", target.toString() + " was disconnected from " + channel.toString() + ".", { color: SUCCESS }), ephemeral: true })
  }

  async permitMember(dest: any, channel: VoiceBasedChannel, target: GuildMember): Promise<void> {
    const user = dest.user
    const err = await this.ownerError(user, channel)
    if (err) {
      await this._reply(dest, { content: err, ephemeral: true })
      return
    }
    const overwrites: Record<string, any> = {}
    for (const p of channel.permissionOverwrites.cache.values()) {
      overwrites[p.id] = { allow: p.allow, deny: p.deny }
    }
    const current = overwrites[target.user.id] || {}
    current.connect = true
    current.viewChannel = true
    overwrites[target.user.id] = current
    try {
      await channel.edit({ permissionOverwrites: Object.entries(overwrites).map(([id, perm]) => ({ id, allow: perm.allow, deny: perm.deny })), reason: "Permit " + target.user.username + " in temporary VC" })
    } catch (e: any) {
      await this._reply(dest, { card: embed("Couldn't permit", String(e), { color: DANGER }), ephemeral: true })
      return
    }
    await this._reply(dest, { card: embed("Member permitted", target.toString() + " can join " + channel.toString() + " even while it's locked.", { color: SUCCESS }), ephemeral: true })
  }

  async claimChannel(dest: any, channel: VoiceBasedChannel): Promise<void> {
    const user = dest.user
    const row = await this.bot.db.getTempVoice(Number(channel.id))
    if (!row) {
      await this._reply(dest, { content: "This isn't a temporary voice channel I created.", ephemeral: true })
      return
    }
    if (user.id === String(row.owner_id)) {
      await this._reply(dest, { content: "You already own this channel.", ephemeral: true })
      return
    }
    const member = channel.guild.members.cache.get(user.id)
    if (!member?.voice?.channel || member.voice.channel.id !== channel.id) {
      await this._reply(dest, { content: "Join the channel first, then claim it.", ephemeral: true })
      return
    }
    const owner = channel.guild.members.cache.get(String(row.owner_id))
    if (owner && owner.voice && owner.voice.channel && owner.voice.channel.id === channel.id) {
      await this._reply(dest, { content: "The owner is still in the channel.", ephemeral: true })
      return
    }
    const overwrites: Record<string, any> = {}
    for (const p of channel.permissionOverwrites.cache.values()) {
      overwrites[p.id] = { allow: p.allow, deny: p.deny }
    }
    if (owner && overwrites[owner.id]) {
      overwrites[owner.id] = { connect: true, viewChannel: true, speak: true }
    }
    overwrites[user.id] = { connect: true, speak: true, stream: true, viewChannel: true, manageChannels: true, moveMembers: true, muteMembers: true, deafenMembers: true }
    try { await channel.edit({ permissionOverwrites: Object.entries(overwrites).map(([id, perm]) => ({ id, allow: perm.allow, deny: perm.deny })), reason: "Claimed by " + user.username }) } catch {}
    await this.bot.db.setTempOwner(Number(channel.id), Number(user.id))
    await this._reply(dest, { card: embed("Channel claimed", user.toString() + " is now the owner of " + channel.toString() + ".", { color: SUCCESS }), ephemeral: true })
  }

  setup(): void {
    this.bot.on("voiceStateUpdate", async (oldState: VoiceState, newState: VoiceState) => {
      await this.onVoiceStateUpdate(oldState, newState)
    })

    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".vc")) return
      if (!message.guild || !message.member) return

      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]

      if (!sub) {
        await channelSend(message.channel, embed(
          "Voice controls",
          "These work on the temporary channel you own:\n" +
          "\u2022 `.vc lock` / `/vc lock` \u2014 only permitted members can join\n" +
          "\u2022 `.vc unlock` / `/vc unlock`\n" +
          "\u2022 `.vc limit <n>` / `/vc limit` \u2014 0 for unlimited\n" +
          "\u2022 `.vc rename <name>` / `/vc rename`\n" +
          "\u2022 `.vc kick @user` / `/vc kick`\n" +
          "\u2022 `.vc permit @user` / `/vc permit` \u2014 allow someone in while locked\n" +
          "\u2022 `.vc claim` / `/vc claim` \u2014 take ownership if the owner left\n\n" +
          "A control panel is also posted in the channel's chat when it's created.",
        ).toLayout())
        return
      }

      if (sub === "setupjtc") {
        if (!message.member.permissions.has("ManageChannels")) return
        const channelMatch = args[2]?.match(/<#(\d+)>/)
        const categoryMatch = args[3]?.match(/<#(\d+)>/)
        const channel = channelMatch ? message.guild.channels.cache.get(channelMatch[1]) : null
        const category = categoryMatch ? message.guild.channels.cache.get(categoryMatch[1]) : null
        await this.setupjtc({ guild: message.guild, member: message.member, channel: message.channel, send: (o) => channelSend(message.channel, o) }, channel as VoiceBasedChannel | null, category)
        return
      }

      const resolve = async (): Promise<{ channel: VoiceBasedChannel | null }> => {
        const user = message.author
        const guild = message.guild
        if (!guild) return { channel: null }
        let ch = message.member!.voice?.channel
        if (ch && ch.type === ChannelType.GuildVoice) {
          const row = await this.bot.db.getTempVoice(Number(ch.id))
          if (row) return { channel: ch }
        }
        const owned = await this.bot.db.tempVoiceForOwner(Number(guild.id), Number(user.id))
        if (owned) {
          const found = guild.channels.cache.get(String(owned.channel_id))
          if (found && found.type === ChannelType.GuildVoice) return { channel: found }
        }
        await channelSend(message.channel, embed("No temporary channel", "Join the Join to Create voice channel first, then use this from your personal channel.", { color: DANGER }).toLayout())
        return { channel: null }
      }

      if (sub === "lock") {
        const result = await resolve()
        if (result.channel) await this.lockChannel(message, result.channel)
      } else if (sub === "unlock") {
        const result = await resolve()
        if (result.channel) await this.unlockChannel(message, result.channel)
      } else if (sub === "limit") {
        const result = await resolve()
        if (result.channel) await this.setLimit(message, result.channel, Number(args[2]) || 0)
      } else if (sub === "rename") {
        const result = await resolve()
        if (result.channel) await this.renameChannel(message, result.channel, args.slice(2).join(" "))
      } else if (sub === "kick") {
        const result = await resolve()
        if (result.channel) {
          const target = message.mentions.members?.first()
          if (target) await this.kickMember(message, result.channel, target)
        }
      } else if (sub === "permit") {
        const result = await resolve()
        if (result.channel) {
          const target = message.mentions.members?.first()
          if (target) await this.permitMember(message, result.channel, target)
        }
      } else if (sub === "claim") {
        if (!message.member?.voice?.channel) {
          await channelSend(message.channel, embed("Join first", "Join the temporary voice channel you want to claim.", { color: DANGER }).toLayout())
          return
        }
        await this.claimChannel(message, message.member.voice.channel)
      }
    })

    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".vcstats")) return
      if (!message.guild) return
      const channels = message.guild.channels.cache.filter((c: any) => c.type === ChannelType.GuildVoice || c.type === ChannelType.GuildStageVoice)
      const sorted = Array.from(channels.values()).sort((a: any, b: any) => humansIn(b).length - humansIn(a).length || a.position - b.position)
      const lines: string[] = []
      for (const ch of sorted) {
        const members = Array.from((ch.members as Collection<string, GuildMember>).values())
        if (!members.length) continue
        const hum = members.filter((m: any) => !m.user.bot)
        const bots = members.filter((m: any) => m.user.bot)
        const extra = bots.length ? " + " + bots.length + " bot" + (bots.length !== 1 ? "s" : "") : ""
        lines.push("\u2022 " + ch.toString() + " \u2014 **" + hum.length + "**" + extra)
      }
      if (!lines.length) {
        await channelSend(message.channel, embed("Voice stats", "Nobody is in a voice channel right now.").toLayout())
        return
      }
      let description = "**0** members in voice right now.\n\n" + lines.slice(0, 20).join("\n")
      if (lines.length > 20) description += "\n\u2026and " + (lines.length - 20) + " more channels."
      await channelSend(message.channel, embed("Voice stats", description).toLayout())
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Voice(bot)
  await cog.cogLoad()
  cog.setup()
}
