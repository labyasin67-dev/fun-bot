import { Events, Guild, User, TextChannel, CategoryChannel, PermissionOverwrites, Message, Interaction, ButtonInteraction, ModalSubmitInteraction, Attachment, Role, ButtonStyle, ComponentType, ActionRowBuilder, ButtonBuilder } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, V2Card, textLayout } from "../utils"
import { staffMentions } from "./tickets"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export const MAX_OPEN = 5
export const COOLDOWN_SECONDS = 600

function snapshot(user: any): [number | null, string | null, string | null] {
  if (!user) return [null, null, null]
  return [user.id, user.displayName ?? user.username, user.displayAvatarURL()]
}

function previewMessage(message: any): string | null {
  if (!message) return null
  const content = (message.content || "").trim()
  if (content) return content.slice(0, 200)
  const embeds = message.embeds?.values ? [...message.embeds.values()] : []
  if (embeds.length) {
    const emb = embeds[0]
    return (emb.description ?? emb.title ?? "").slice(0, 200)
  }
  const attachments = message.attachments?.values ? [...message.attachments.values()] : []
  if (attachments.length) return `(attachment: ${attachments[0].name})`
  return null
}

function isGuildAdminOrOwner(member: any, guild: Guild): boolean {
  try {
    if (Number(guild.ownerId || 0) === Number(member.id)) return true
  } catch {}
  return Boolean(member.permissions?.has("Administrator"))
}

function isReportStaff(member: any, settings: any): boolean {
  if (!settings) return false
  if (member.permissions?.has("ManageGuild")) return true
  const staffRoleId = settings.staff_role_id
  if (staffRoleId && member.roles?.cache?.has(staffRoleId)) return true
  return false
}

export class ReportButton {
  constructor(public action: string, public ticketId: number) {}

  toComponent(): any {
    const labels: Record<string, string> = { claim: "Claim", approve: "Approve", deny: "Deny", close: "Close", cancel: "Cancel" }
    const styles: Record<string, string> = { claim: "Secondary", approve: "Success", deny: "Danger", close: "Secondary", cancel: "Secondary" }
    return {
      type: 2,
      custom_id: `report:${this.action}:${this.ticketId}`,
      label: labels[this.action] ?? this.action,
      style: styles[this.action] ?? "Secondary",
    }
  }
}

export class WithdrawButton {
  constructor(public action: string, public ticketId: number) {}

  toComponent(): any {
    const labels: Record<string, string> = { withdraw: "Withdraw report", confirm: "Yes, withdraw", back: "Go back" }
    const styles: Record<string, string> = { withdraw: "Danger", confirm: "Danger", back: "Secondary" }
    return {
      type: 2,
      custom_id: `report:dm:${this.action}:${this.ticketId}`,
      label: labels[this.action] ?? this.action,
      style: styles[this.action] ?? "Secondary",
    }
  }
}

function buildReportEmbed(guild: Guild, row: any): V2Card {
  const reported = row.reported_name || row.reported_user_id || "—"
  const reporter = row.reporter_name || row.reporter_id || "—"
  const card = embed(`Report #${row.id}`, `**Reporter:** ${reporter}\n**Reported:** ${reported}\n**Reason:** ${row.reason || "No reason provided."}\n**Status:** ${row.status}`, { color: COLOR })
  if (row.message_link) card.addField("Jump to message", row.message_link, false)
  card.setFooter(`Created <t:${Math.floor(row.created_at || 0)}:F>`)
  return card
}

function buildReportView(ticketId: number, opts: { status?: string; hasTicket?: boolean }): any[] {
  const status = opts.status ?? "open"
  const hasTicket = opts.hasTicket ?? false
  const rows: any[] = []
  let row: any[] = []
  if (status === "open") {
    row.push({ type: 2, custom_id: `report:claim:${ticketId}`, label: "Claim", style: "Secondary" })
    row.push({ type: 2, custom_id: `report:approve:${ticketId}`, label: "Approve", style: "Success" })
    row.push({ type: 2, custom_id: `report:deny:${ticketId}`, label: "Deny", style: "Danger" })
    row.push({ type: 2, custom_id: `report:close:${ticketId}`, label: "Close", style: "Secondary" })
    row.push({ type: 2, custom_id: `report:cancel:${ticketId}`, label: "Cancel", style: "Secondary" })
  }
  rows.push({ type: 1, components: row })
  return rows
}

function mergeCardAndView(card: V2Card, view: any | null): any {
  const layout = card.toLayout()
  if (view) {
    layout.components = view
  }
  return layout
}

export class Reports extends BaseCog {
  setup(): void {
    this.bot.on(Events.InteractionCreate, async (interaction: any) => {
      if (interaction.isButton() && interaction.customId?.startsWith("report:")) {
        const parts = interaction.customId.split(":")
        const action = parts[1]
        const ticketId = Number(parts[2])
        await interaction.deferReply({ ephemeral: true })
        const settings = await this.bot.db.getTicketSettings(interaction.guildId)
        if (!isReportStaff(interaction.member, settings)) {
          await interaction.editReply({ embeds: [embed("Only staff can use these buttons.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const row = await this.bot.db.getTicket(ticketId, interaction.guildId)
        if (!row) {
          await interaction.editReply({ embeds: [embed("That report no longer exists.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        if (action === "cancel") {
          if (!isGuildAdminOrOwner(interaction.member, interaction.guild)) {
            await interaction.editReply({ embeds: [embed("Only the server owner or an administrator can cancel a report.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          if (row.status !== "open") {
            await interaction.editReply({ embeds: [embed("This report is no longer open.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          await interaction.editReply({ embeds: [embed("Cancel report (reason optional)", null, { color: COLOR }).toLayout()], components: [], allowedMentions: NO_MENTIONS })
          return
        }
        if (action === "approve" || action === "deny") {
          if (row.status !== "open") {
            await interaction.editReply({ embeds: [embed("This report has already been decided.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          await interaction.editReply({ embeds: [embed(`${action.charAt(0).toUpperCase() + action.slice(1)} report (reason optional)`, null, { color: COLOR }).toLayout()], components: [], allowedMentions: NO_MENTIONS })
          return
        }
        if (action === "claim") {
          if (row.status !== "open") {
            await interaction.editReply({ embeds: [embed("This report has already been decided.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          const [userName, userAvatar] = [interaction.user.displayName, interaction.user.displayAvatarURL()]
          await this.bot.db.claimTicket(interaction.guildId, ticketId, interaction.user.id, userName, userAvatar)
          await this.refreshPanel(interaction.guild, ticketId)
          await interaction.editReply({ embeds: [embed(`You claimed report #${ticketId}.`, null, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        if (action === "close") {
          await interaction.deferReply({ ephemeral: true })
          await this.closeTicket(interaction.guild, ticketId, interaction.user)
          await interaction.editReply({ embeds: [embed("Ticket closed. A summary was sent to the closed-tickets channel, if one is set.", null, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
      }

      if (interaction.isStringSelectMenu() && interaction.customId?.startsWith("report:")) {
        // handle dropdowns if needed
      }
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.guild || !message.member) return
      if (message.content.startsWith(".report")) {
        const args = message.content.slice(1).split(/\s+/)
        const sub = args[1]
        if (sub === "toggle") {
          const state = args[2]?.trim().toLowerCase() || ""
          if (!["on", "off", "enable", "disable", "true", "false", "1", "0"].includes(state)) {
            await channelSend(message.channel,{ embeds: [embed("Use on or off", "Try .report toggle on or .report toggle off.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
            return
          }
          const enabled = ["on", "enable", "true", "1"].includes(state) ? 1 : 0
          await this.bot.db.setReportSettings(Number(message.guild.id), { enabled })
          if (enabled) {
            await channelSend(message.channel,{ embeds: [embed("Reports enabled", "Members can use .report and the **Report Message** menu. Set the report channel with .reportsetup alerts #channel if you haven't already.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          } else {
            await channelSend(message.channel,{ embeds: [embed("Reports disabled", ".report will tell members that reports are turned off.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          }
          return
        }
        if (sub === "block") {
          if (!message.member.permissions?.has("ManageGuild")) return
          const target = message.mentions.members?.first()
          const reason = message.content.slice(".report block".length).trim().split(/\s+/).slice(1).join(" ")
          if (!target) return
          await this.bot.db.blockReporter(Number(message.guild.id), target.id, reason || null, message.author.id)
          const detail = reason ? ` Reason: ${reason}` : ""
          await channelSend(message.channel,{ embeds: [embed("Reporter blocked", `${target.toString()} can no longer send reports.${detail}`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        if (sub === "unblock") {
          if (!message.member.permissions?.has("ManageGuild")) return
          const target = message.mentions.members?.first()
          if (!target) return
          const ok = await this.bot.db.unblockReporter(Number(message.guild.id), target.id)
          if (!ok) {
            await channelSend(message.channel,{ embeds: [embed("Not blocked", `${target.toString()} isn't blocked from reporting.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
            return
          }
          await channelSend(message.channel,{ embeds: [embed("Reporter unblocked", `${target.toString()} can send reports again.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        if (sub === "setup") {
          if (!message.member.permissions?.has("ManageGuild")) return
          const setupSub = args[2]
          if (setupSub === "tickets" || setupSub === "alerts") {
            const channel = message.mentions.channels.first()
            if (!channel) return
            await this.bot.db.setReportSettings(Number(message.guild.id), { alert_channel_id: channel.id })
            await channelSend(message.channel,{ embeds: [embed("Tickets channel set", `New reports will be posted or announced in ${channel.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          if (setupSub === "closed") {
            const channel = message.mentions.channels.first()
            await this.bot.db.setReportSettings(Number(message.guild.id), { closed_channel_id: channel?.id ?? null })
            if (channel) {
              await channelSend(message.channel,{ embeds: [embed("Closed tickets channel set", `When a report is approved, denied or closed, I'll post a summary in ${channel.toString()} and remove it from the tickets channel.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            } else {
              await channelSend(message.channel,{ embeds: [embed("Closed tickets channel cleared", "Decided reports will stay in the tickets channel unless you set a closed-tickets channel.", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
            }
            return
          }
          if (setupSub === "category") {
            const category = message.mentions.channels?.find((c: any) => c.type === 4)
            await this.bot.db.setReportSettings(Number(message.guild.id), { category_id: category?.id ?? null })
            if (category) {
              await channelSend(message.channel,{ embeds: [embed("Ticket category set", `Private report tickets will be created under ${category.toString()} when delivery mode is ticket.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            } else {
              await channelSend(message.channel,{ embeds: [embed("Ticket category cleared", "Tickets will be created without a category until you set one.", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
            }
            return
          }
          if (setupSub === "staffrole") {
            const role = message.mentions.roles.first()
            await this.bot.db.setReportSettings(Number(message.guild.id), { staff_role_id: role?.id ?? null })
            if (role) {
              await channelSend(message.channel,{ embeds: [embed("Staff role set", `I'll ping ${role.toString()} when a new report arrives.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            } else {
              await channelSend(message.channel,{ embeds: [embed("Staff role cleared", "New reports won't ping a role.", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
            }
            return
          }
          if (setupSub === "mode") {
            const mode = args[3]?.trim().toLowerCase() || ""
            let value = "channel"
            if (mode === "ticket" || mode === "tickets") value = "ticket"
            else if (!["channel", "staff", "report", "alert"].includes(mode)) {
              await channelSend(message.channel,{ embeds: [embed("Choose a mode", "Use `.reportsetup mode channel` (default) or `.reportsetup mode ticket`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
              return
            }
            await this.bot.db.setReportSettings(Number(message.guild.id), { mode: value })
            if (value === "channel") {
              await channelSend(message.channel,{ embeds: [embed("Delivery set", "New reports will be posted as an embed in the tickets channel. No private ticket channel is created.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            } else {
              await channelSend(message.channel,{ embeds: [embed("Delivery set", "New reports will open a private ticket channel under the ticket category, and staff will be pinged in the tickets channel.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
            }
            return
          }
          const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
          const alert = message.guild.channels.cache.get(settings.alert_channel_id) as TextChannel | undefined
          const closed = message.guild.channels.cache.get(settings.closed_channel_id) as TextChannel | undefined
          const category = message.guild.channels.cache.get(settings.category_id) as CategoryChannel | undefined
          const role = message.guild.roles.cache.get(settings.staff_role_id) as Role | undefined
          const mode = (settings.mode || "channel") === "channel" ? "tickets channel" : "private ticket channel"
          const state = Number(settings.enabled || 0) ? "on" : "off"
          await channelSend(message.channel,{ embeds: [embed("Report settings", `**Feature:** ${state}\n**Delivery:** ${mode}\n**Tickets channel:** ${alert?.toString() || "not set"}\n**Closed tickets channel:** ${closed?.toString() || "not set"}\n**Ticket category:** ${category?.toString() || "not set"}\n**Staff role:** ${role?.toString() || "not set"}\n\n• .reportsetup tickets #channel — where new reports are posted\n• .reportsetup closed #channel — where decided or closed reports go\n• .reportsetup category #category — where ticket channels are created (ticket mode)\n• .reportsetup staffrole @role\n• .reportsetup mode channel|ticket\n• .report toggle on|off`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        // Main .report command
        const target = message.mentions.members?.first()
        const reason = message.content.slice(".report".length).trim().split(/\s+/).slice(1).join(" ") || null
        const settings = await this.bot.db.getTicketSettings(Number(message.guild.id))
        if (!settings || !Number(settings.enabled || 0)) {
          await channelSend(message.channel,{ embeds: [embed("Reports are disabled in this server.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        if (await this.bot.db.isReportBlocked(Number(message.guild.id), message.author.id)) {
          await channelSend(message.channel,{ embeds: [embed("You aren't allowed to send reports in this server.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        const last = await this.bot.db.lastReportAt(Number(message.guild.id), message.author.id)
        const now = Date.now() / 1000
        if (last && now - Number(last) < COOLDOWN_SECONDS) {
          const wait = Math.floor(COOLDOWN_SECONDS - (now - Number(last))) + 1
          await channelSend(message.channel,{ embeds: [embed(`Please wait **${wait}s** before sending another report.`, null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        const openCount = await this.bot.db.countOpenReports(Number(message.guild.id), message.author.id)
        if (openCount >= MAX_OPEN) {
          await channelSend(message.channel,{ embeds: [embed(`You already have **${openCount}** open reports. Wait until staff finish one of them.`, null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        if (!settings.alert_channel_id) {
          await channelSend(message.channel,{ embeds: [embed("Reports aren't set up yet. Staff need to set a report channel with `.reportsetup alerts #channel`.", null, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        const [reporterId, reporterName, reporterAvatar] = snapshot(message.author)
        const reportedId = target?.user.id
        const reportedName = target?.user.username
        const reportedAvatar = target?.user.displayAvatarURL()
        const ticketId = await this.bot.db.createReportTicket({
          guildId: Number(message.guild.id),
          reporterId: reporterId ?? message.author.id,
          reporterName,
          reporterAvatar,
          reportedUserId: reportedId,
          reportedName,
          reportedAvatar,
          messageLink: null,
          messagePreview: null,
          reason,
        })
        try {
          await this.deliverReport(message.guild, settings, ticketId)
        } catch {
          await channelSend(message.channel,{ embeds: [embed("Couldn't send that report", "I saved the report but couldn't post it for staff. Check my permissions and the report channel.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
          return
        }
        await channelSend(message.channel,{ embeds: [embed("Report sent", "Staff have received your report. Thanks, we'll take a look.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        await this.dmReportCopy(message.author, message.guild, ticketId, reportedId, reportedName, reason)
      }
    })
  }

  async submitBlockReason(guild: Guild, user: User): Promise<string | null> {
    const settings = await this.bot.db.getTicketSettings(Number(guild.id))
    if (!settings || !Number(settings.enabled || 0)) return "Reports are disabled in this server."
    if (await this.bot.db.isReportBlocked(Number(guild.id), Number(user.id))) return "You aren't allowed to send reports in this server."
    const last = await this.bot.db.lastReportAt(Number(guild.id), Number(user.id))
    if (last && Date.now() / 1000 - Number(last) < COOLDOWN_SECONDS) {
      const wait = Math.floor(COOLDOWN_SECONDS - (Date.now() / 1000 - Number(last))) + 1
      return `Please wait **${wait}s** before sending another report.`
    }
    const openCount = await this.bot.db.countOpenReports(Number(guild.id), Number(user.id))
    if (openCount >= MAX_OPEN) return `You already have **${openCount}** open reports. Wait until staff finish one of them.`
    if (!settings.alert_channel_id) return "Reports aren't set up yet. Staff need to set a report channel with `.reportsetup alerts #channel`."
    return null
  }

  async deliverReport(guild: Guild, settings: any, ticketId: number): Promise<void> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return
    const alertId = settings.alert_channel_id
    const alert = guild.channels.cache.get(alertId) as TextChannel | undefined
    if (!alert) throw new Error("alert channel missing")
    const staffRole = guild.roles.cache.get(settings.staff_role_id) as Role | undefined
    const mode = settings.mode || "channel"
    if (mode === "ticket") {
      const card = buildReportEmbed(guild, row)
      const view = buildReportView(ticketId, { status: "open", hasTicket: true })
      const panel = await alert.send({ embeds: [mergeCardAndView(card, view).embeds?.[0] ?? card.toEmbed()], allowedMentions: staffMentions(staffRole ?? null) })
      const jump = panel.url
      const ping = staffRole ? staffRole.toString() : null
      const notice = embed(`New report #${ticketId}`, `A new report was opened. Staff can review it in ${alert.toString()}.\n[Open ticket](${jump})`)
      await alert.send({ content: ping ?? undefined, embeds: [notice.toEmbed()], allowedMentions: staffRole ? { roles: [staffRole.id], users: [], repliedUser: false } : NO_MENTIONS })
      await this.bot.db.setTicketPanel(ticketId, { channelId: Number(alert.id), messageChannelId: Number(alert.id), messageId: Number(panel.id), announceChannelId: Number(alert.id), announceMessageId: Number(panel.id) })
    } else {
      const card = buildReportEmbed(guild, row)
      const view = buildReportView(ticketId, { status: "open", hasTicket: false })
      const ping = staffRole ? staffRole.toString() : null
      const content = ping ?? undefined
      const panel = await alert.send({ content, embeds: [mergeCardAndView(card, view).embeds?.[0] ?? card.toEmbed()], allowedMentions: staffRole ? { roles: [staffRole.id], users: [], repliedUser: false } : NO_MENTIONS })
      await this.bot.db.setTicketPanel(ticketId, { channelId: null, messageChannelId: Number(alert.id), messageId: Number(panel.id), announceChannelId: Number(alert.id), announceMessageId: Number(panel.id) })
    }
  }

  async dmReportCopy(user: User, guild: Guild, ticketId: number, reportedId: number | null, reportedName: string | null, reason: string | null): Promise<void> {
    const reported = reportedId || reportedName ? (guild.members.cache.get(String(reportedId!))?.toString() ?? reportedName ?? "—") : "—"
    const why = (reason || "").trim() || "No reason provided."
    const card = embed("Your report", `**Server:** ${guild.name}\n**Reported:** ${reported}\n**Reason:** ${why}\n**Report ID:** #${ticketId}`)
    try {
      const msg = await user.send({ embeds: [card.toLayout()], components: [new ActionRowBuilder().addComponents(new ButtonBuilder({ customId: `report:dm:withdraw:${ticketId}`, label: "Withdraw report", style: ButtonStyle.Danger })).toJSON()], allowedMentions: NO_MENTIONS })
      await this.bot.db.setTicketReporterDM(ticketId, Number(msg.channel.id), Number(msg.id))
    } catch {}
  }

  async refreshPanel(guild: Guild, ticketId: number): Promise<void> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row || !row.message_id || !row.message_channel_id) return
    const channel = guild.channels.cache.get(row.message_channel_id) as TextChannel | undefined
    if (!channel) return
    try {
      const msg = await channel.messages.fetch(row.message_id)
      const card = buildReportEmbed(guild, row)
      const hasTicket = Boolean(row.channel_id) && row.status !== "closed"
      const view = buildReportView(ticketId, { status: row.status, hasTicket })
      await msg.edit({ embeds: [mergeCardAndView(card, view).embeds?.[0] ?? card.toEmbed()], allowedMentions: NO_MENTIONS })
    } catch {}
  }

  async closeTicket(guild: Guild, ticketId: number, actor: User, actorName?: string | null, actorAvatar?: string | null): Promise<void> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return
    if (!actorName) actorName = actor.username
    if (!actorAvatar) actorAvatar = actor.displayAvatarURL()
    await this.bot.db.closeTicket(Number(guild.id), ticketId, Number(actor.id), actorName, actorAvatar)
    await this.archiveReport(guild, ticketId, actor, actorName, actorAvatar)
  }

  async archiveReport(guild: Guild, ticketId: number, actor: User, actorName?: string | null, actorAvatar?: string | null): Promise<void> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return
    const settings = await this.bot.db.getTicketSettings(Number(guild.id))
    const closedId = settings.closed_channel_id
    const closed = closedId ? guild.channels.cache.get(closedId) as TextChannel | undefined : undefined
    const ticketChannel = row.channel_id ? guild.channels.cache.get(row.channel_id) as TextChannel | undefined : undefined
    let transcript: string | null = null
    if (ticketChannel) {
      let lines = [`Ticket #${row.code} transcript`, `Status: ${row.status}`, `Reporter: ${row.reporter_name || row.reporter_id}`, `Reported: ${row.reported_name || row.reported_user_id}`, `Reason: ${row.reason || ""}`, "", ""]
      try {
        const messages = await ticketChannel.messages.fetch({ limit: 500 })
        for (const msg of [...messages.values()].reverse()) {
          const ts = msg.createdAt.toISOString().slice(0, 16).replace("T", " ")
          lines.push(`[${ts}] ${msg.author.username}: ${msg.cleanContent}`)
        }
      } catch {}
      transcript = lines.join("\n")
    }
    const dest = closed as TextChannel | undefined
    if (dest) {
      const card = embed(`Ticket ${row.code} Archived`, `**Status:** ${row.status}\n**Reporter:** ${row.reporter_name || row.reporter_id}\n**Category:** ${row.category_name || "—"}\n**Subject:** ${row.subject || "—"}`, { color: COLOR })
      if (transcript) {
        const { createWriteStream } = await import("fs")
        const { join } = await import("path")
        const { unlinkSync } = await import("fs")
        const os = await import("os")
        const tmpPath = join(os.tmpdir(), `ticket-${row.code}.txt`)
        const stream = createWriteStream(tmpPath)
        stream.write(transcript)
        stream.end()
        await new Promise<void>((resolve) => stream.on("finish", resolve))
        try {
          await dest.send({ files: [{ attachment: tmpPath, name: `ticket-${row.code}.txt` }], embeds: [card.toEmbed()], allowedMentions: NO_MENTIONS })
        } catch {}
        try { unlinkSync(tmpPath) } catch {}
      } else {
        try { await dest.send({ embeds: [card.toEmbed()], allowedMentions: NO_MENTIONS }) } catch {}
      }
    }
    if (row.channel_id) {
      await this.bot.db.setTicketChannel(ticketId, null)
    }
    const ticketCh = row.channel_id ? guild.channels.cache.get(row.channel_id) as TextChannel | undefined : undefined
    if (ticketCh) {
      setTimeout(() => { try { ticketCh.delete() } catch {} }, 5000)
    }
  }

  async notifyReporter(guild: Guild, ticketId: number, approved: boolean, reason?: string | null): Promise<void> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return
    const verb = approved ? "approved" : "denied"
    const text = `Your report in ${guild.name} was ${verb}.` + (reason ? `\nReason: ${reason}` : "")
    const card = embed(`Report ${verb}`, text, { color: approved ? SUCCESS : DANGER })
    const user = guild.members.cache.get(String(row.reporter_id))
    if (user) {
      try { await user.send({ embeds: [card.toLayout()], allowedMentions: NO_MENTIONS }) } catch {}
    }
  }

  async addPrivateNote(guild: Guild, ticketId: number, authorId: number, authorName: string | null, authorAvatar: string | null, body: string): Promise<string | null> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return "That report was not found."
    const text = body.trim()
    if (!text) return "Write a comment first."
    await this.bot.db.addReportNote(ticketId, Number(guild.id), authorId, authorName, authorAvatar, text.slice(0, 2000))
    return null
  }

  async deleteReport(guild: Guild, ticketId: number): Promise<string | null> {
    const row = await this.bot.db.getTicket(ticketId, Number(guild.id))
    if (!row) return "That report was not found."
    await this.deleteMessage(guild, row.message_channel_id, row.message_id)
    await this.deleteMessage(guild, row.announce_channel_id, row.announce_message_id)
    const ticketCh = row.channel_id ? guild.channels.cache.get(row.channel_id) as TextChannel | undefined : undefined
    if (ticketCh) { try { await ticketCh.delete() } catch {} }
    await this.bot.db.deleteTicket(Number(guild.id), ticketId)
    return null
  }

  async deleteMessage(guild: Guild, channelId: number | null, messageId: number | null): Promise<void> {
    if (!channelId || !messageId) return
    const channel = guild.channels.cache.get(String(channelId)) as TextChannel | undefined
    if (!channel) return
    try {
      const msg = await channel.messages.fetch(String(messageId))
      await msg.delete()
    } catch {}
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Reports(bot)
  await cog.setup()
}
