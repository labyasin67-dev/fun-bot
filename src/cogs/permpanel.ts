import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout, V2Card, NO_MENTIONS } from "../utils"
import { Message, TextChannel, GuildMember, Role } from "discord.js"
import { mergeCardAndView, actionRow, layoutView, setModalDefault } from "./components_v2"

async function channelSend(channel: Message["channel"], opts: unknown, extra?: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown, e?: unknown) => Promise<unknown>)(opts, extra)
  }
}

const PAGE_SIZE = 16

function _discordPermissionNames(): string[] {
  const PermissionFlagsBits = require("discord.js").PermissionFlagsBits
  const names: string[] = []
  for (const [name, value] of Object.entries(PermissionFlagsBits)) {
    if (typeof value === "number" && Number.isInteger(value) && value > 0) {
      names.push(name)
    }
  }
  return names.sort()
}

export const PERMISSION_NAMES: string[] = _discordPermissionNames()

export function permDisplay(name: string): string {
  return name.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ")
}

export function permButtonStyle(enabled: boolean): number {
  return enabled ? 3 : 4
}

export interface MinLevelModalData {
  cog: any
  current: number
}

export class MinLevelModal {
  private cog: any
  private current: number

  constructor(cog: any, current: number) {
    this.cog = cog
    this.current = current
  }

  build(): any {
    const { TextInputBuilder, TextInputStyle, ModalBuilder, ActionRowBuilder } = require("discord.js")
    const input = new TextInputBuilder()
      .setCustomId("min_level")
      .setLabel("Minimum level (0-1000)")
      .setPlaceholder("e.g. 5")
      .setMinLength(1)
      .setMaxLength(4)
      .setRequired(true)
      .setStyle(TextInputStyle.Short)
    input.setDefault(String(this.current))
    const row = new ActionRowBuilder().addComponents(input)
    return new ModalBuilder().setCustomId("min_level_modal").setTitle("Set Minimum Level").addComponents(row)
  }

  async onSubmit(interaction: any): Promise<void> {
    const raw = String(interaction.fields?.getTextInputValue?.("min_level")).trim()
    if (!/^\d+$/.test(raw)) {
      await interaction.response.sendMessage(textLayout("Enter a whole number between 0 and 1000."), { ephemeral: true })
      return
    }
    const level = Number(raw)
    if (level < 0 || level > 1000) {
      await interaction.response.sendMessage(textLayout("Level must be between 0 and 1000."), { ephemeral: true })
      return
    }
    await this.cog.db.setCustomRoleGlobalSettings(interaction.guild.id, { min_level: level })
    await interaction.response.sendMessage(embed("Minimum level set", "Global minimum level is now **" + level + "**.", { color: SUCCESS }).toLayout(), { ephemeral: true })
  }
}

export class PermListView {
  private cog: any
  private guild: any
  private enabled: Set<string>
  private page: number
  private totalPages: number

  static async create(cog: any, guild: any, page: number = 0): Promise<PermListView> {
    const enabled = new Set<string>(await cog.db.getCustomRoleGlobalPermissions(guild.id))
    return new PermListView(cog, guild, enabled, page)
  }

  constructor(cog: any, guild: any, enabled: Set<string>, page: number = 0) {
    this.cog = cog
    this.guild = guild
    this.enabled = enabled
    this.totalPages = Math.max(1, Math.ceil(PERMISSION_NAMES.length / PAGE_SIZE))
    this.page = Math.max(0, Math.min(page, this.totalPages - 1))
  }

  build(): any {
    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const start = this.page * PAGE_SIZE
    const slice = PERMISSION_NAMES.slice(start, start + PAGE_SIZE)
    const rows: any[] = []
    let rowIndex = 0
    let currentRow = new ActionRowBuilder()

    for (let index = 0; index < slice.length; index++) {
      const name = slice[index]
      const btn = new ButtonBuilder()
        .setCustomId("gperm:" + name)
        .setLabel(permDisplay(name).slice(0, 80))
        .setStyle(permButtonStyle(this.enabled.has(name)))
      currentRow.addComponents(btn)
      rowIndex++
      if (rowIndex % 4 === 0 || index === slice.length - 1) {
        rows.push(currentRow)
        if (index !== slice.length - 1) {
          currentRow = new ActionRowBuilder()
        }
      }
    }

    const navRow = new ActionRowBuilder()
    const prevBtn = new ButtonBuilder().setCustomId("gperm:prev").setLabel("Prev").setStyle(ButtonStyle.Secondary)
    prevBtn.setDisabled(this.page === 0)
    const pageBtn = new ButtonBuilder().setCustomId("gperm:page").setLabel("Page " + (this.page + 1) + "/" + this.totalPages).setStyle(ButtonStyle.Secondary).setDisabled(true)
    const nextBtn = new ButtonBuilder().setCustomId("gperm:next").setLabel("Next").setStyle(ButtonStyle.Secondary)
    nextBtn.setDisabled(this.page >= this.totalPages - 1)
    const backBtn = new ButtonBuilder().setCustomId("gperm:back").setLabel("Back").setStyle(ButtonStyle.Secondary)
    navRow.addComponents(prevBtn, pageBtn, nextBtn, backBtn)
    rows.push(navRow)

    return rows
  }

  async _makePermCallback(name: string): Promise<(interaction: any) => Promise<void>> {
    return async (interaction: any) => {
      if (interaction.guild === null) {
        await interaction.response.sendMessage(textLayout("Server only."), { ephemeral: true })
        return
      }
      const currently = await this.cog.db.hasCustomRoleGlobalPermission(this.guild.id, name)
      await this.cog.db.setCustomRoleGlobalPermission(this.guild.id, name, !currently)
      const newView = await PermListView.create(this.cog, this.guild, this.page)
      await interaction.response.editMessage({ components: newView.build() })
    }
  }

  async onPrev(interaction: any): Promise<void> {
    const newView = await PermListView.create(this.cog, this.guild, this.page - 1)
    await interaction.response.editMessage({ components: newView.build() })
  }

  async onNext(interaction: any): Promise<void> {
    const newView = await PermListView.create(this.cog, this.guild, this.page + 1)
    await interaction.response.editMessage({ components: newView.build() })
  }

  async onBack(interaction: any): Promise<void> {
    await interaction.response.editMessage({ components: [] })
  }
}

export class PermFormView {
  private cog: any
  private guild: any
  private card: V2Card | null = null

  constructor(cog: any, guild: any) {
    this.cog = cog
    this.guild = guild
  }

  async refresh(interaction: any): Promise<void> {
    const row = await this.cog.db.getCustomRoleGlobalSettings(this.guild.id)
    const enabled = row ? Number(row.enabled) : 1
    const minLevel = row ? Number(row.min_level) : 0
    const perms = await this.cog.db.getCustomRoleGlobalPermissions(this.guild.id)

    const status = enabled ? "On" : "Off"
    const statusEmoji = enabled ? "\u{1F7E2}" : "\u{1F534}"
    const permList = perms.length ? perms.map(permDisplay).join(", ") : "None"
    const truncated = permList.length > 900 ? permList.slice(0, 900) + " \u2026" : permList

    this.card = embed(
      "Custom Role Permission Panel (Global)",
      "Feature: " + statusEmoji + " **" + status + "**\nMinimum level: **" + minLevel + "** (0-1000)\nEnabled permissions (" + perms.length + "): " + truncated,
      { color: enabled ? SUCCESS : DANGER },
    )
    this.card.setFooter("Global default config for custom role owners. Does not touch server roles.")

    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const toggleLabel = "Feature: " + (enabled ? "Off" : "On")
    const toggleBtn = new ButtonBuilder().setCustomId("form:toggle").setLabel(toggleLabel).setStyle(permButtonStyle(enabled === 1))
    const levelBtn = new ButtonBuilder().setCustomId("form:level").setLabel("Min Level: " + minLevel).setStyle(ButtonStyle.Secondary)
    const permsBtn = new ButtonBuilder().setCustomId("form:perms").setLabel("Manage Permissions").setStyle(ButtonStyle.Primary)

    const rows = [new ActionRowBuilder().addComponents(toggleBtn), new ActionRowBuilder().addComponents(levelBtn), new ActionRowBuilder().addComponents(permsBtn)]

    await interaction.response.editMessage({ embeds: [this.card.toEmbed()], components: rows })
  }

  async onToggle(interaction: any): Promise<void> {
    const row = await this.cog.db.getCustomRoleGlobalSettings(interaction.guild.id)
    const current = row ? Number(row.enabled) : 1
    await this.cog.db.setCustomRoleGlobalSettings(interaction.guild.id, { enabled: current === 1 ? 0 : 1 })
    await this.refresh(interaction)
  }

  async onLevel(interaction: any): Promise<void> {
    const row = await this.cog.db.getCustomRoleGlobalSettings(interaction.guild.id)
    const current = row ? Number(row.min_level) : 0
    const modal = new MinLevelModal(this.cog, current).build()
    await interaction.response.showModal(modal)
  }

  async onPerms(interaction: any): Promise<void> {
    const view = await PermListView.create(this.cog, this.guild, 0)
    await interaction.response.editMessage({
      embeds: [embed("Custom Role Permission Panel (Global)", "Click a permission to toggle it (green = on, red = off) for the global config.", { color: COLOR }).toEmbed()],
      components: view.build(),
    })
  }
}

export class PermPanel extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".permpanel")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("ManageRoles")) return

      const args = message.content.slice(1).split(/\s+/)
      const sub1 = args[1]
      const sub2 = args[2]

      if (!sub1) {
        await channelSend(message.channel,embed("Custom Role Permission Panel", "Use `.permpanel custom role` to open the global config form.", { color: COLOR }).toLayout(), { allowedMentions: NO_MENTIONS })
        return
      }

      if (sub1 === "custom" && !sub2) {
        await channelSend(message.channel,embed("Custom Role Permissions", "Use `.permpanel custom role` to open the global config form.", { color: COLOR }).toLayout(), { allowedMentions: NO_MENTIONS })
        return
      }

      if (sub1 === "custom" && sub2 === "role") {
        await this.openGlobalConfig(message)
        return
      }

      await channelSend(message.channel,textLayout("Unknown `.permpanel` subcommand. Use `.permpanel custom role`."))
    })
  }

  private async openGlobalConfig(message: Message): Promise<void> {
    if (!message.guild) return
    const row = await this.bot.db.getCustomRoleGlobalSettings(Number(message.guild.id))
    const enabled = row ? Number(row.enabled) : 1
    const minLevel = row ? Number(row.min_level) : 0
    const perms = await this.bot.db.getCustomRoleGlobalPermissions(Number(message.guild.id))

    const status = enabled ? "On" : "Off"
    const statusEmoji = enabled ? "\u{1F7E2}" : "\u{1F534}"
    const permList = perms.length ? perms.map(permDisplay).join(", ") : "None"
    const truncated = permList.length > 900 ? permList.slice(0, 900) + " \u2026" : permList

    const e = embed(
      "Custom Role Permission Panel",
      "Select a custom role to manage its owner privileges.\nShowing 1 config (global).\nPrivileges apply to the role owner only \u2014 not to members the role was shared with.",
      { color: COLOR },
    )
    e.setFooter("Global config applies to all user-created custom roles. Does not touch server roles.")

    const { ButtonBuilder, ButtonStyle, ActionRowBuilder } = require("discord.js")
    const openBtn = new ButtonBuilder().setCustomId("panel:open").setLabel("Open Global Config").setStyle(ButtonStyle.Primary)

    const rows = [new ActionRowBuilder().addComponents(openBtn)]

    await channelSend(message.channel,{ embeds: [e.toEmbed()], components: rows }, { allowedMentions: NO_MENTIONS })

    ;(this.bot as any)._permPanelOpenHandler = async (interaction: any) => {
      if (interaction.customId !== "panel:open") return
      const view = new PermFormView(this.bot, interaction.guild)
      await view.refresh(interaction)
    }
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new PermPanel(bot)
  cog.setup()
}
