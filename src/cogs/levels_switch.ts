import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"

export class LevelsSwitch extends BaseCog {
  private offGuilds: Set<number> = new Set()
  isEnabled(guildId: number): boolean { return !this.offGuilds.has(guildId) }
  async setEnabled(guildId: number, enabled: boolean): Promise<void> { if (enabled) this.offGuilds.delete(guildId); else this.offGuilds.add(guildId) }
  setup(): void { this.bot.levelsOffGuilds = this.offGuilds }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new LevelsSwitch(bot)
  await cog.setup()
}
