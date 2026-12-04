import { Events, Guild, User } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING } from "../utils"

type TrollEffect = {
  userId: number
  effect: string
  expiresAt: number
}

const EFFECTS = new Set(["drunk", "uwu", "farter", "weirdcaps", "scrambled", "reversed", "upsidedown", "invisible", "wubba", "rickroller"])
const MAX_MINUTES = 1440
const DEFAULT_MINUTES = 60

export class Troll extends BaseCog {
  private effects: Map<string, TrollEffect> = new Map()

  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (message.author.bot || !message.guild || message.webhookId) return
      if (message.content.startsWith(".") || message.content.startsWith("/") || message.content.startsWith("!") || message.content.startsWith("+")) return
      const key = `${message.guildId}:${message.author.id}`
      const entry = this.effects.get(key)
      if (!entry || entry.expiresAt <= Date.now() / 1000) {
        if (entry && entry.expiresAt <= Date.now() / 1000) this.effects.delete(key)
        return
      }
      let transformed = message.content || ""
      const eff = entry.effect
      if (eff === "reversed") transformed = transformed.split("").reverse().join("")
      else if (eff === "upsidedown") transformed = transformed.split("").reverse().join("")
      else if (eff === "invisible") transformed = `||${transformed}||`
      else if (eff === "rickroller") transformed = "Never gonna give you up"
      else if (eff === "drunk") transformed = transformed.replace(/[aeiou]/g, "hic ")
      else if (eff === "uwu") transformed = transformed.replace(/r|l/g, "w").replace(/ove/g, "uv")
      else if (eff === "weirdcaps") transformed = transformed.split("").map((c: string, i: number) => i % 2 === 0 ? c.toUpperCase() : c.toLowerCase()).join("")
      else if (eff === "scrambled") {
        const parts = transformed.split(" ")
        transformed = parts.map((p: string) => p.split("").sort(() => Math.random() - 0.5).join("")).join(" ")
      }
      else if (eff === "wubba") transformed = "wubba lubba dub dub — " + transformed
      else if (eff === "farter") transformed = transformed.replace(/[aeiou]/gi, "brrt ")
      if (transformed === message.content) return
      try {
        await message.delete()
        await message.channel.send(transformed, { username: message.author.displayName, avatarURL: message.author.displayAvatarURL() })
      } catch {}
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".troll")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("ManageMessages")) return
      const args = message.content.slice(".troll".length).trim().split(/\s+/)
      const target = message.mentions.members?.first()
      if (!target) {
        await message.channel.send({ embeds: [embed("Troll", "Mention a user to troll.", { color: DANGER }).toEmbed()] })
        return
      }
      const effect = args[1]
      if (!effect || !EFFECTS.has(effect)) {
        await message.channel.send({ embeds: [embed("Troll", `Valid effects: ${[...EFFECTS].join(", ")}`, { color: DANGER }).toEmbed()] })
        return
      }
      if (effect === "off" || effect === "clear") {
        const key = `${message.guildId}:${target.id}`
        this.effects.delete(key)
        await message.channel.send({ embeds: [embed("Troll", `Cleared troll effect for ${target.toString()}.`, { color: SUCCESS }).toEmbed()] })
        return
      }
      let minutes = DEFAULT_MINUTES
      if (args[2]) {
        const m = Number(args[2])
        if (!isNaN(m) && m > 0) minutes = Math.min(m, MAX_MINUTES)
      }
      const expiresAt = Date.now() / 1000 + minutes * 60
      this.effects.set(`${message.guildId}:${target.id}`, { userId: target.id, effect, expiresAt })
      await message.channel.send({ embeds: [embed("Troll Applied", `${target.toString()} is now under the \`${effect}\` effect for ${minutes} minute${minutes !== 1 ? "s" : ""}.`, { color: WARNING }).toEmbed()] })
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".troll list")) return
      if (!message.guild) return
      const now = Date.now() / 1000
      const active = [...this.effects.entries()].filter(([k, v]) => k.startsWith(`${message.guildId}:`) && v.expiresAt > now)
      if (!active.length) {
        await message.channel.send({ embeds: [embed("Active Trolls", "No active troll effects.", { color: COLOR }).toEmbed()] })
        return
      }
      const desc = active.map(([, v]) => `• <@${v.userId}> — \`${v.effect}\` (ends <t:${Math.floor(v.expiresAt)}:R>)`).join("\n")
      await message.channel.send({ embeds: [embed("Active Trolls", desc, { color: COLOR }).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Troll(bot)
  await cog.setup()
}
