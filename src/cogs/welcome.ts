import { Events, GuildMember, User, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, NO_MENTIONS, SUCCESS, V2Card } from "../utils"

export const DEFAULT_WELCOME = "Welcome to {server}, {mention}! You are member #{membercount}."
export const DEFAULT_LEAVE = "{username} has left {server}."
export const LEAVE_PLACEHOLDERS = "{user} {username} {server} {membercount}"

export function renderWelcome(template: string | null, member: GuildMember): string {
  const guild = member.guild
  return (
    (template ?? DEFAULT_WELCOME)
      .replace("{user}", member.displayName)
      .replace("{mention}", member.toString())
      .replace("{server}", guild.name)
      .replace("{membercount}", String(guild.memberCount ?? guild.members.cache.size))
  )
}

export function renderLeave(template: string | null, user: User, guild: any): string {
  const username = user.username ?? String(user)
  const mention = `<@${user.id}>`
  const count = guild.memberCount ?? guild.members.cache.size
  return (
    (template ?? DEFAULT_LEAVE)
      .replace("{user}", mention)
      .replace("{username}", username)
      .replace("{server}", guild.name)
      .replace("{membercount}", String(count))
  )
}

export class Welcome extends BaseCog {
  setup(): void {
    this.bot.on(Events.GuildMemberAdd, async (member: any) => {
      if (member.user.bot) return
      const channelId = await this.bot.db.getFeatureChannel(member.guild.id, "welcome")
      if (!channelId) return
      const channel = member.guild.channels.cache.get(channelId) as TextChannel | undefined
      if (!channel || !channel.isTextBased()) return
      const settings = await this.bot.db.getSettings(member.guild.id)
      const text = renderWelcome(settings?.welcome_message ?? null, member)
      try {
        await channel.send({ embeds: [this.welcomeEmbed(member, text).toLayout()] })
      } catch {}
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".setwelcome") && !message.content.startsWith(".welcometest")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("ManageGuild")) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]

      if (cmd === "setwelcome") {
        const channelMatch = args[1]?.match(/<#(\d+)>/)
        const channelId = channelMatch ? Number(channelMatch[1]) : null
        const messageText = args.slice(2).join(" ") || null
        if (channelId === null) {
          await this.bot.db.setFeatureChannel(message.guild.id, "welcome", null)
          await message.channel.send({ embeds: [embed("Welcome Messages Disabled", "I won't greet new members until you set a channel again.", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        await this.bot.db.setFeatureChannel(message.guild.id, "welcome", channelId)
        await this.bot.db.updateSettings(message.guild.id, { welcome_message: messageText ?? DEFAULT_WELCOME })
        const preview = renderWelcome(messageText ?? DEFAULT_WELCOME, message.member as any)
        await message.channel.send({ embeds: [embed("Welcome Channel Set", `New members will be greeted in <#${channelId}>.\n\nPreview:\n${preview}\n\nPlaceholders: \`{mention}\` \`{user}\` \`{server}\` \`{membercount}\``, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
      } else if (cmd === "welcometest") {
        const channelId = await this.bot.db.getFeatureChannel(message.guild.id, "welcome")
        if (!channelId) {
          await message.channel.send({ embeds: [embed("Welcome Isn't Set Up", "Set a channel first with `.setwelcome #channel`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const channel = message.guild.channels.cache.get(channelId) as TextChannel | undefined
        if (!channel || !channel.isTextBased()) {
          await message.channel.send({ embeds: [embed("Channel Missing", "The welcome channel was deleted. Set it again with `.setwelcome`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const settings = await this.bot.db.getSettings(message.guild.id)
        const text = renderWelcome(settings?.welcome_message ?? null, message.member as any)
        await channel.send({ embeds: [this.welcomeEmbed(message.member as any, text).toLayout()] })
        if (channelId !== message.channel.id) {
          await message.channel.send({ embeds: [embed("Test Sent", `Posted a preview in ${channel.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        } else {
          await message.channel.send({ embeds: [embed("Test Sent", "The welcome preview is above.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
        }
      }
    })

    this.bot.on(Events.GuildMemberRemove, async (member: any) => {
      if (member.user.bot) return
      const settings = await this.bot.db.getSettings(member.guild.id)
      if (!settings || Number(settings.leave_enabled || 0) !== 1) return
      const channelId = settings.leave_channel_id
      if (!channelId) return
      const channel = member.guild.channels.cache.get(channelId) as TextChannel | undefined
      if (!channel || !channel.isTextBased()) return
      try {
        await member.guild.bans.fetch(member)
        return
      } catch {}
      const text = renderLeave(settings.leave_message ?? null, member.user, member.guild)
      const card = embed("Member Left", text)
      card.setThumbnail(member.user.displayAvatarURL())
      try {
        await channel.send({ embeds: [card.toLayout()], allowedMentions: NO_MENTIONS })
      } catch {}
    })
  }

  welcomeEmbed(member: GuildMember, text: string): V2Card {
    const e = embed("Welcome!", text)
    e.setThumbnail(member.user.displayAvatarURL() ?? null)
    if (member.guild.icon) e.setAuthor(member.guild.name, member.guild.icon ?? undefined)
    return e
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Welcome(bot)
  await cog.setup()
}
