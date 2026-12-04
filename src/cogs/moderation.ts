import { Events, Guild, User, TextChannel, Message } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, V2Card, textLayout } from "../utils"

export const DURATION_RE = /^(\d+)\s*([smhd])$/i
export const UNITS: Record<string, number> = { s: 1, m: 60, h: 3600, d: 86400 }
export const MAX_TIMEOUT = 28 * 24 * 3600

export const DEFAULT_BAN_DM = "You were banned from {server}.\nReason: {reason}"
export const DEFAULT_BAN_ANNOUNCE = "{user} was banned from {server}.\nReason: {reason}"
export const BAN_PLACEHOLDERS = "{user} {username} {server} {reason} {moderator}"

export class ModerationActionError extends Error {
  constructor(message: string) {
    super(message)
    this.name = "ModerationActionError"
  }
}

export function parseDuration(text: string): number | null {
  const match = DURATION_RE.exec(text.trim())
  if (!match) return null
  const amount = Number(match[1])
  const unit = match[2].toLowerCase()
  const seconds = amount * (UNITS[unit] ?? 0)
  if (seconds < 1 || seconds > MAX_TIMEOUT) return null
  return seconds
}

export function formatDelta(seconds: number): string {
  const secs = Math.floor(seconds)
  if (secs % 86400 === 0) {
    const d = secs / 86400
    return `${d} day${d !== 1 ? "s" : ""}`
  }
  if (secs % 3600 === 0) {
    const h = secs / 3600
    return `${h} hour${h !== 1 ? "s" : ""}`
  }
  if (secs % 60 === 0) {
    const m = secs / 60
    return `${m} minute${m !== 1 ? "s" : ""}`
  }
  return `${secs} second${secs !== 1 ? "s" : ""}`
}

export function hierarchyError(actor: any, target: any, botMember: any): string | null {
  if (target.id === actor.id) return "You can't use that on yourself."
  if (target.id === actor.guild.ownerId) return "You can't use that on the server owner."
  if (actor.id !== actor.guild.ownerId && target.roles.highest.position >= actor.roles.highest.position) {
    return "That member is above or equal to you in the role list."
  }
  if (target.roles.highest.position >= botMember.roles.highest.position) {
    return "That member is above or equal to me in the role list."
  }
  return null
}

export async function tryDm(user: any, card: V2Card): Promise<boolean> {
  try {
    await user.send(card.toLayout())
    return true
  } catch {
    return false
  }
}

export function renderBanMessage(
  template: string | null,
  opts: { user: any; guild: Guild; reason: string; moderator: any | null; defaultMessage: string }
): string {
  const username = opts.user.username ?? String(opts.user)
  const mention = `<@${opts.user.id}>`
  const modName = opts.moderator ? (opts.moderator.username ?? String(opts.moderator)) : "Unknown"
  return (
    (template ?? opts.defaultMessage)
      .replace("{user}", mention)
      .replace("{username}", username)
      .replace("{server}", opts.guild.name)
      .replace("{reason}", opts.reason || "No reason provided.")
      .replace("{moderator}", modName)
  )
}

export async function sendBanDm(member: any, guild: Guild, reason: string, moderator: any | null, settings: any): Promise<boolean> {
  const why = reason || "No reason provided."
  const enabled = settings && Number(settings.ban_dm_enabled || 0) === 1
  if (enabled) {
    const text = renderBanMessage(
      settings.ban_dm_message ?? null,
      { user: member, guild, reason: why, moderator, defaultMessage: DEFAULT_BAN_DM },
    )
    return await tryDm(member, embed("You were banned", text, { color: DANGER }))
  }
  return await tryDm(member, embed("You were banned", `You were banned from **${guild.name}**.\nReason: ${why}`, { color: DANGER }))
}

function requireBotMember(guild: Guild): any {
  if (!guild.members.me) throw new ModerationActionError("I'm still starting up in this server. Try again in a moment.")
  return guild.members.me
}

function requireHierarchy(actor: any, target: any, guild: Guild): void {
  const err = hierarchyError(actor, target, requireBotMember(guild))
  if (err) throw new ModerationActionError(err)
}

export async function performBan(bot: any, guild: Guild, actor: any, member: any, reason: string | null): Promise<[boolean, string]> {
  requireHierarchy(actor, member, guild)
  if (!guild.members.me?.permissions.has("BanMembers")) throw new ModerationActionError("I need the Ban Members permission.")
  const why = reason || "No reason provided."
  const settings = await bot.db.getSettings(guild.id)
  const dmOk = await sendBanDm(member, guild, why, actor, settings)
  try {
    await member.ban({ reason: `${actor} : ${why}`, deleteMessageSeconds: 0 })
  } catch {
    throw new ModerationActionError("I don't have permission to ban that member.")
  }
  await postModlog(bot, guild, "Member banned", `**User:** ${member.toString()} (\`${member.id}\`)\n**Staff:** ${actor.toString()}\n**Reason:** ${why}`, DANGER)
  const extra = dmOk ? "" : " I couldn't DM them."
  return [dmOk, `**${member}** was banned. Reason: ${why}.${extra}`]
}

export async function performUnban(bot: any, guild: Guild, actor: any, userId: number): Promise<string> {
  if (!requireBotMember(guild).permissions.has("BanMembers")) throw new ModerationActionError("I need the Ban Members permission.")
  try {
    await guild.members.unban(String(userId), `Unbanned by ${actor}`)
  } catch {
    throw new ModerationActionError("I couldn't find a ban for that user ID or I don't have permission.")
  }
  await postModlog(bot, guild, "Member unbanned", `**User:** <@${userId}> (\`${userId}\`)\n**Staff:** ${actor.toString()}`, SUCCESS)
  return `<@${userId}> (\`${userId}\`) can join again.`
}

export async function performKick(bot: any, guild: Guild, actor: any, member: any, reason: string | null): Promise<string> {
  requireHierarchy(actor, member, guild)
  if (!guild.members.me?.permissions.has("KickMembers")) throw new ModerationActionError("I need the Kick Members permission.")
  const why = reason || "No reason provided."
  const dmOk = await tryDm(member, embed("You were kicked", `You were kicked from **${guild.name}**.\nReason: ${why}`, { color: DANGER }))
  try {
    await member.kick(reason = `${actor} : ${why}`)
  } catch {
    throw new ModerationActionError("I don't have permission to kick that member.")
  }
  const created = member.user.createdAt.getTime() / 1000
  await bot.db.addAltModAction(guild.id, member.id, "kick", created)
  await postModlog(bot, guild, "Member kicked", `**User:** ${member.toString()} (\`${member.id}\`)\n**Staff:** ${actor.toString()}\n**Reason:** ${why}`, DANGER)
  const extra = dmOk ? "" : " I couldn't DM them."
  return `**${member}** was kicked. Reason: ${why}.${extra}`
}

export async function performTimeout(bot: any, guild: Guild, actor: any, member: any, duration: string, reason: string | null): Promise<string> {
  requireHierarchy(actor, member, guild)
  if (!guild.members.me?.permissions.has("ModerateMembers")) throw new ModerationActionError("I need the Timeout Members permission.")
  const delta = parseDuration(duration)
  if (delta === null) throw new ModerationActionError("Use a number followed by s, m, h or d — for example `10m`, `1h`, `1d`. Max 28 days.")
  const why = reason || "No reason provided."
  const dmOk = await tryDm(member, embed("You were timed out", `You were timed out in **${guild.name}** for **${formatDelta(delta)}**.\nReason: ${why}`, { color: WARNING }))
  try {
    await member.timeout(delta * 1000, reason = `${actor} : ${why}`)
  } catch {
    throw new ModerationActionError("I don't have permission to timeout that member.")
  }
  await postModlog(bot, guild, "Member timed out", `**User:** ${member.toString()} (\`${member.id}\`)\n**Staff:** ${actor.toString()}\n**Duration:** ${formatDelta(delta)}\n**Reason:** ${why}`, WARNING)
  const extra = dmOk ? "" : " I couldn't DM them."
  return `**${member}** is timed out for **${formatDelta(delta)}**. Reason: ${why}.${extra}`
}

export async function performWarn(bot: any, guild: Guild, actor: any, member: any, reason: string | null): Promise<string> {
  requireHierarchy(actor, member, guild)
  const why = reason || "No reason provided."
  const countBefore = (await bot.db.getWarnings(guild.id, member.id)).length
  const warningId = await bot.db.addWarning(guild.id, member.id, actor.id, why)
  const total = countBefore + 1
  await tryDm(member, embed("You were warned", `You were warned in **${guild.name}**.\nReason: ${why}`, { color: WARNING }))
  await postModlog(bot, guild, "Member warned", `**User:** ${member.toString()} (\`${member.id}\`)\n**Staff:** ${actor.toString()}\n**Reason:** ${why}\n**Warnings:** ${total}`, WARNING)
  return `**${member}** was warned. Reason: ${why}\nWarning **#${warningId}**. They now have **${total}** warning${total !== 1 ? "s" : ""}.`
}

function staffUsername(user: any): string | null {
  if (!user) return null
  return user.username ?? user.globalName ?? user.displayName ?? null
}

export async function performClearwarns(bot: any, guild: Guild, memberLabel: string, userId: number, opts?: { actor?: any; reason?: string | null; userName?: string | null }): Promise<string> {
  const removedBy = opts?.actor?.id ?? 0
  const removedByName = opts?.actor ? staffUsername(opts.actor) : null
  const userName = opts?.userName ?? (guild.members.cache.get(String(userId)) ? staffUsername(guild.members.cache.get(String(userId))) : null)
  const removalReason = opts?.reason ?? null
  const removed = await bot.db.clearWarnings(guild.id, userId, removedBy, removedByName, userName, removalReason)
  return `Removed **${removed}** warning${removed !== 1 ? "s" : ""} from **${memberLabel}**.`
}

export async function postModlog(bot: any, guild: Guild, title: string, description: string, color: number = COLOR): Promise<void> {
  try {
    await bot.db.addModLog(guild.id, title, description)
  } catch {}
  const channelId = await bot.db.getFeatureChannel(guild.id, "modlog")
  if (!channelId) return
  const channel = guild.channels.cache.get(channelId) as TextChannel | undefined
  if (!channel) return
  try {
    await channel.send({ embeds: [embed(title, description, { color }).toLayout()] })
  } catch {}
}

export class Moderation extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.guild || !message.member) return
      if (!message.content.startsWith(".ban") && !message.content.startsWith(".kick") && !message.content.startsWith(".timeout") && !message.content.startsWith(".untimeout") && !message.content.startsWith(".mute") && !message.content.startsWith(".unmute") && !message.content.startsWith(".warn") && !message.content.startsWith(".warnings") && !message.content.startsWith(".clearwarns") && !message.content.startsWith(".purge") && !message.content.startsWith(".slowmode") && !message.content.startsWith(".lock") && !message.content.startsWith(".unlock")) return
      if (!message.member.permissions.has("BanMembers")) return

      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]
      const target = message.mentions.members?.first()

      if (cmd === "ban" && target) {
        try {
          const [dmOk, result] = await performBan(this.bot, message.guild, message.member, target, args.slice(2).join(" ") || null)
          await message.channel.send({ embeds: [embed("Member Banned", result, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "kick" && target) {
        try {
          const result = await performKick(this.bot, message.guild, message.member, target, args.slice(2).join(" ") || null)
          await message.channel.send({ embeds: [embed("Member Kicked", result, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "timeout" && target) {
        const duration = args[1]
        const reason = args.slice(2).join(" ") || null
        try {
          const result = await performTimeout(this.bot, message.guild, message.member, target, duration, reason)
          await message.channel.send({ embeds: [embed("Member Timed Out", result, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "untimeout" && target) {
        try {
          await target.timeout(null, { reason: `Timeout removed by ${message.member.displayName}` })
          await message.channel.send({ embeds: [embed("Timeout Removed", `**${target}** can speak again.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch {}
      } else if (cmd === "mute" && target) {
        const duration = args[1]
        const reason = args.slice(2).join(" ") || null
        try {
          const result = await performTimeout(this.bot, message.guild, message.member, target, duration, reason)
          await message.channel.send({ embeds: [embed("Member Muted", result, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "unmute" && target) {
        try {
          await target.timeout(null, { reason: `Timeout removed by ${message.member.displayName}` })
          await message.channel.send({ embeds: [embed("Timeout Removed", `**${target}** can speak again.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch {}
      } else if (cmd === "warn" && target) {
        try {
          const result = await performWarn(this.bot, message.guild, message.member, target, args.slice(2).join(" ") || null)
          await message.channel.send({ embeds: [embed("Member Warned", result, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "warnings" && target) {
        try {
          const rows = await this.bot.db.getWarnings(message.guild.id, target.id)
          if (!rows.length) {
            await message.channel.send({ embeds: [embed("Warnings", `**${target}** has no warnings.`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
            return
          }
          const lines = rows.map((row: any) => `**#${row.id}.** ${row.reason || "No reason provided."} — by <@${row.moderator_id}>`)
          await message.channel.send({ embeds: [embed(`Warnings for ${target}`, lines.slice(0, 25).join("\n"), { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch {}
      } else if (cmd === "clearwarns" && target) {
        try {
          const summary = await performClearwarns(this.bot, message.guild, target.toString(), target.id, {
            actor: message.member,
            reason: args.slice(2).join(" ") || null,
            userName: target.displayName,
          })
          await message.channel.send({ embeds: [embed("Warnings Cleared", summary, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch (e: any) {
          await message.channel.send({ embeds: [embed("Can't do that", e.message || String(e), { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      } else if (cmd === "purge") {
        if (!message.member.permissions.has("ManageMessages")) return
        const amount = Number(args[1])
        if (!amount || amount < 1 || amount > 100) {
          await message.channel.send({ embeds: [embed("Invalid Amount", "Choose a number from 1 to 100.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        if (!message.channel.isTextBased()) {
          await message.channel.send({ embeds: [embed("Can't Purge Here", "I can only purge text channels.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          const deleted = await (message.channel as TextChannel).bulkDelete(amount, true)
          await message.channel.send({ embeds: [embed("Messages Deleted", `Deleted **${deleted.size}** message${deleted.size !== 1 ? "s" : ""}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          await postModlog(this.bot, message.guild, "Messages Purged", `**Channel:** ${message.channel.toString()}\n**Staff:** ${message.member.toString()}\n**Deleted:** ${deleted.size}`, WARNING)
        } catch {}
      } else if (cmd === "slowmode") {
        if (!message.member.permissions.has("ManageChannels")) return
        const seconds = Number(args[1])
        if (!seconds || seconds < 0 || seconds > 21600) {
          await message.channel.send({ embeds: [embed("Invalid Slowmode", "Use a value from 0 to 21600 seconds.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          await (message.channel as TextChannel).edit({ rateLimitPerUser: seconds, reason: `Slowmode set by ${message.member.displayName}` })
          if (seconds === 0) {
            await message.channel.send({ embeds: [embed("Slowmode Off", "Slowmode has been disabled in this channel.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          } else {
            await message.channel.send({ embeds: [embed("Slowmode Updated", `Members can send one message every **${seconds}** second${seconds !== 1 ? "s" : ""}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
          }
        } catch {}
      } else if (cmd === "lock") {
        if (!message.member.permissions.has("ManageChannels")) return
        const channel = message.mentions.channels.first() ?? message.channel
        if (!channel.isTextBased()) {
          await message.channel.send({ embeds: [embed("Can't Lock That", "I can only lock text channels.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          const overwrite = channel.permissionOverwrites.cache.find((o: any) => o.id === message.guild!.roles.everyone.id)
          if (overwrite) {
            await overwrite.edit({ SendMessages: false }, { reason: `Locked by ${message.member.displayName}` })
          } else {
            await message.channel.permissionOverwrites.create(message.guild!.roles.everyone, { SendMessages: false }, { reason: `Locked by ${message.member.displayName}` })
          }
          await message.channel.send({ embeds: [embed("Channel Locked", `${channel.toString()} is locked. @everyone can no longer send messages.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch {}
      } else if (cmd === "unlock") {
        if (!message.member.permissions.has("ManageChannels")) return
        const channel = message.mentions.channels.first() ?? message.channel
        if (!channel.isTextBased()) {
          await message.channel.send({ embeds: [embed("Can't Unlock That", "I can only unlock text channels.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        try {
          const overwrite = channel.permissionOverwrites.cache.find((o: any) => o.id === message.guild!.roles.everyone.id)
          if (overwrite) {
            await overwrite.edit({ SendMessages: null }, { reason: `Unlocked by ${message.member.displayName}` })
          } else {
            await message.channel.permissionOverwrites.create(message.guild!.roles.everyone, { SendMessages: null }, { reason: `Unlocked by ${message.member.displayName}` })
          }
          await message.channel.send({ embeds: [embed("Channel Unlocked", `${channel.toString()} is unlocked.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } catch {}
      }
    })

    this.bot.on(Events.GuildBanAdd, async (ban: any) => {
      try {
        const settings = await this.bot.db.getSettings(ban.guild.id)
        if (!settings || Number(settings.ban_announce_enabled || 0) !== 1) return
        const channelId = settings.ban_announce_channel_id
        if (!channelId) return
        const channel = ban.guild.channels.cache.get(channelId) as TextChannel | undefined
        if (!channel) return
        const text = renderBanMessage(settings.ban_announce_message ?? null, {
          user: ban.user, guild: ban.guild, reason: ban.reason || "No reason provided.", moderator: null, defaultMessage: DEFAULT_BAN_ANNOUNCE,
        })
        await channel.send({ embeds: [embed("Member Banned", text, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Moderation(bot)
  await cog.setup()
}
