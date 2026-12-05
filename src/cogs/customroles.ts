import { Events, Guild, User, TextChannel, CategoryChannel, PermissionOverwrites, Role, Interaction, Attachment, GuildMember, Message, PartialGuildMember } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { DatabaseRow } from "../database"
import { embed, COLOR, DANGER, SUCCESS, WARNING, NO_MENTIONS, V2Card, formatTs } from "../utils"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

async function replyOrSend(dest: Message | Interaction, embeds: any[], allowedMentions?: any): Promise<void> {
  if (dest instanceof Message) {
    if ("send" in dest.channel) {
      await dest.channel.send({ embeds, allowedMentions })
    } else {
      await dest.reply({ embeds, allowedMentions })
    }
  } else if ("reply" in dest) {
    await dest.reply({ embeds, allowedMentions })
  }
}

export const ALT_LINK_WINDOW = 3 * 86400

export const COLOR_PRESETS: Array<[string, string]> = [
  ["Red", "#FF0000"], ["Blue", "#0000FF"], ["Green", "#00AA00"], ["Yellow", "#FFD700"], ["Purple", "#800080"],
  ["Pink", "#FF69B4"], ["Orange", "#FFA500"], ["Teal", "#008080"], ["Black", "#2C2F33"], ["White", "#FFFFFF"],
  ["Gold", "#B8860B"], ["Lavender", "#E6E6FA"], ["Mint", "#98FF98"], ["Peach", "#FFDAB9"], ["Navy", "#000080"],
  ["Crimson", "#DC143C"], ["Lime", "#32CD32"], ["Magenta", "#FF00FF"], ["Cyan", "#00FFFF"], ["Silver", "#C0C0C0"],
]

export const ICON_MAX_BYTES = 256 * 1024
export const ICON_TYPES = new Set(["image/png", "image/jpeg", "image/jpg"])
export const ICON_EXTS: ReadonlyArray<string> = [".png", ".jpg", ".jpeg"]

export function guildHasGradients(guild: Guild): boolean {
  return Boolean(guild.features?.includes("ENHANCED_ROLE_COLORS"))
}

export function guildHasRoleIcons(guild: Guild): boolean {
  return Boolean(guild.features?.includes("ROLE_ICONS"))
}

export const GRADIENT_BOOST_NOTE = "Gradients need more server boosts (enhanced role colours), so I used the first colour only."

export function parseHexColour(raw: string | null): number | null {
  if (!raw) return null
  const hex = raw.replace(/^#/, "")
  if (!/^[0-9A-Fa-f]{6}$/.test(hex)) return null
  return parseInt(hex, 16)
}

export function formatColourPair(primary: number | null, secondary: number | null): string {
  const p = primary !== null ? `#${primary.toString(16).padStart(6, "0")}` : "—"
  if (secondary !== null) return `${p} + #${secondary.toString(16).padStart(6, "0")}`
  return p
}

export function colourHex(c: number): string {
  return `#${c.toString(16).padStart(6, "0")}`
}

export function colourHexOptional(raw: number | null): string | null {
  if (!raw) return null
  return `#${raw.toString(16).padStart(6, "0")}`
}

export function roleColourSnapshot(role: Role | null, row: DatabaseRow): [string, number | null, number | null] {
  const name = role ? role.name : `deleted (${row.role_id})`
  const primary = role ? role.color : null
  let secondary: number | null = null
  if (row.secondary_colour !== null) secondary = row.secondary_colour
  return [name, primary, secondary]
}

export function describeRemovedRole(name: string, primary: number | null, secondary: number | null, holderId: number | null): string {
  const lines: string[] = []
  lines.push(`**Role:** ${name}`)
  if (primary !== null) lines.push(`**Colour:** ${formatColourPair(primary, secondary)}`)
  else lines.push("**Colour:** —")
  if (holderId !== null) lines.push(`**Also removed from:** <@${holderId}> (they were holding it through .role give)`)
  return lines.join("\n")
}

export async function createColouredRole(guild: Guild, opts: { name: string; primary: number; secondary: number | null; reason: string }): Promise<[Role, boolean]> {
  const kwargs: any = {
    name: opts.name,
    color: opts.primary,
    permissions: [],
    mentionable: false,
    hoist: false,
    reason: opts.reason,
  }
  const role = await guild.roles.create(kwargs)
  return [role, false]
}

export async function editRoleColours(role: Role, opts: { primary: number; secondary: number | null; reason: string }): Promise<boolean> {
  try {
    await role.edit({ color: opts.primary, reason: opts.reason })
  } catch {
    await role.edit({ color: opts.primary, reason: opts.reason })
  }
  return false
}

export function placementPosition(guild: Guild): number | null {
  const me = guild.members.me
  if (!me || !me.roles.highest) return null
  const pos = me.roles.highest.position - 1
  return pos >= 1 ? pos : null
}

export async function placeRole(role: Role): Promise<void> {
  const pos = placementPosition(role.guild)
  if (pos === null) return
  try {
    await role.edit({ position: pos, reason: "Place custom role just under the bot's highest role" })
  } catch {}
}

export async function placeSelfRoleLow(role: Role): Promise<void> {
  const me = role.guild.members.me
  if (!me || !me.roles.highest) return
  try {
    await role.edit({ position: 1, reason: "Place self-role near the bottom so custom roles show on top" })
  } catch {}
}

export async function deleteGuildRole(guild: Guild, roleId: number, reason: string): Promise<boolean> {
  const role = guild.roles.cache.get(String(roleId))
  if (!role) return false
  try {
    await role.delete(reason)
    return true
  } catch {
    return false
  }
}

export async function removeRoleFromAllMembers(bot: SocializeBot, guild: Guild, roleId: number, reason: string): Promise<void> {
  const role = guild.roles.cache.get(String(roleId))
  if (!role) return
  for (const member of guild.members.cache.values()) {
    if (member.roles.cache.has(String(roleId))) {
      try { await member.roles.remove(role, reason) } catch {}
    }
  }
}

export async function removeStoredCustomRole(bot: SocializeBot, guild: Guild, userId: number, reason: string): Promise<Role | number | null> {
  const row = await bot.db.deleteCustomRole(Number(guild.id), userId)
  if (!row) return null
  const roleId = Number(row.role_id)
  const role = guild.roles.cache.get(String(roleId))
  await removeRoleFromAllMembers(bot, guild, roleId, reason)
  await deleteGuildRole(guild, roleId, reason)
  return role ?? roleId ?? null
}

export async function restrictUser(bot: SocializeBot, guild: Guild, userId: number, opts: { reason?: string | null; by?: number | null; deleteRole?: boolean }): Promise<any> {
  let removed: any = null
  if (opts.deleteRole !== false) {
    removed = await removeStoredCustomRole(bot, guild, userId, opts.reason ?? "Custom role restriction")
  }
  await bot.db.restrictCustomRoleUser(Number(guild.id), userId, opts.reason ?? null, opts.by ?? null)
  return removed
}

export function holderIdOf(row: any): number {
  const raw = row.holder_id ?? row.user_id
  return Number(raw)
}

export function givenCustomRolesHeld(memberRoleIds: Set<number>, rows: any[], memberId: number): any[] {
  const found: Array<{ role_id: number | string; user_id: number | string }> = []
  const held = new Set(memberRoleIds)
  for (const row of rows) {
    if (Number(row.user_id) === memberId) continue
    if (!held.has(Number(row.role_id))) continue
    found.push(row)
  }
  return found
}

export async function memberOwnsOrHolds(db: SocializeBot["db"], guildId: number, userId: number): Promise<DatabaseRow | null> {
  const owned = await db.getCustomRole(guildId, userId)
  if (owned) return owned
  return await db.getCustomRoleHeld(guildId, userId)
}

export async function transferCustomRole(bot: SocializeBot, guild: Guild, row: DatabaseRow, toMember: GuildMember | null, reason: string): Promise<string | null> {
  const role = guild.roles.cache.get(String(Number(row.role_id)))
  if (!role) return "That custom role no longer exists."
  const current = guild.members.cache.get(String(holderIdOf(row)))
  if (current && current.roles.cache.has(role.id)) {
    try { await current.roles.remove(role, reason) } catch { return "I couldn't remove the role from the current holder." }
  }
  if (toMember && !(toMember instanceof Role)) {
    const member = toMember as GuildMember
    try { await member.roles.add(role, reason) } catch { return "I couldn't give the role to that member." }
    await bot.db.setCustomRoleHolder(Number(guild.id), Number(row.user_id), Number(member.id))
  } else {
    await bot.db.setCustomRoleHolder(Number(guild.id), Number(row.user_id), Number(row.user_id))
  }
  try {
    const settings = await bot.db.getCustomRoleSettings(Number(guild.id))
    await placeRole(role)
  } catch {}
  return null
}

export async function findLinkedUserIds(bot: SocializeBot, guild: Guild, user: User): Promise<Set<number>> {
  const linked = new Set<number>()
  const created = user.createdAt.getTime() / 1000
  const rows = await bot.db.altFlagCreatedTimes(Number(guild.id))
  for (const row of rows) {
    const uid = Number(row.user_id)
    if (uid === Number(user.id)) continue
    const other = row.account_created_at
    if (other !== null && Math.abs(Number(other) - created) <= ALT_LINK_WINDOW) linked.add(uid)
  }
  for (const row of await bot.db.listCustomRoles(Number(guild.id))) {
    const uids = new Set([Number(row.user_id)])
    if (row.holder_id) uids.add(Number(row.holder_id))
    for (const uid of uids) {
      if (uid === Number(user.id) || linked.has(uid)) continue
      const member = guild.members.cache.get(String(uid))
      const other = member?.user.createdAt.getTime() ?? 0
      if (other !== null && Math.abs(other - created) <= ALT_LINK_WINDOW) linked.add(uid)
    }
  }
  return linked
}

export async function enforceCustomRolesOnAltFlag(bot: SocializeBot, member: GuildMember): Promise<void> {
  if (member.user.bot) return
  if (await bot.db.isAltWhitelisted(Number(member.guild.id), Number(member.id))) return
  const linked = await findLinkedUserIds(bot, member.guild, member.user)
  if (!linked.size) return
  const group = new Set([member.id, ...linked])
  for (const uid of group) {
    const held = await bot.db.getCustomRoleHeld(Number(member.guild.id), Number(uid))
    if (!held) continue
    if (Number(held.user_id) === uid) continue
    const owner = member.guild.members.cache.get(String(Number(held.user_id))) ?? null
    await transferCustomRole(bot, member.guild, held, owner, "Returned because linked alt accounts cannot share a custom role")
  }
  const owners: Array<[number, number]> = []
  for (const uid of group) {
    const row = await bot.db.getCustomRole(Number(member.guild.id), Number(uid))
    if (row) owners.push([Number(uid), Number(row.created_at ?? 0)])
  }
  if (owners.length < 2) return
  owners.sort((a, b) => b[1] - a[1] || (a[0] === Number(member.id) ? -1 : 1))
  const targetId = owners[0][0]
  const reason = "Alt detection linked two accounts that both had a custom role"
  await restrictUser(bot, member.guild, targetId, { reason, by: null, deleteRole: true })
  const others = [...owners.filter(([uid]) => uid !== targetId).map(([uid]) => `<@${uid}>`)].join(", ")
  const logId = await bot.db.getFeatureChannel(Number(member.guild.id), "alts")
  const logChannel = logId ? member.guild.channels.cache.get(String(logId)) as TextChannel | undefined : undefined
  if (logChannel) {
    await logChannel.send({ embeds: [embed("Custom role removed (alt link)", `<@${targetId}> was restricted and their custom role was deleted because they were linked to ${others || "another account"} that also has a custom role.\n**Reason:** ${reason}`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
  }
}

export async function refuseIfFlaggedAlt(bot: SocializeBot, member: GuildMember): Promise<string | null> {
  if (await bot.db.isAltWhitelisted(Number(member.guild.id), Number(member.id))) return null
  if (!(await bot.db.hasAltFlag(Number(member.guild.id), Number(member.id)))) return null
  const linked = await findLinkedUserIds(bot, member.guild, member.user)
  for (const uid of linked) {
    if (await bot.db.getCustomRole(Number(member.guild.id), uid)) {
      const reason = "Flagged as an alt of a member who already has a custom role"
      await restrictUser(bot, member.guild, Number(member.id), { reason, by: null, deleteRole: true })
      const logId = await bot.db.getFeatureChannel(Number(member.guild.id), "alts")
      const logChannel = logId ? member.guild.channels.cache.get(String(logId)) as TextChannel | undefined : undefined
      if (logChannel) {
        await logChannel.send({ embeds: [embed("Custom role blocked (alt)", `<@${member.id}> (\`${member.id}\`) tried to create a custom role but is linked to <@${uid}>, who already has one. They have been restricted.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
      }
      return "You can't create a custom role because this account is linked to someone who already has one. You've been restricted from this feature."
    }
  }
  return null
}

export async function readRoleIcon(attachment: Attachment): Promise<[Buffer | null, string | null]> {
  const name = (attachment.name || "").toLowerCase()
  const ctype = (attachment.contentType || "").split(";")[0].trim().toLowerCase()
  if (!ICON_TYPES.has(ctype) && !ICON_EXTS.some((e) => name.endsWith(e))) return [null, "The role icon must be a PNG or JPG file."]
  if (attachment.size && attachment.size > ICON_MAX_BYTES) return [null, "The role icon must be 256 KB or smaller."]
  const data = Buffer.from([])
  if (data.byteLength > ICON_MAX_BYTES) return [null, "The role icon must be 256 KB or smaller."]
  return [Buffer.from(data), null]
}

export function visibleProfileRoles(member: GuildMember, customRoleId: number | null, hidden: Set<number>): Role[] {
  const roles = member.roles.cache.filter((r) => r.name !== "@everyone" && !hidden.has(Number(r.id)))
  const custom = customRoleId ? roles.find((r) => r.id === String(customRoleId)) : null
  const rest = [...roles.values()].filter((r) => custom === null || r.id !== custom!.id)
  rest.sort((a, b) => b.position - a.position)
  return custom ? [custom, ...rest] : rest
}

interface RoleColorPickerOptions {
  defaultName?: string
  defaultColour1?: string | null
  defaultColour2?: string | null
}

export class RoleColorPickerView {
  cog: CustomRoles
  selectedColour1: string | null = null
  selectedColour2: string | null = null

  constructor(cog: CustomRoles, opts?: RoleColorPickerOptions) {
    this.cog = cog
    this.selectedColour1 = opts?.defaultColour1 ?? null
    this.selectedColour2 = opts?.defaultColour2 ?? null
  }

  toComponents(): Array<{ type: number; components: Array<{ type: number; custom_id: string; placeholder?: string; min_values?: number; max_values?: number; options: Array<{ label: string; value: string; description?: string }> } | { type: number; custom_id: string; label: string; style: string }> }> {
    const colour1Options = COLOR_PRESETS.map(([name, hex]) => ({ label: name, value: hex, description: hex }))
    colour1Options.push({ label: "Custom hex", value: "__custom__", description: "Type your own hex in the next step" })
    const colour2Options = [{ label: "None", value: "#NONE", description: "No second colour" }]
    colour2Options.push(...COLOR_PRESETS.map(([name, hex]) => ({ label: name, value: hex, description: hex })))
    colour2Options.push({ label: "Custom hex", value: "__custom__", description: "Type your own hex in the next step" })
    return [
      {
        type: 1,
        components: [
          {
            type: 3,
            custom_id: "rp:colour1",
            placeholder: "Pick colour 1",
            min_values: 1,
            max_values: 1,
            options: colour1Options,
          },
        ],
      },
      {
        type: 1,
        components: [
          {
            type: 3,
            custom_id: "rp:colour2",
            placeholder: "Pick colour 2 (optional)",
            min_values: 1,
            max_values: 1,
            options: colour2Options,
          },
        ],
      },
      {
        type: 1,
        components: [
          {
            type: 2,
            custom_id: "rp:create",
            label: "Create Role",
            style: "Primary",
          },
        ],
      },
    ]
  }
}

interface HideRolesOptions {
  cog: CustomRoles
  member: GuildMember
  roles: Role[]
  hidden: Set<number>
}

export class HideRolesView {
  cog: CustomRoles
  member: GuildMember
  hidden: Set<number>

  constructor(opts: HideRolesOptions) {
    this.cog = opts.cog
    this.member = opts.member
    this.hidden = opts.hidden
  }

  toComponents(): Array<{ type: number; components: Array<{ type: number; custom_id: string; placeholder?: string; min_values?: number; max_values?: number; options: Array<{ label: string; value: string; default?: boolean; description?: string }> }> }> {
    const options = [...this.member.roles.cache.values()]
      .filter((r) => r.name !== "@everyone")
      .slice(0, 25)
      .map((r) => ({ label: r.name.slice(0, 100), value: r.id, default: this.hidden.has(Number(r.id)), description: this.hidden.has(Number(r.id)) ? "Hidden from profile" : "Shown on profile" }))
    return [
      {
        type: 1,
        components: [
          {
            type: 3,
            custom_id: "rp:hide",
            placeholder: "Select roles to hide from your profile",
            min_values: 0,
            max_values: options.length,
            options,
          },
        ],
      },
    ]
  }
}

interface RemoveGivenRolesOptions {
  cog: CustomRoles
  member: GuildMember
  items: Array<[RowType, Role]>
}

type RowType = DatabaseRow

export class RemoveGivenRolesView {
  cog: CustomRoles
  member: GuildMember
  items: Map<number, RowType> = new Map()

  constructor(opts: RemoveGivenRolesOptions) {
    this.cog = opts.cog
    this.member = opts.member
    for (const [row, role] of opts.items) this.items.set(Number(role.id), row)
  }

  toComponents(): Array<{ type: number; components: Array<{ type: number; custom_id: string; placeholder?: string; min_values?: number; max_values?: number; options: Array<{ label: string; value: string; description?: string }> }> }> {
    const options = [...this.items.entries()].slice(0, 25).map(([roleId, row]) => {
      const role = this.member.guild.roles.cache.get(String(roleId))
      const ownerId = Number(row.user_id)
      return { label: role?.name ?? `Role ${roleId}`, value: String(roleId), description: `Owned by ${ownerId}`.slice(0, 100) }
    })
    return [
      {
        type: 1,
        components: [
          {
            type: 3,
            custom_id: "rp:drop",
            placeholder: "Select custom roles to remove from yourself",
            min_values: 1,
            max_values: options.length,
            options,
          },
        ],
      },
    ]
  }
}

export async function dropGivenCustomRole(bot: SocializeBot, guild: Guild, member: GuildMember, row: RowType): Promise<string | null> {
  const ownerId = Number(row.user_id)
  if (ownerId === Number(member.id)) return "That's your own custom role."
  const role = guild.roles.cache.get(String(Number(row.role_id)))
  if (!role) return "That custom role no longer exists."
  if (!member.roles.cache.has(role.id)) return "You don't have that role."
  const stored = await bot.db.getCustomRoleByRoleId(Number(guild.id), Number(role.id))
  if (!stored || Number(stored.user_id) === Number(member.id)) return "That isn't a custom role someone else gave you."
  const me = guild.members.me
  if (me && me.roles.highest.position <= role.position) return "My highest role is too low to remove that custom role."
  if (holderIdOf(stored) === Number(member.id)) {
    const owner = guild.members.cache.get(String(ownerId))
    return await transferCustomRole(bot, guild, stored, owner ? (owner as GuildMember) : null, `Dropped with .roleremoveme by ${member.user.username}`)
  }
  try {
    await member.roles.remove(role, `Dropped with .roleremoveme by ${member.user.username}`)
  } catch {
    return "I couldn't remove that role."
  }
  return null
}

export class CustomRoles extends BaseCog {
  setup(): void {
    this.bot.on(Events.GuildCreate, async (guild: Guild) => {
      try {
        const settings = await this.bot.db.getCustomRoleSettings(Number(guild.id))
        for (const row of await this.bot.db.listCustomRoles(Number(guild.id))) {
          const role = guild.roles.cache.get(String(Number(row.role_id)))
          if (role) await placeRole(role)
        }
        for (const row of await this.bot.db.selfRoles(Number(guild.id))) {
          const role = guild.roles.cache.get(String(Number(row.role_id)))
          if (role) { try { await role.edit({ position: 1, reason: "Place self-role near the bottom so custom roles show on top" }) } catch {} }
        }
      } catch {}
    })

    this.bot.on(Events.InteractionCreate, async (interaction: Interaction) => {
      if (!interaction.isButton() && !interaction.isStringSelectMenu()) return
      const cid = interaction.customId || ""
      if (!cid.startsWith("rp:")) return
      if (cid === "rp:create") {
        await interaction.deferReply({ ephemeral: true })
        await interaction.followUp({ embeds: [embed("Customize Role", "Pick colours for your custom role, then enter the name in the next step.", { color: COLOR }).toLayout()], components: new RoleColorPickerView(this).toComponents(), allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      if (cid === "rp:hide") {
        if (!interaction.isStringSelectMenu()) return
        await interaction.deferReply({ ephemeral: true })
        const values = interaction.values || []
        const hidden = new Set(values.map(Number))
        await this.bot.db.setProfileHiddenRoles(Number(interaction.guild!.id), Number(interaction.user.id), [...hidden])
        const hiddenMentions = [...(interaction.member as GuildMember).roles.cache.values()].filter((r) => hidden.has(Number(r.id))).map((r) => r.toString())
        const body = "Those roles will stay hidden from `.profile` in this server. Discord itself still shows them." + (hiddenMentions.length ? "\n**Hidden:** " + hiddenMentions.slice(0, 20).join(" ") : "")
        await interaction.followUp({ embeds: [embed("Profile roles updated", body, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      if (cid === "rp:drop") {
        if (!interaction.isStringSelectMenu()) return
        await interaction.deferReply({ ephemeral: true })
        const values = interaction.values || []
        const member = (interaction.guild?.members.cache.get(interaction.user.id) as GuildMember) || (interaction.member as GuildMember)
        const rows = await this.bot.db.listCustomRoles(Number(interaction.guild!.id))
        const allowed: Record<number, RowType> = {}
        for (const row of givenCustomRolesHeld(new Set([...member.roles.cache.keys()].map(Number)), rows, Number(member.id))) allowed[Number(row.role_id)] = row
        const removed: string[] = []
        const errors: string[] = []
        for (const roleId of values) {
          const row = allowed[Number(roleId)]
          if (!row) { errors.push(`\`${roleId}\` isn't a custom role someone else gave you.`); continue }
          const err = await dropGivenCustomRole(this.bot, interaction.guild!, member, row)
          const role = interaction.guild!.roles.cache.get(String(roleId))
          const name = role ? role.toString() : `\`${roleId}\``
          if (err) errors.push(`${name}: ${err}`)
          else removed.push(name)
        }
        const parts: string[] = []
        if (removed.length) parts.push("Removed: " + removed.join(" "))
        if (errors.length) parts.push(errors.join("\n"))
        const title = removed.length ? "Custom roles removed" : "Couldn't remove those roles"
        const color = removed.length && !errors.length ? SUCCESS : removed.length ? WARNING : DANGER
        await interaction.editReply({ embeds: [embed(title, parts.join("\n") || "Nothing was removed.", { color }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
    })

    this.bot.on(Events.InteractionCreate, async (interaction: Interaction) => {
      if (!interaction.isModalSubmit()) return
      if (!interaction.customId || !interaction.customId.startsWith("rp:modal")) return
      await interaction.deferReply({ ephemeral: true })
      const name = interaction.fields?.getTextInputValue("rp:name") || ""
      const colour = interaction.fields?.getTextInputValue("rp:colour1") || ""
      const colour2 = interaction.fields?.getTextInputValue("rp:colour2") || ""
      await this.completeCreate(interaction, { name, colour: colour || undefined, colour2: colour2 || undefined || null })
    })

    this.bot.on(Events.MessageCreate, async (message: Message) => {
      if (!message.content.startsWith(".role")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[0]
      if (sub === "create") {
        await this.roleCreate(message)
      } else if (sub === "name") {
        await this.roleName(message)
      } else if (sub === "colour" || sub === "color") {
        await this.roleColour(message)
      } else if (sub === "gradient") {
        await this.roleGradient(message)
      } else if (sub === "delete") {
        await this.roleDelete(message)
      } else if (sub === "info") {
        await this.roleInfo(message)
      } else if (sub === "give") {
        await this.roleGive(message)
      } else if (sub === "take") {
        await this.roleTake(message)
      } else if (sub === "add") {
        await this.roleAdd(message)
      } else if (sub === "purge") {
        await this.rolePurge(message)
      } else if (sub === "remove") {
        await this.roleRemove(message)
      } else if (sub === "toggle") {
        await this.roleToggle(message)
      } else if (sub === "minlevel") {
        await this.roleMinlevel(message)
      } else if (sub === "restrict") {
        await this.roleRestrict(message)
      } else if (sub === "unrestrict") {
        await this.roleUnrestrict(message)
      } else if (sub === "manage") {
        await this.roleManage(message)
      } else if (sub === "list") {
        await this.roleList(message)
      } else {
        await channelSend(message.channel,{ embeds: [embed("Role commands", "• `.role create <name> [#hex1] [#hex2]` — make your custom role\n• `.role name` / `.role colour` / `.role gradient` / `.role delete` / `.role info`\n• `.role give @user @role` / `.role take @user`\n• `.roleremoveme` — drop a custom role someone else gave you\n• `.role add @user @role` / `.role remove @user [@role]` — (manage roles)\n• `.role toggle on|off` / `.role minlevel <n>` — (manage roles)\n• `.role restrict @user [reason]` / `.role unrestrict @user`\n• `.role manage` — hide roles from your `.profile`\n• `.role list [page]` — show custom roles", { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
      }
    })

    this.bot.on(Events.MessageCreate, async (message: Message) => {
      if (!message.content.startsWith(".roleremoveme")) return
      if (!message.guild || !message.member) return
      const rows = await this.bot.db.listCustomRoles(Number(message.guild.id))
      const heldRows = givenCustomRolesHeld(new Set([...message.member.roles.cache.keys()].map(Number)), rows, Number(message.member.id))
      const items: Array<[RowType, Role]> = []
      for (const row of heldRows) {
        const role = message.guild.roles.cache.get(String(Number(row.role_id)))
        if (role) items.push([row, role])
      }
      if (!items.length) {
        await channelSend(message.channel,{ embeds: [embed("No given custom roles", "You don't have any custom roles that someone else gave you. This command can't remove your own custom role or server roles.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      await channelSend(message.channel,{ embeds: [embed("Remove given custom roles", "Select any custom roles other members gave you that you want to remove from yourself.\nServer and staff roles can't be removed this way.", { color: COLOR }).toLayout()], components: new RemoveGivenRolesView({ cog: this, member: message.member, items }).toComponents(), allowedMentions: NO_MENTIONS, ephemeral: true })
    })

    this.bot.on(Events.GuildMemberRemove, async (member: GuildMember | PartialGuildMember) => {
      if (member.user.bot) return
      const owned = await this.bot.db.getCustomRole(Number(member.guild.id), Number(member.id))
      if (owned) {
        await removeStoredCustomRole(this.bot, member.guild, Number(member.id), `Custom role owner left (${member.id})`)
        return
      }
      const held = await this.bot.db.getCustomRoleHeld(Number(member.guild.id), Number(member.id))
      if (!held || Number(held.user_id) === Number(member.id)) return
    const owner = member.guild.members.cache.get(String(Number(held.user_id))) ?? null
      await transferCustomRole(this.bot, member.guild, held, owner, `Holder left (${member.id}); returned to owner`)
    })

    this.bot.on(Events.GuildRoleDelete, async (role: Role) => {
      await this.bot.db.deleteCustomRoleByRoleId(Number(role.guild.id), Number(role.id))
    })
  }

  async roleCreate(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const args = message.content.slice(".role create".length).trim()
    const modeMatch = args.match(/^(gradient|single)\s+(.+)$/)
    let mode: "normal" | "gradient" | "single" = "normal"
    let roleName = ""
    let primaryRaw: string | null = null
    let secondaryRaw: string | null = null
    if (modeMatch) {
      mode = modeMatch[1] as "gradient" | "single"
      const rest = modeMatch[2]
      const hexMatch = rest.match(/^#([0-9A-Fa-f]{6})(?:\s+#([0-9A-Fa-f]{6}))?(?:\s+(.*))?$/)
      if (hexMatch) {
        primaryRaw = "#" + hexMatch[1]
        secondaryRaw = hexMatch[2] ? "#" + hexMatch[2] : null
        roleName = hexMatch[3] || ""
      }
    } else {
      const parts = args.split(/\s+/)
      if (parts.length >= 2 && /^#[0-9A-Fa-f]{6}$/i.test(parts[0])) {
        mode = "gradient"
        primaryRaw = parts[0]
        secondaryRaw = parts.length >= 3 && /^#[0-9A-Fa-f]{6}$/i.test(parts[1]) ? parts[1] : null
        roleName = parts.slice(secondaryRaw ? 2 : 1).join(" ")
      } else {
        roleName = args
        if (parts.length >= 1 && /^#[0-9A-Fa-f]{6}$/i.test(parts[0])) {
          primaryRaw = parts[0]
          roleName = parts.slice(1).join(" ")
        }
      }
    }

    const blocked = await this.creationBlockReason(message.guild, message.member)
    if (blocked) {
      await channelSend(message.channel,{ embeds: [embed("Can't create a custom role", blocked, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }

    if (mode === "gradient" || mode === "single") {
      const existingRow = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
      if (existingRow) {
        const existingRole = message.guild.roles.cache.get(String(Number(existingRow.role_id)))
        if (existingRole) {
          await this.applyCreateColours(message, existingRole, primaryRaw ?? undefined, secondaryRaw ?? undefined, mode)
          return
        } else {
          await this.bot.db.deleteCustomRole(Number(message.guild.id), Number(message.author.id))
        }
      }
      if (!roleName) {
        await channelSend(message.channel,{ embeds: [embed("Customize Role", "Pick colours for your custom role, then enter the name in the next step.", { color: COLOR }).toLayout()], components: new RoleColorPickerView(this, { defaultName: "", defaultColour1: primaryRaw, defaultColour2: mode === "gradient" ? secondaryRaw : null }).toComponents(), allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      await this.completeCreate(message, { name: roleName, colour: primaryRaw ?? undefined, colour2: secondaryRaw ?? undefined })
      return
    }

    const wantsForm = !primaryRaw
    if (wantsForm) {
      await channelSend(message.channel,{ embeds: [embed("Customize Role", "Pick colours for your custom role, then enter the name in the next step.", { color: COLOR }).toLayout()], components: new RoleColorPickerView(this, { defaultName: roleName }).toComponents(), allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (!roleName) {
      await channelSend(message.channel,{ embeds: [embed("Missing name", "Give the role a name, or run `.role create` with no arguments to open the Customize Role form.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await this.completeCreate(message, { name: roleName, colour: primaryRaw ?? undefined, colour2: secondaryRaw ?? undefined })
  }

  async applyCreateColours(message: Message, role: Role, primaryRaw: string | undefined, secondaryRaw: string | undefined, mode: string): Promise<void> {
    if (!message.guild || !message.member) return
    let primary = primaryRaw ? parseHexColour(primaryRaw) : null
    if (primaryRaw && primary === null) {
      await channelSend(message.channel,{ embeds: [embed("Invalid colour", "Use a 6-digit hex colour such as `#ff0000`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    let secondary: number | null = null
    if (mode === "gradient" && secondaryRaw) {
      secondary = parseHexColour(secondaryRaw)
      if (secondary === null) {
        await channelSend(message.channel,{ embeds: [embed("Invalid colour", "The second colour must also be a 6-digit hex, such as `#0000ff`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
      }
    }
    if (primary === null) primary = 0
    try {
      const used = await editRoleColours(role, { primary, secondary, reason: `Colour changed by ${message.author.username} via .role create` })
      if (mode === "gradient" && secondary !== null && !used) {
        await this.bot.db.setCustomRoleSecondary(Number(message.guild.id), Number(message.author.id), null)
        await channelSend(message.channel,{ embeds: [embed("Gradient not available", `${role.toString()} is now \`${colourHex(primary)}\`. ${GRADIENT_BOOST_NOTE}`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      await this.bot.db.setCustomRoleSecondary(Number(message.guild.id), Number(message.author.id), used && secondary !== null ? secondary : null)
      if (mode === "gradient" && secondary !== null) {
        await channelSend(message.channel,{ embeds: [embed("Gradient updated", `${role.toString()} is now ${formatColourPair(primary, secondary)}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
      } else {
        await channelSend(message.channel,{ embeds: [embed("Colour updated", `${role.toString()} is now \`${colourHex(primary)}\`.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
      }
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't change that colour", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
    }
  }

  async creationBlockReason(guild: Guild, member: GuildMember): Promise<string | null> {
    const settings = await this.bot.db.getCustomRoleSettings(Number(guild.id))
    if (!Number(settings.enabled || 0)) return "Staff can turn this on with `.role toggle on`."
    if (await this.bot.db.isCustomRoleRestricted(Number(guild.id), Number(member.id))) return "You can't create a custom role in this server."
    const existing = await this.bot.db.getCustomRole(Number(guild.id), Number(member.id))
    if (existing) {
      const role = guild.roles.cache.get(String(Number(existing.role_id)))
      const mention = role ? role.toString() : "your custom role"
      return `You already have ${mention}. Use .role name, .role colour or .role gradient to edit it, or .role delete to remove it.`
    }
    const held = await this.bot.db.getCustomRoleHeld(Number(guild.id), Number(member.id))
    if (held && held.user_id !== member.id) return "You're already holding someone else's custom role. They can take it back with .role take, or wait until you no longer hold one."
    const globalSettings = await this.bot.db.getCustomRoleGlobalSettings(Number(guild.id))
    const globalMinLevel = Number(globalSettings?.min_level || 0)
    let level = 0
    const memberRow = await this.bot.db.getMember(Number(guild.id), Number(member.id))
    if (memberRow) level = this.levelFromXp(Number(memberRow.xp))
    if (level < globalMinLevel) return `The minimum level to create a custom role is level ${globalMinLevel}. You're level ${level}.`
    const blocked = await refuseIfFlaggedAlt(this.bot, member)
    if (blocked) return blocked
    const me = guild.members.me
    if (!me || !me.roles.highest || me.roles.highest.position <= 1) return "My highest role is too low to create a custom role. Move me up in the role list."
    return null
  }

  levelFromXp(xp: number): number {
    let level = 0
    while (xp >= 5 * (level ** 2) + 50 * level + 100) {
      level++
    }
    return level
  }

  async completeCreate(dest: Message | Interaction, opts: { name: string; colour?: string | null; colour2?: string | null }): Promise<void> {
    const guild = dest.guild
    if (!guild) return
    const author = dest instanceof Message ? dest.author : dest.user
    const member = guild.members.cache.get(author.id) ?? (author as unknown as GuildMember)
    if (!member) return
    const blocked = await this.creationBlockReason(guild, member)
      if (blocked) {
        await replyOrSend(dest, [embed("Can't create a custom role", blocked, { color: DANGER }).toLayout()], NO_MENTIONS)
        return
      }
    if (opts.name.length < 1 || opts.name.length > 32) {
        await replyOrSend(dest, [embed("Invalid name", "Name must be 1-32 characters.", { color: DANGER }).toLayout()], NO_MENTIONS)
      return
    }
    let primary: number | null = null
    if (opts.colour) {
      primary = parseHexColour(opts.colour)
        await replyOrSend(dest, [embed("Invalid colour", "Use a 6-digit hex colour such as `#ff0000`.", { color: DANGER }).toLayout()], NO_MENTIONS)
      return
    }
    let secondary: number | null = null
    if (opts.colour2) {
      secondary = parseHexColour(opts.colour2)
        await replyOrSend(dest, [embed("Invalid colour", "The second colour must also be a 6-digit hex, such as `#0000ff`.", { color: DANGER }).toLayout()], NO_MENTIONS)
      return
    }
    if (primary === null) primary = 0
    const settings = await this.bot.db.getCustomRoleSettings(Number(guild.id))
    let role: Role
    try {
      const [r, usedGradient] = await createColouredRole(guild, { name: opts.name.trim(), primary, secondary, reason: `Custom role created by ${author.username} (${author.id})` })
      role = r
    } catch {
        await replyOrSend(dest, [embed("Couldn't create that role", "Discord rejected the role. Try a different name, or check my Manage Roles permission.", { color: DANGER }).toLayout()], NO_MENTIONS)
        return
      }
    await placeRole(role)
    try {
      await member.roles.add(role, "Assign custom role to creator")
    } catch {
      await deleteGuildRole(guild, Number(role.id), "Failed to assign custom role")
      await replyOrSend(dest, [embed("Couldn't assign the role", "I created the role but couldn't give it to you, so I deleted it. Check the role order and my permissions.", { color: DANGER }).toLayout()], NO_MENTIONS)
      return
    }
    await this.bot.db.addCustomRole(Number(guild.id), Number(author.id), Number(role.id), secondary)
    let detail = `You now have ${role.toString()}`
    if (primary && primary !== 0) detail += ` in \`${colourHex(primary)}\``
    detail += ". This is the only custom role you can have."
    let cardColor = SUCCESS
    if (secondary !== null) {
      const used = true
      if (!used) {
        await this.bot.db.setCustomRoleSecondary(Number(guild.id), Number(author.id), null)
        detail = `You now have ${role.toString()} in \`${colourHex(primary)}\`. ${GRADIENT_BOOST_NOTE}`
        cardColor = WARNING
      } else {
        detail = `You now have ${role.toString()} with a gradient ${formatColourPair(primary, secondary)}. This is the only custom role you can have.`
        cardColor = SUCCESS
      }
    }
    await replyOrSend(dest, [embed("Custom role created", detail, { color: cardColor }).toLayout()], NO_MENTIONS)
  }

  async roleName(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const newName = message.content.slice(".role name".length).trim()
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You don't have a custom role. Create one with `.role create` when you're eligible.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (newName.length < 1 || newName.length > 32) {
      await channelSend(message.channel,{ embeds: [embed("Invalid name", "Name must be 1-32 characters.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const role = message.guild.roles.cache.get(String(Number(row.role_id)))
    if (!role) {
      await this.bot.db.deleteCustomRole(Number(message.guild.id), Number(message.author.id))
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role was deleted, so I cleared it. You can create a new one if you're still allowed to.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      await role.edit({ name: newName.trim(), reason: `Renamed by ${message.author.username}` })
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't rename that role", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await channelSend(message.channel,{ embeds: [embed("Role renamed", `Your custom role is now ${role.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleColour(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const hexColour = message.content.slice(".role colour".length).trim()
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You don't have a custom role. Create one with `.role create` when you're eligible.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const role = message.guild.roles.cache.get(String(Number(row.role_id)))
    if (!role) {
      await this.bot.db.deleteCustomRole(Number(message.guild.id), Number(message.author.id))
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role was deleted, so I cleared it. You can create a new one if you're still allowed to.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const parsed = parseHexColour(hexColour)
    if (parsed === null) {
      await channelSend(message.channel,{ embeds: [embed("Invalid colour", "Use a 6-digit hex colour such as `#ff0000`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      await editRoleColours(role, { primary: parsed, secondary: null, reason: `Colour changed by ${message.author.username}` })
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't change that colour", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await this.bot.db.setCustomRoleSecondary(Number(message.guild.id), Number(message.author.id), null)
    await channelSend(message.channel,{ embeds: [embed("Colour updated", `${role.toString()} is now \`${colourHex(parsed)}\`.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleGradient(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const args = message.content.slice(".role gradient".length).trim().split(/\s+/)
    const hex1 = args[0]
    const hex2 = args[1]
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You don't have a custom role. Create one with `.role create` when you're eligible.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const role = message.guild.roles.cache.get(String(Number(row.role_id)))
    if (!role) {
      await this.bot.db.deleteCustomRole(Number(message.guild.id), Number(message.author.id))
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role was deleted, so I cleared it. You can create a new one if you're still allowed to.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const primary = parseHexColour(hex1)
    const secondary = parseHexColour(hex2)
    if (primary === null || secondary === null) {
      await channelSend(message.channel,{ embeds: [embed("Invalid colour", "Use two 6-digit hex colours, such as `.role gradient #ff0000 #0000ff`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      const used = await editRoleColours(role, { primary, secondary, reason: `Gradient changed by ${message.author.username}` })
      if (!used) {
        await this.bot.db.setCustomRoleSecondary(Number(message.guild.id), Number(message.author.id), null)
        await channelSend(message.channel,{ embeds: [embed("Gradient not available", `${role.toString()} is now \`${colourHex(primary)}\`. ${GRADIENT_BOOST_NOTE}`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
        return
      }
      await this.bot.db.setCustomRoleSecondary(Number(message.guild.id), Number(message.author.id), secondary)
      await channelSend(message.channel,{ embeds: [embed("Gradient updated", `${role.toString()} is now ${formatColourPair(primary, secondary)}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't change that gradient", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
    }
  }

  async roleDelete(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You don't have a custom role to delete.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await removeStoredCustomRole(this.bot, message.guild, Number(message.author.id), `Deleted by owner ${message.author.username}`)
    await channelSend(message.channel,{ embeds: [embed("Custom role deleted", "Your custom role has been removed. You can create a new one later if you're still allowed to.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleInfo(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const target = message.mentions.members?.first() || message.member
    const row = await memberOwnsOrHolds(this.bot.db, Number(message.guild.id), Number(target.id))
    if (!row) {
      const whose = target === message.member ? "You don't" : `${target.toString()} doesn't`
      await channelSend(message.channel,{ embeds: [embed("No custom role", `${whose} have a custom role in this server.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const role = message.guild.roles.cache.get(String(Number(row.role_id)))
    const created = Number(row.created_at || 0)
    const ownerId = Number(row.user_id)
    const heldBy = holderIdOf(row)
    let heldLine = ""
    if (heldBy !== ownerId) heldLine = `\n**Owner:** <@${ownerId}>\n**Held by:** <@${heldBy}>`
    if (role) {
      let secondary: number | null = null
      if (row.secondary_colour !== null) secondary = row.secondary_colour
      await channelSend(message.channel,{ embeds: [embed("Custom role", `**Member:** ${target.toString()}\n**Role:** ${role.toString()}\n**Colour:** ${formatColourPair(role.color, secondary)}\n**Created:** ${formatTs(created)}${heldLine}`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
    } else {
      const stored = colourHexOptional(row.secondary_colour)
      const colourLine = stored ? `**Colour 2:** \`${stored}\`\n` : ""
      await channelSend(message.channel,{ embeds: [embed("Custom role", `**Member:** ${target.toString()}\n**Role:** deleted (\`${row.role_id}\`)\n${colourLine}**Created:** ${formatTs(created)}${heldLine}`, { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
    }
  }

  async roleGive(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const target = message.mentions.members?.first()
    if (!target || target.user.bot) {
      await channelSend(message.channel,{ embeds: [embed("Can't do that", "Bots can't hold a custom role.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (target.id === message.author.id) {
      await channelSend(message.channel,{ embeds: [embed("Can't do that", "You already have your own custom role.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You do not have a custom role to give.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const roleId = Number(row.role_id)
    const role = message.guild.roles.cache.get(String(roleId))
    if (!role) {
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role no longer exists.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (holderIdOf(row) === Number(target.id)) {
      await channelSend(message.channel,{ embeds: [embed("Already given", `${role.toString()} was already given to ${target.toString()}.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const settings = await this.bot.db.getCustomRoleSettings(Number(message.guild.id))
    const staff = message.member.permissions.has("ManageRoles")
    if (!staff && !Number(settings.give_enabled ?? 1)) {
      await channelSend(message.channel,{ embeds: [embed("Giving is off", "Staff have turned off `.role give` in this server.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (await this.bot.db.isCustomRoleRestricted(Number(message.guild.id), Number(message.author.id))) {
      await channelSend(message.channel,{ embeds: [embed("Restricted", "You can't give a custom role while you're restricted.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (await this.bot.db.isCustomRoleRestricted(Number(message.guild.id), Number(target.id))) {
      await channelSend(message.channel,{ embeds: [embed("Restricted", `${target.toString()} is restricted from custom roles, so they can't receive one.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (!staff && await this.bot.db.isCustomRoleGiveBlocked(Number(message.guild.id), Number(message.author.id))) {
      await channelSend(message.channel,{ embeds: [embed("Blocked", "You're blocked from using `.role give`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const linked = await findLinkedUserIds(this.bot, message.guild, target.user)
    for (const uid of linked) {
      if (await this.bot.db.getCustomRole(Number(message.guild.id), uid)) {
        await channelSend(message.channel,{ embeds: [embed("Can't give that", `${target.toString()} is linked to an account that already has a custom role.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
    }
    if ((message.guild.members.me?.roles.highest.position ?? 0) <= role.position) {
      await channelSend(message.channel,{ embeds: [embed("Can't do that", "My highest role is too low to move that custom role.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      await target.roles.add(role, `Given by ${message.author.username}`)
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't give the role", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await channelSend(message.channel,{ embeds: [embed("Custom role given", `${role.toString()} has been given to ${target.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleTake(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const target = message.mentions.members?.first()
    if (!target) return
    const row = await this.bot.db.getCustomRoleHeld(Number(message.guild.id), Number(target.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("Not holding one", `${target.toString()} isn't holding a custom role.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const ownerId = Number(row.user_id)
    const staff = message.member?.permissions.has("ManageRoles") ?? false
    if (!staff && Number(message.author.id) !== ownerId) {
      await channelSend(message.channel,{ embeds: [embed("Not yours", "You can only take back your own custom role.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (holderIdOf(row) === ownerId) {
      await channelSend(message.channel,{ embeds: [embed("Already with the owner", "That custom role is already with its owner.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const owner = message.guild.members.cache.get(String(ownerId))
    if (!owner) {
      await channelSend(message.channel,{ embeds: [embed("Owner left", "The owner of that custom role is no longer in the server. Staff can remove it with `.role remove`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const err = await transferCustomRole(this.bot, message.guild, row, owner, `Taken back by ${message.author.username}`)
    if (err) {
      await channelSend(message.channel,{ embeds: [embed("Couldn't take the role back", err, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const role = message.guild.roles.cache.get(String(Number(row.role_id)))
    const mention = role ? role.toString() : "The custom role"
    await channelSend(message.channel,{ embeds: [embed("Custom role returned", `${mention} is back with ${owner.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleAdd(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    if (!message.member.permissions.has("ManageRoles")) return
    const target = message.mentions.members?.first()
    const role = message.mentions.roles.first()
    if (!target || !role) return
    if (target.roles.cache.has(role.id)) {
      await channelSend(message.channel,{ embeds: [embed("Already has it", `${target.toString()} already has ${role.toString()}.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      await target.roles.add(role, `Added by ${message.author.username}`)
    } catch {}
    await channelSend(message.channel,{ embeds: [embed("Role added", `Gave ${role.toString()} to ${target.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async rolePurge(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const args = message.content.slice(".role purge".length).trim()
    const target = message.mentions.members?.first()
    const staff = message.member.permissions.has("ManageRoles")
    if (!args && !target) {
      const existing = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
      if (!existing) {
        await channelSend(message.channel,{ embeds: [embed("No custom role", "You don't have a custom role to purge. Staff can use `.role purge @member`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      const discordRole = message.guild.roles.cache.get(String(Number(existing.role_id)))
      if (!discordRole) {
        await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role was deleted from the server.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
        return
      }
      const [name, primary, secondary] = roleColourSnapshot(discordRole, existing)
      const holder = holderIdOf(existing)
      const also = holder !== Number(message.author.id) ? holder : null
      await removeStoredCustomRole(this.bot, message.guild, Number(message.author.id), `Purged by owner ${message.author.username}`)
      const body = describeRemovedRole(name, primary, secondary, also)
      const embedCard = embed("Custom role purged", body, { color: SUCCESS })
      await channelSend(message.channel,{ embeds: [embedCard.toLayout()], allowedMentions: NO_MENTIONS })
      return
    }
    if (!staff) {
      await channelSend(message.channel,{ embeds: [embed("Staff only", "To delete your own custom role, use `.role purge` with no one mentioned. Removing someone else's role needs Manage Roles.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (!target) {
      await channelSend(message.channel,{ embeds: [embed("Who?", "Mention a member, or use `.role purge` with no arguments to delete your own custom role.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const existing = await this.bot.db.getCustomRole(Number(message.guild.id), Number(target.id))
    if (!existing) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", `${target.toString()} doesn't have a custom role.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const discordRole = message.guild.roles.cache.get(String(Number(existing.role_id)))
    if (!discordRole) {
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role was deleted from the server.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const [name, primary, secondary] = roleColourSnapshot(discordRole, existing)
    const holder = holderIdOf(existing)
    const also = holder !== Number(target.id) ? holder : null
    await removeStoredCustomRole(this.bot, message.guild, Number(target.id), `Purged by ${message.author.username}`)
    const body = describeRemovedRole(name, primary, secondary, also)
    const embedCard = embed("Custom role purged", `Purged **${name}** from ${target.toString()}.\n${body}`, { color: SUCCESS })
    await channelSend(message.channel,{ embeds: [embedCard.toLayout()], allowedMentions: NO_MENTIONS })
    try {
      await target.send({ embeds: [embed("Custom role purged", `Your custom role **${name}** was purged in **${message.guild.name}**.`, { color: WARNING }).toLayout()], allowedMentions: NO_MENTIONS })
    } catch {}
  }

  async roleRemove(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    if (!message.member.permissions.has("ManageRoles")) return
    const target = message.mentions.members?.first()
    if (!target || target.id === message.author.id) {
      await channelSend(message.channel,{ embeds: [embed("Can't do that", "You can't remove your own custom role with this command. Use `.role delete` instead.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const row = await this.bot.db.getCustomRole(Number(message.guild.id), Number(message.author.id))
    if (!row) {
      await channelSend(message.channel,{ embeds: [embed("No custom role", "You do not have a custom role to remove from someone.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const roleId = Number(row.role_id)
    const role = message.guild.roles.cache.get(String(roleId))
    if (!role) {
      await channelSend(message.channel,{ embeds: [embed("Role missing", "Your custom role no longer exists.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    if (!target.roles.cache.has(role.id)) {
      await channelSend(message.channel,{ embeds: [embed("Already removed", `${target.toString()} already does not have ${role.toString()}.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    try {
      await target.roles.remove(role, `Removed by ${message.author.username}`)
    } catch {
      await channelSend(message.channel,{ embeds: [embed("Couldn't remove the role", "Check my permissions and try again.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await this.bot.db.setCustomRoleHolder(Number(message.guild.id), Number(message.author.id), Number(message.author.id))
    await channelSend(message.channel,{ embeds: [embed("Role removed", `Removed ${role.toString()} from ${target.toString()}.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleToggle(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const state = message.content.slice(".role toggle".length).trim().toLowerCase()
    if (!["on", "off", "enable", "disable", "true", "false", "1", "0"].includes(state)) {
      await channelSend(message.channel,{ embeds: [embed("Use on or off", "Try `.role toggle on` or `.role toggle off`.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    const enabled = ["on", "enable", "true", "1"].includes(state) ? 1 : 0
    await this.bot.db.setCustomRoleSettings(Number(message.guild.id), { enabled })
    if (enabled) {
      await channelSend(message.channel,{ embeds: [embed("Custom roles enabled", "Members who meet the level requirement can use `.role create`.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
    } else {
      await channelSend(message.channel,{ embeds: [embed("Custom roles disabled", "Existing custom roles stay, but nobody can create a new one until you turn this back on.", { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
    }
  }

  async roleMinlevel(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const level = Number(message.content.slice(".role minlevel".length).trim())
    if (!level || level < 0 || level > 1000) {
      await channelSend(message.channel,{ embeds: [embed("Invalid level", "Use a level between 0 and 1000.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await this.bot.db.setCustomRoleSettings(Number(message.guild.id), { min_level: level })
    await channelSend(message.channel,{ embeds: [embed("Minimum level updated", `Members need to be at least level **${level}** to create a custom role.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleRestrict(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    if (!message.member.permissions.has("ManageRoles")) return
    const target = message.mentions.members?.first()
    const reason = message.content.slice(".role restrict".length).trim().split(/\s+/).slice(1).join(" ")
    if (!target) return
    await restrictUser(this.bot, message.guild, Number(target.id), { reason: reason || null, by: Number(message.author.id), deleteRole: true })
    const detail = reason ? ` Reason: ${reason}` : ""
    await channelSend(message.channel,{ embeds: [embed("Member restricted", `${target.toString()} can no longer create a custom role, and any custom role they had has been deleted.${detail}`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleUnrestrict(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    if (!message.member.permissions.has("ManageRoles")) return
    const target = message.mentions.members?.first()
    if (!target) return
    const ok = await this.bot.db.unrestrictCustomRoleUser(Number(message.guild.id), Number(target.id))
    if (!ok) {
      await channelSend(message.channel,{ embeds: [embed("Not restricted", `${target.toString()} isn't restricted from custom roles.`, { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    await channelSend(message.channel,{ embeds: [embed("Restriction lifted", `${target.toString()} can create a custom role again if they meet the requirements.`, { color: SUCCESS }).toLayout()], allowedMentions: NO_MENTIONS })
  }

  async roleManage(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const hidden = new Set(await this.bot.db.getProfileHiddenRoles(Number(message.guild.id), Number(message.author.id)))
    const held = await memberOwnsOrHolds(this.bot.db, Number(message.guild.id), Number(message.author.id))
    const customId = held ? Number(held.role_id) : null
    const roles = [...message.member.roles.cache.values()].filter((r) => r.name !== "@everyone")
    roles.sort((a, b) => ((customId && a.id === String(customId) ? 0 : 1) - (customId && b.id === String(customId) ? 0 : 1)) || (b.position - a.position))
    if (!roles.length) {
      await channelSend(message.channel,{ embeds: [embed("No roles", "You don't have any roles I can hide on your profile.", { color: DANGER }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      return
    }
    let extra = ""
    if (roles.length > 25) {
      roles.length = 25
      extra = " Only the first 25 roles are listed, with your custom role first if you have one."
    }
    await channelSend(message.channel,{ embeds: [embed("Hide roles from your profile", "Select the roles that should be hidden on `.profile` in this server.\nThis does not hide them in Discord." + extra, { color: COLOR }).toLayout()], components: new HideRolesView({ cog: this, member: message.member, roles, hidden }).toComponents(), allowedMentions: NO_MENTIONS, ephemeral: true })
  }

  async roleList(message: Message): Promise<void> {
    if (!message.guild || !message.member) return
    const settings = await this.bot.db.getCustomRoleSettings(Number(message.guild.id))
    const rows = await this.bot.db.listCustomRoles(Number(message.guild.id))
    const state = Number(settings.enabled || 0) ? "on" : "off"
    const giveState = Number(settings.give_enabled ?? 1) ? "on" : "off"
    const page = Number(message.content.slice(".role list".length).trim() || 1)
    const perPage = 25
    const total = Math.ceil(rows.length / perPage) || 1
    const p = Math.max(1, Math.min(page, total))
    const start = (p - 1) * perPage
    const pageItems = rows.slice(start, start + perPage)
    const lines: string[] = []
    lines.push(`Feature is **${state}**. Giving roles is **${giveState}**. Minimum level: **${Number(settings.min_level || 0)}**.`)
    if (rows.length) {
      lines.push("\n**Custom roles**")
      for (const row of pageItems) {
        const role = message.guild.roles.cache.get(String(Number(row.role_id)))
        const mention = role ? role.toString() : `deleted (\`${row.role_id}\`)`
        const heldBy = holderIdOf(row)
        const ownerId = Number(row.user_id)
        const extra = heldBy !== ownerId ? ` (held by <@${heldBy}>)` : ""
        lines.push(`• <@${ownerId}> — ${mention}${extra}`)
      }
      lines.push(`\nPage ${p}/${total} · ${rows.length} custom role(s).`)
    } else {
      lines.push("\nNo custom roles yet.")
    }
    await channelSend(message.channel,{ embeds: [embed("Custom roles", lines.join("\n"), { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS })
    if (message.member.permissions.has("ManageRoles")) {
      const restricted = await this.bot.db.listCustomRoleRestrictions(Number(message.guild.id))
      if (restricted.length) {
        const rlines: string[] = ["**Restricted members** (staff only)"]
        for (const row of restricted.slice(0, 15)) {
          const reason = row.reason ? ` — ${row.reason}` : ""
          rlines.push(`• <@${Number(row.user_id)}>${reason}`)
        }
        if (restricted.length > 15) rlines.push(`…and ${restricted.length - 15} more`)
        await channelSend(message.channel,{ embeds: [embed("Custom role restrictions", rlines.join("\n"), { color: COLOR }).toLayout()], allowedMentions: NO_MENTIONS, ephemeral: true })
      }
    }
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CustomRoles(bot)
  await cog.setup()
}
