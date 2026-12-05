import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { SUCCESS, WARNING, embed } from "../utils"

const SCHEMA = `
CREATE TABLE IF NOT EXISTS levels_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1
);
`

const OFF_TITLE = "Levelling is off"
const OFF_TEXT = "Levelling is turned off in this server, so there are no levels, ranks or leaderboards right now."

export class LevelsSwitch extends BaseCog {
  private offGuilds: Set<number> = new Set()

  async setup(): Promise<void> {
    await this.bot.db.query(SCHEMA)
    const res = await this.bot.db.query("SELECT guild_id FROM levels_settings WHERE enabled = 0")
    this.offGuilds = new Set(res.rows.map((r) => Number(r.guild_id)))
    this.bot.levelsOffGuilds = this.offGuilds
  }

  isEnabled(guildId: number): boolean {
    return !this.offGuilds.has(guildId)
  }

  async setEnabled(guildId: number, enabled: boolean): Promise<void> {
    await this.bot.db.query(
      `INSERT INTO levels_settings (guild_id, enabled) VALUES ($1, $2)
       ON CONFLICT (guild_id) DO UPDATE SET enabled = EXCLUDED.enabled`,
      [guildId, enabled ? 1 : 0],
    )
    if (enabled) this.offGuilds.delete(guildId)
    else this.offGuilds.add(guildId)
  }

  async levelsystem(message: { guild: { id: string }; channel: { send: (opts: any) => Promise<unknown> } }, state: string = "status"): Promise<void> {
    state = (state || "status").trim().toLowerCase()
    if (state === "on" || state === "enable" || state === "enabled" || state === "true") {
      await this.setEnabled(Number(message.guild.id), true)
      await message.channel.send(embed("Levelling is on", "XP, level-ups, ranks and leaderboards are active in this server.", { color: SUCCESS }).toLayout())
    } else if (state === "off" || state === "disable" || state === "disabled" || state === "false") {
      await this.setEnabled(Number(message.guild.id), false)
      await message.channel.send(embed(OFF_TITLE, "No XP will be earned and no level-up messages will be sent. Existing XP is kept and returns if you turn it back on.", { color: WARNING }).toLayout())
    } else if (state === "status") {
      const on = this.isEnabled(Number(message.guild.id))
      await message.channel.send(embed(
        on ? "Levelling is on" : OFF_TITLE,
        on ? "Use `levelsystem off` to turn it off." : "Use `levelsystem on` to turn it back on.",
        { color: on ? SUCCESS : WARNING },
      ).toLayout())
    } else {
      await message.channel.send(embed("Levelling", "Use `on`, `off` or `status`.", { color: WARNING }).toLayout())
    }
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new LevelsSwitch(bot)
  await cog.setup()
}
