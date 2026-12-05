import { Events, Guild, User, TextChannel, CategoryChannel, Role, Message } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, V2Card, textLayout } from "../utils"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export const ALT_LINK_WINDOW = 3 * 86400
export const MAX_OPEN = 5
export const COOLDOWN_SECONDS = 600

function cleanPrefix(prefix: string): string {
  return prefix.trim().replace(/[^A-Za-z0-9_-]/g, "-").toLowerCase()
}

function cleanName(name: string): string {
  return name.trim().replace(/[^A-Za-z0-9_-]/g, "-")
}

function slug(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/-{2,}/g, "-").replace(/^-|-$/g, "").slice(0, 32) || "ticket"
}

function formatTs(ts: number | null): string {
  if (!ts) return "—"
  return `<t:${Math.floor(ts)}:F>`
}

function snapshot(user: any): [number | null, string | null, string | null] {
  if (!user) return [null, null, null]
  return [user.id, user.displayName ?? user.username, user.displayAvatarURL()]
}

export function staffMentions(staffRole: Role | null): any {
  if (!staffRole) return NO_MENTIONS
  return { everyone: false, roles: [staffRole.id], users: [], repliedUser: false }
}

export class TicketStore {
  guildId: number
  codePrefix: string
  nextNumber: number
  categories: Map<string, any> = new Map()
  settings: any = {}
  bot: SocializeBot

  constructor(guildId: number, settings: any, bot: SocializeBot) {
    this.guildId = guildId
    this.settings = settings
    this.codePrefix = cleanPrefix(settings.code_prefix || "MEOW")
    this.nextNumber = settings.next_ticket_number || 1
    this.bot = bot
  }

  async load(): Promise<void> {
    const cats = await this.bot.db.listTicketCategories(this.guildId)
    for (const c of cats ?? []) {
      this.categories.set(c.name.toLowerCase(), c)
    }
    const settings = await this.bot.db.getTicketSettings(this.guildId)
    if (settings) {
      this.settings = settings
      this.codePrefix = cleanPrefix(settings.code_prefix || "MEOW")
      this.nextNumber = Number(settings.next_ticket_number || 1)
    }
  }

  async listCategories(enabledOnly = false): Promise<any[]> {
    const rows = await this.bot.db.listTicketCategories(this.guildId, enabledOnly)
    this.categories.clear()
    for (const r of rows) this.categories.set(r.name.toLowerCase(), r)
    return rows
  }

  async getCategory(name: string): Promise<any | null> {
    const key = name.trim().toLowerCase()
    if (this.categories.has(key)) return this.categories.get(key) ?? null
    const row = await this.bot.db.findTicketCategory(this.guildId, key)
    if (row) this.categories.set(key, row)
    return row ?? null
  }

  async getCategoryById(id: number): Promise<any | null> {
    return this.bot.db.getTicketCategory(this.guildId, id)
  }

  async nextCode(): Promise<string> {
    const code = `${this.codePrefix}-${String(this.nextNumber).padStart(4, "0")}`
    this.nextNumber++
    await this.bot.db.setTicketSettings(this.guildId, { next_ticket_number: this.nextNumber })
    return code
  }
}

export async function makeTicketPanel(
  guild: Guild,
  settings: any,
  cats: any[],
): Promise<{ embed: V2Card; components: any[] }> {
  const card = embed("Support Tickets", "Pick a ticket type below to open a private support ticket.", { color: COLOR })
  const rows: any[] = []
  let row: any[] = []
  let count = 0
  for (const cat of cats) {
    row.push({
      type: 3,
      custom_id: `ticket:panel:${cat.id}`,
      placeholder: cat.name,
      min_values: 1,
      max_values: 1,
      options: [{ label: cat.name, value: String(cat.id) }],
    })
    count++
    if (count === 5 || count === cats.length) {
      rows.push({ type: 1, components: row })
      row = []
      count = 0
    }
  }
  return { embed: card, components: rows }
}

export class Tickets extends BaseCog {
  private stores: Map<number, TicketStore> = new Map()

  async getStore(guildId: number): Promise<TicketStore> {
    let store = this.stores.get(guildId)
    if (!store) {
      const settings = await this.bot.db.getTicketSettings(guildId)
      store = new TicketStore(guildId, settings, this.bot)
      await store.load()
      this.stores.set(guildId, store)
    }
    return store
  }

  async canOpen(guild: Guild, user: User, category: any): Promise<string | null> {
    const settings = await this.bot.db.getTicketSettings(Number(guild.id))
    if (Number(settings.enabled || 0) !== 1) return "Reports are disabled in this server."
    if (category.premium_only && !(await this.bot.db.guildHasPremium(Number(guild.id)))) {
      return "This ticket type needs Premium."
    }
    const openTickets = await this.bot.db.listTickets(Number(guild.id), "open", 1000)
    const userOpen = openTickets.filter((t: any) => Number(t.opener_id) === Number(user.id)).length
    if (userOpen >= MAX_OPEN) return `You already have ${MAX_OPEN} open tickets. Wait until staff finish one of them.`
    return null
  }

  async openTicket(guild: Guild, opener: User, category: any, subject: string | null): Promise<{ ticket: any; channel: TextChannel }> {
    const store = await this.getStore(Number(guild.id))
    const settings = await this.bot.db.getTicketSettings(Number(guild.id))
    const code = await store.nextCode()
    const everyoneId = guild.roles.everyone.id
    const me = guild.members.me
    const overwrites: any = {}
    overwrites[everyoneId] = { ViewChannel: false }
    if (me) {
      overwrites[me.id] = {
        ViewChannel: true, SendMessages: true, ManageChannels: true,
        ReadMessageHistory: true, AttachFiles: true, EmbedLinks: true, ManageMessages: true,
      }
    }
    overwrites[opener.id] = {
      ViewChannel: true, SendMessages: true, ReadMessageHistory: true,
      AttachFiles: true, EmbedLinks: true,
    }
    const staffRoleId = settings?.staff_role_id
    if (staffRoleId) {
      overwrites[staffRoleId] = {
        ViewChannel: true, SendMessages: true, ReadMessageHistory: true,
        AttachFiles: true, EmbedLinks: true, ManageMessages: true,
      }
    }
    const categoryId = settings?.category_id
    const categoryChannel = categoryId ? guild.channels.cache.get(categoryId) as CategoryChannel | undefined : undefined
    const channel = await guild.channels.create({
      name: `ticket-${code.toLowerCase()}`,
      type: 0,
      parent: categoryChannel?.id,
      permissionOverwrites: overwrites,
      reason: `Ticket #${code} opened by ${opener.id}`,
    }) as TextChannel
    const ticketId = await this.bot.db.createTicket({
      guildId: Number(guild.id),
      code,
      openerId: Number(opener.id),
      openerName: opener.displayName,
      openerAvatar: opener.displayAvatarURL(),
      categoryId: category.id,
      categoryName: category.name,
      subject,
      channelId: Number(channel.id),
    })
    const card = embed(`Ticket ${code}`, `**Category:** ${category.name}\n**Subject:** ${subject || "—"}\n**Opened by:** ${opener.toString()}`, { color: COLOR })
    card.setThumbnail(opener.displayAvatarURL())
    const msg = await channel.send({ embeds: [card.toLayout()], allowedMentions: NO_MENTIONS })
    await this.bot.db.setTicketPanel(ticketId, { channelId: Number(channel.id), messageChannelId: Number(channel.id), messageId: Number(msg.id) })
    return { ticket: { id: ticketId, code, ...category }, channel }
  }

  async claimTicket(guild: Guild, ticketId: number, user: User): Promise<string | null> {
    const ticket = await this.bot.db.getTicket(Number(guild.id), ticketId)
    if (!ticket) return "That ticket no longer exists."
    if (ticket.status !== "open") return "This ticket is no longer open."
    await this.bot.db.claimTicket(Number(guild.id), ticketId, Number(user.id), user.displayName, user.displayAvatarURL())
    await this.refreshPanel(guild, ticketId)
    return null
  }

  async closeTicket(guild: Guild, ticketId: number, actor: User, reason?: string | null): Promise<string | null> {
    const ticket = await this.bot.db.getTicket(Number(guild.id), ticketId)
    if (!ticket) return "That ticket no longer exists."
    await this.bot.db.closeTicket(Number(guild.id), ticketId, Number(actor.id), actor.displayName, actor.displayAvatarURL())
    const card = embed(`Ticket ${ticket.code} Closed`, `**Closed by:** ${actor.toString()}\n**Reason:** ${reason || "No reason provided."}`, { color: DANGER })
    const channel = guild.channels.cache.get(ticket.channel_id) as TextChannel | undefined
    if (channel) {
      try { await channel.send({ embeds: [card.toLayout()], allowedMentions: NO_MENTIONS }) } catch {}
      setTimeout(() => { try { channel.delete() } catch {} }, 5000)
    }
    await this.archiveReport(guild, ticketId, actor)
    return null
  }

  async archiveReport(guild: Guild, ticketId: number, actor: User, actorName?: string | null, actorAvatar?: string | null): Promise<void> {
    const ticket = await this.bot.db.getTicket(Number(guild.id), ticketId)
    if (!ticket) return
    const settings = await this.bot.db.getTicketSettings(Number(guild.id))
    const closedId = settings.closed_channel_id
    const closed = closedId ? guild.channels.cache.get(closedId) as TextChannel | undefined : undefined
    const ticketChannel = ticket.channel_id ? guild.channels.cache.get(ticket.channel_id) as TextChannel | undefined : undefined
    let transcript: string | null = null
    if (ticketChannel) {
      let lines = [`Ticket #${ticket.code} transcript`, `Status: ${ticket.status}`, `Opened by: ${ticket.opener_name || ticket.opener_id}`, `Category: ${ticket.category_name || "—"}`, `Subject: ${ticket.subject || "—"}`, "", ""]
      try {
        const messages = await ticketChannel.messages.fetch({ limit: 500 })
        for (const msg of [...messages.values()].reverse()) {
          const ts = msg.createdAt.toISOString().slice(0, 16).replace("T", " ")
          lines.push(`[${ts}] ${msg.author.username}: ${msg.cleanContent}`)
        }
      } catch {}
      transcript = lines.join("\n")
    }
    if (closed) {
      const card = embed(`Ticket ${ticket.code} Archived`, `**Status:** ${ticket.status}\n**Opened by:** ${ticket.opener_name || ticket.opener_id}\n**Category:** ${ticket.category_name || "—"}\n**Subject:** ${ticket.subject || "—"}`, { color: COLOR })
      if (transcript) {
        const { createWriteStream } = await import("fs")
        const { join } = await import("path")
        const { unlinkSync } = await import("fs")
        const os = await import("os")
        const tmpPath = join(os.tmpdir(), `ticket-${ticket.code}.txt`)
        const stream = createWriteStream(tmpPath)
        stream.write(transcript)
        stream.end()
        await new Promise<void>((resolve) => stream.on("finish", resolve))
        try {
          await closed.send({ files: [{ attachment: tmpPath, name: `ticket-${ticket.code}.txt` }], embeds: [card.toEmbed()], allowedMentions: NO_MENTIONS })
        } catch {}
        try { unlinkSync(tmpPath) } catch {}
      } else {
        try { await closed.send({ embeds: [card.toEmbed()], allowedMentions: NO_MENTIONS }) } catch {}
      }
    }
    if (ticketChannel) {
      await this.bot.db.setTicketChannel(ticketId, null)
    }
    const ticketCh = ticket.channel_id ? guild.channels.cache.get(ticket.channel_id) as TextChannel | undefined : undefined
    if (ticketCh) {
      setTimeout(() => { try { ticketCh.delete() } catch {} }, 5000)
    }
  }

  async refreshPanel(guild: Guild, ticketId: number): Promise<void> {
    const ticket = await this.bot.db.getTicket(Number(guild.id), ticketId)
    if (!ticket || !ticket.message_id || !ticket.message_channel_id) return
    const channel = guild.channels.cache.get(ticket.message_channel_id) as TextChannel | undefined
    if (!channel) return
    try {
      const msg = await channel.messages.fetch(ticket.message_id)
      const card = embed(`Ticket ${ticket.code}`, `**Status:** ${ticket.status}\n**Category:** ${ticket.category_name || "—"}\n**Subject:** ${ticket.subject || "—"}\n**Opened by:** ${ticket.opener_name || ticket.opener_id}`, { color: COLOR })
      await msg.edit({ embeds: [card.toEmbed()], allowedMentions: NO_MENTIONS })
    } catch {}
  }

  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.guild || !message.member || !message.content.startsWith(".ticket")) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]
      if (cmd === "open") {
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        if (!settings || Number(settings.enabled || 0) !== 1) {
          await channelSend(message.channel,{ embeds: [embed("Tickets Disabled", "Reports are disabled in this server.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const categoryName = args[1]
        const subject = args.slice(2).join(" ") || null
        const store = await this.getStore(Number(message.guild.id))
        const category = categoryName ? await store.getCategory(categoryName) : null
        const cats = await store.listCategories(true)
        const targetCat = category || cats.find((c: any) => c.name.toLowerCase() === "general help") || cats[0]
        if (!targetCat) {
          await channelSend(message.channel,{ embeds: [embed("No Ticket Types", "This server has no ticket categories yet. An admin can add them on the website.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const blocked = await this.canOpen(message.guild, message.author, targetCat)
        if (blocked) {
          await channelSend(message.channel,{ embeds: [embed("Can't Open Ticket", blocked, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          const { ticket, channel } = await this.openTicket(message.guild, message.author, targetCat, subject)
          await channelSend(message.channel,{ embeds: [embed("Ticket Opened", `Your ticket **${ticket.code}** (${targetCat.name}) is ready: ${channel.toString()}`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await channelSend(message.channel,{ embeds: [embed("Can't Open Ticket", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "claim") {
        const ticket = await this.bot.db.ticketForChannel(Number(message.guild.id), Number(message.channel.id))
        if (!ticket) {
          await channelSend(message.channel,{ embeds: [embed("Not a Ticket", "Use this inside a ticket channel.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        const staffRoleId = settings.staff_role_id
        const isStaff = message.member.permissions.has("ManageRoles") || (staffRoleId ? message.member.roles.cache.has(staffRoleId) : false)
        if (!isStaff) {
          await channelSend(message.channel,{ embeds: [embed("Staff Only", "Only staff can claim tickets.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const err = await this.claimTicket(message.guild, ticket.id, message.author)
        if (err) {
          await channelSend(message.channel,{ embeds: [embed("Can't Claim", err, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        } else {
          await channelSend(message.channel,{ embeds: [embed("Claimed", `You claimed ${ticket.code}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "close") {
        const ticket = await this.bot.db.ticketForChannel(Number(message.guild.id), Number(message.channel.id))
        if (!ticket) {
          await channelSend(message.channel,{ embeds: [embed("Not a Ticket", "Use this inside a ticket channel.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        const staffRoleId = settings.staff_role_id
        const isStaff = message.member.permissions.has("ManageRoles") || (staffRoleId ? message.member.roles.cache.has(staffRoleId) : false)
        if (!isStaff && message.author.id !== Number(ticket.opener_id)) {
          await channelSend(message.channel,{ embeds: [embed("Not Allowed", "Only staff or the person who opened it can close this ticket.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const reason = args.slice(1).join(" ") || null
        await this.closeTicket(message.guild, ticket.id, message.author, reason)
      } else if (cmd === "panel") {
        if (!message.member.permissions.has("ManageGuild")) return
        const channelMatch = args[1]?.match(/<#(\d+)>/)
        const dest = channelMatch ? message.guild.channels.cache.get(channelMatch[1]) as TextChannel | undefined : message.channel
        if (!dest || !dest.isTextBased()) return
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        const store = await this.getStore(Number(message.guild.id))
        const cats = await store.listCategories(true)
        const { embed: panelEmbed, components } = await makeTicketPanel(message.guild, settings, cats)
        await dest.send({ embeds: [panelEmbed.toEmbed()], components, allowedMentions: NO_MENTIONS })
        await channelSend(message.channel,{ embeds: [embed("Panel Posted", `The ticket panel is live in ${dest.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
      } else if (cmd === "list") {
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        const staffRoleId = settings.staff_role_id
        const isStaff = message.member.permissions.has("ManageRoles") || (staffRoleId ? message.member.roles.cache.has(staffRoleId) : false)
        if (!isStaff) {
          await channelSend(message.channel,{ embeds: [embed("Staff Only", "Only staff can list tickets.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const rows = await this.bot.db.listTickets(Number(message.guild.id), "open", 20)
        if (!rows.length) {
          await channelSend(message.channel,{ embeds: [embed("Open Tickets", "No open tickets. 🎉", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const lines = rows.map((r: any) => `**${r.code}** · ${r.category_name || "—"} · <@${r.opener_id}>` + (r.claimed_by ? " · claimed" : ""))
        await channelSend(message.channel,{ embeds: [embed(`Open Tickets (${rows.length})`, lines.join("\n"), { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
      }
    })

    this.bot.on(Events.InteractionCreate, async (interaction: any) => {
      if (!interaction.isButton() && !interaction.isStringSelectMenu()) return
      const customId = interaction.customId || ""
      if (!customId.startsWith("ticket:")) return
      const parts = customId.split(":")
      if (parts[0] !== "ticket") return
      if (parts[1] === "panel" && parts[2]) {
        await interaction.deferReply({ ephemeral: true })
        const store = await this.getStore(interaction.guildId)
        const category = await store.getCategoryById(Number(parts[2]))
        if (!category) {
          await interaction.followUp({ embeds: [embed("Not Found", "That ticket type no longer exists.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const blocked = await this.canOpen(interaction.guild, interaction.user, category)
        if (blocked) {
          await interaction.followUp({ embeds: [embed("Can't Open Ticket", blocked, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          const { ticket, channel } = await this.openTicket(interaction.guild, interaction.user, category, null)
          await interaction.followUp({ embeds: [embed("Ticket Opened", `Your ticket **${ticket.code}** (${category.name}) is ready: ${channel.toString()}`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await interaction.followUp({ embeds: [embed("Can't Open Ticket", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
        return
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Tickets(bot)
  await cog.setup()
}
