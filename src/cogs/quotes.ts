import { Events, Guild, User, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, V2Card } from "../utils"

const MESSAGE_LINK_RE = /(?:https?:\/\/)?(?:ptb\.|canary\.)?discord(?:app)?\.com\/channels\/(\d+|@me)\/(\d+)\/(\d+)/i
const SNOWFLAKE_RE = /^\d{15,25}$/
const USER_MENTION_RE = /^(?:<@!?(\d{15,25})>|(\d{15,25}))$/
const PAGE_SIZE = 8

function parseMessageLink(text: string): [string, number, number] | null {
  const match = MESSAGE_LINK_RE.exec((text || "").trim())
  if (!match) return null
  return [match[1], Number(match[2]), Number(match[3])]
}

function parseQuoteNumber(raw: string): number | null {
  const text = (raw || "").trim().replace(/^#/, "")
  if (/^\d+$/.test(text)) {
    const number = Number(text)
    if (number >= 1 && number <= 1_000_000) return number
  }
  return null
}

function parseMemberId(raw: string): number | null {
  const match = USER_MENTION_RE.exec((raw || "").trim())
  if (!match) return null
  return Number(match[1] ?? match[2])
}

function parseListQuery(query?: string): [number | null, number] {
  let userId: number | null = null
  let page = 1
  for (const token of (query || "").split(/\s+/)) {
    const uid = parseMemberId(token)
    if (uid !== null) { if (userId === null) userId = uid; continue }
    if (/^\d+$/.test(token) && Number(token) < 10_000) page = Math.max(1, Number(token))
  }
  return [userId, page]
}

function isImageAttachment(att: any): boolean {
  const ct = (att?.contentType ?? "").toLowerCase()
  if (ct.startsWith("image/")) return true
  const name = (att?.filename ?? "").toLowerCase()
  return name.endsWith(".png") || name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".gif") || name.endsWith(".webp")
}

function extractQuotePayload(message: any): [string, string | null] {
  const content = (message.content || "").trim()
  let imageUrl: string | null = null
  const attachments = message.attachments?.values ? [...message.attachments.values()] : []
  for (const att of attachments) {
    if (imageUrl === null && att.url && isImageAttachment(att)) imageUrl = att.url
  }
  if (!content) {
    const stickers = message.stickers?.values ? [...message.stickers.values()] : []
    if (stickers.length) return [`(sticker: ${stickers[0].name})`, imageUrl]
    const embeds = message.embeds?.values ? [...message.embeds.values()] : []
    if (embeds.length) {
      const emb = embeds[0]
      const desc = emb.description ?? emb.title ?? ""
      if (desc.trim()) return [desc.trim(), imageUrl]
      const img = emb.image
      if (img?.url) imageUrl = img.url
      else {
        const thumb = emb.thumbnail
        if (thumb?.url) imageUrl = thumb.url
      }
    }
  }
  if (!content && attachments.length && imageUrl === null) {
    const names = attachments.filter((a: any) => a.filename).map((a: any) => a.filename).slice(0, 3).join(", ")
    return [names ? `(attachment: ${names})` : "(attachment)", imageUrl]
  }
  return [content.slice(0, 2000), imageUrl]
}

function asBlockquote(text: string): string {
  const lines = (text || "").split("\n") || [""]
  return lines.map((line) => line ? `> ${line}` : ">").join("\n")
}

function previewText(content: string, limit = 80): string {
  const text = (content || "").split(/\s+/).join(" ")
  if (!text) return "…"
  if (text.length <= limit) return text
  return text.slice(0, limit - 1) + "…"
}

function canDeleteQuote(row: any, userId: number, opts?: { manageMessages?: boolean; manageGuild?: boolean; administrator?: boolean }): boolean {
  if (userId === Number(row.saved_by) || userId === Number(row.author_id)) return true
  return Boolean(opts?.manageMessages || opts?.manageGuild || opts?.administrator)
}

function quoteCard(row: any, alreadySaved = false): V2Card {
  const number = Number(row.guild_quote_id)
  const author = row.author_name || "Unknown"
  const content = row.content || ""
  const jump = row.jump_url || ""
  const bodyParts: string[] = []
  if (content) bodyParts.push(asBlockquote(content))
  if (jump) bodyParts.push(`[Jump to message](${jump})`)
  const card = embed(`Quote #${number}`, bodyParts.join("\n") || "*(no text)*", { color: COLOR })
  card.setAuthor(author)
  if (row.author_avatar) card.setThumbnail(row.author_avatar)
  if (row.attachment_url) card.setImage(row.attachment_url)
  const created = Number(row.created_at ?? 0)
  const footerBits: string[] = []
  if (created) footerBits.push(`<t:${created}:f>`)
  if (alreadySaved) footerBits.push("already in the quote book")
  if (footerBits.length) card.setFooter(footerBits.join(" · "))
  return card
}

export class Quotes extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".quote")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "random") {
        const row = await this.bot.db.randomQuote(message.guild.id)
        if (!row) {
          await message.channel.send({ embeds: [embed("No Quotes", "No quotes saved yet.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        await message.channel.send({ embeds: [quoteCard(row).toLayout()], allowedMentions: NO_MENTIONS })
      } else if (sub === "list") {
        const offset = Number(args[1]) || 0
        const limit = PAGE_SIZE
        const userIdArg = message.mentions.users.first()
        const authorId = userIdArg ? userIdArg.id : null
        const rows = await this.bot.db.listQuotes(message.guild.id, authorId ?? undefined, offset, limit)
        if (!rows.length) {
          await message.channel.send({ embeds: [embed("No Quotes", "No quotes saved yet.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const lines = rows.map((q: any) => `**#${q.guild_quote_id}** ${q.author_name}`)
        await message.channel.send({ embeds: [embed("Quotes", lines.join("\n"), { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
      } else if (sub === "show") {
        const number = parseQuoteNumber(args[1] ?? "")
        if (!number) {
          await message.channel.send({ embeds: [embed("Invalid ID", "Usage: `.quote show <id>`", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const row = await this.bot.db.getQuote(message.guild.id, number)
        if (!row) {
          await message.channel.send({ embeds: [embed("Not Found", `Quote #${number} doesn't exist.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        await message.channel.send({ embeds: [quoteCard(row).toLayout()], allowedMentions: NO_MENTIONS })
      } else if (sub === "delete") {
        const number = parseQuoteNumber(args[1] ?? "")
        if (!number) {
          await message.channel.send({ embeds: [embed("Invalid ID", "Usage: `.quote delete <id>`", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const row = await this.bot.db.getQuote(message.guild.id, number)
        if (!row) {
          await message.channel.send({ embeds: [embed("Not Found", `Quote #${number} doesn't exist.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        const perms = message.member.permissions
        const can = canDeleteQuote(row, message.author.id, { manageMessages: perms.has("ManageMessages"), manageGuild: perms.has("ManageGuild"), administrator: perms.has("Administrator") })
        if (!can) {
          await message.channel.send({ embeds: [embed("Not Allowed", "You can only delete quotes you saved or quotes from you.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        await this.bot.db.deleteQuote(message.guild.id, number)
        await message.channel.send({ embeds: [embed("Quote Deleted", `Quote #${number} has been removed.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
      } else {
        const target = message.mentions.members?.first()
        const row = await this.bot.db.randomQuote(message.guild.id, target?.id ?? undefined)
        if (!row) {
          await message.channel.send({ embeds: [embed("No Quotes", "No quotes saved yet.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
          return
        }
        await message.channel.send({ embeds: [quoteCard(row).toLayout()], allowedMentions: NO_MENTIONS })
      }
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild || message.webhookId) return
      const reference = message.reference
      let replied: any = null
      if (reference && reference.messageId) {
        try { replied = await message.channel.messages.fetch(reference.messageId) } catch {}
      }
      if (!replied) return
      const content = (message.content || "").trim()
      if (content !== ".quote") return
      if (!message.channel.isTextBased()) return
      const row = await this.bot.db.addQuote({
        guildId: message.guild.id,
        messageId: replied.id,
        channelId: replied.channel.id,
        authorId: replied.author.id,
        authorName: replied.author.displayName ?? replied.author.username,
        authorUsername: replied.author.username,
        authorAvatar: replied.author.displayAvatarURL(),
        content: extractQuotePayload(replied)[0],
        attachmentUrl: extractQuotePayload(replied)[1],
        jumpUrl: replied.url,
        createdAt: replied.createdAt.getTime() / 1000,
        savedBy: message.author.id,
      })
      if (!row) {
        await message.channel.send({ embeds: [embed("Quotes", "That message has nothing to quote.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      await message.channel.send({ embeds: [quoteCard(row, true).toLayout()], allowedMentions: NO_MENTIONS })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Quotes(bot)
  await cog.setup()
}
