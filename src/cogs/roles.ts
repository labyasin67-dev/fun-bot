import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, embed, textLayout } from "../utils"
import { Message, TextChannel, GuildMember, Role } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export interface SelfRoleRow {
  role_id: number | string
  label: string
  emoji: string | null
}

export async function toggleSelfRole(interaction: any, roleId: number): Promise<void> {
  if (!interaction.guild) {
    await interaction.response.sendMessage({ content: "This only works in a server.", ephemeral: true })
    return
  }
  const role = interaction.guild.roles.cache.get(roleId)
  if (!role) {
    await interaction.response.sendMessage({ content: "That role no longer exists. Ask a mod to update the panel.", ephemeral: true })
    return
  }
  const me = interaction.guild.me
  if (!me || role.name === "@everyone" || role.managed) {
    await interaction.response.sendMessage({ content: "I can't assign that role. It may be above me or managed.", ephemeral: true })
    return
  }
  const member = interaction.user as GuildMember | null
  try {
    if (member?.roles.cache.has(String(roleId))) {
      await interaction.response.sendMessage({ content: `Removed ${role.toString()}.`, ephemeral: true })
    } else {
      await interaction.response.sendMessage({ content: `Gave you ${role.toString()}.`, ephemeral: true })
    }
  } catch {
    await interaction.response.sendMessage({ content: "I couldn't update your roles just then. Try again.", ephemeral: true })
  }
}

export function buildSelfRoleView(rows: SelfRoleRow[]): { children: Array<{ type: string; roleId: number; label: string; emoji: string | null }> } {
  const children: Array<{ type: string; roleId: number; label: string; emoji: string | null }> = []
  for (let i = 0; i < Math.min(rows.length, 25); i++) {
    const row = rows[i]
    children.push({ type: "button", roleId: Number(row.role_id), label: row.label, emoji: row.emoji ?? null })
  }
  return { children }
}

export function canManageRole(actor: any, botMember: any, role: any): string | null {
  if (role.name === "@everyone" || role.managed) return "I can't change a managed or @everyone role."
  if (role.position && botMember.roles.highest.position && role.position >= botMember.roles.highest.position) return "That role is higher than or equal to my highest role."
  if (actor.id !== actor.guild.ownerId && role.position && actor.roles.highest.position && role.position >= actor.roles.highest.position) return "That role is higher than or equal to your highest role."
  return null
}

export class Roles extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".selfrole")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]
      if (!sub) {
        await channelSend(message.channel, { embeds: [embed(
          "Self-roles",
          "• `.selfrole add @role [label] [emoji]` — add a role to the panel\n" +
          "• `.selfrole remove @role` — take it off the panel\n" +
          "• `.selfrole list` — show configured roles\n" +
          "• `.selfrole panel` — post the button panel in this channel",
          { color: COLOR },
        ).toLayout()] })
        return
      }
      if (sub === "add") {
        await this.selfroleAdd(message)
      } else if (sub === "remove") {
        await this.selfroleRemove(message)
      } else if (sub === "list") {
        await this.selfroleList(message)
      } else if (sub === "panel") {
        await this.selfrolePanel(message)
      }
    })
  }

  private async selfroleAdd(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const role = message.mentions.roles.first()
    if (!role) {
      await channelSend(message.channel, embed("No role mentioned", "Please mention a role to add.", { color: DANGER }).toLayout())
      return
    }
    const existing = await this.bot.db.selfRoles(Number(message.guild.id))
    const already = existing.some((r: any) => Number(r.role_id) === Number(role.id))
    if (!already && existing.length >= 25) {
      await channelSend(message.channel, embed("Panel is full", "You can have at most 25 self-roles.", { color: DANGER }).toLayout())
      return
    }
    await this.bot.db.addSelfRole(Number(message.guild.id), Number(role.id), role.name, null)
    await channelSend(message.channel, embed("Self-role added", `${role.toString()} is on the panel. Run .selfrole panel to post or refresh it.`, { color: SUCCESS }).toLayout())
  }

  private async selfroleRemove(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const role = message.mentions.roles.first()
    if (!role) {
      await channelSend(message.channel, embed("No role mentioned", "Please mention a role to remove.", { color: DANGER }).toLayout())
      return
    }
    const ok = await this.bot.db.removeSelfRole(Number(message.guild.id), Number(role.id))
    if (!ok) {
      await channelSend(message.channel, embed("Not on the panel", `${role.toString()} isn't a self-role.`, { color: DANGER }).toLayout())
      return
    }
    await channelSend(message.channel, embed("Self-role removed", `${role.toString()} is no longer on the panel. Post a new panel with .selfrole panel.`, { color: SUCCESS }).toLayout())
  }

  private async selfroleList(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const rows: any[] = await this.bot.db.selfRoles(Number(message.guild.id))
    if (!rows.length) {
      await channelSend(message.channel, embed("No self-roles", "Add some with .selfrole add @role.", { color: COLOR }).toLayout())
      return
    }
    const lines = rows.map((row: any) => {
      const role = message.guild!.roles.cache.get(String(row.role_id))
      const mention = role ? role.toString() : `${row.role_id} (deleted)`
      const emoji = row.emoji ? `${row.emoji} ` : ""
      return `${emoji}${mention} — ${row.label}`
    })
    await channelSend(message.channel, embed("Self-roles", lines.join("\n")).toLayout())
  }

  private async selfrolePanel(message: Message): Promise<void> {
    if (!message.guild || !message.channel) return
    if ("send" in message.channel) {
      try {
        await this.postPanel(message.channel as TextChannel)
      } catch (err: any) {
        await channelSend(message.channel, embed("No self-roles", err.message ?? "No self-roles.", { color: DANGER }).toLayout())
      }
    }
  }

  async postPanel(channel: TextChannel): Promise<unknown> {
    const rows: any[] = await this.bot.db.selfRoles(Number(channel.guild.id))
    if (!rows.length) throw new Error("Add some first with .selfrole add @role.")
    const view = buildSelfRoleView(rows)
    const e = embed("Pick your roles", "Click a button to add or remove a role.")
    return await channel.send({ embeds: [e.toLayout()], components: view.children as any })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Roles(bot)
  cog.setup()
}
