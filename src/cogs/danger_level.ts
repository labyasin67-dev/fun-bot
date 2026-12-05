import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { WARNING, SUCCESS, embed } from "../utils"

const OFF_TEXT = (
  "Levelling will be paused. Nobody will earn XP from chatting, voice chat, or games. " +
  "Games will give 0 XP. Everyone KEEPS the XP and levels they already have. Nothing is deleted."
)
const ON_TEXT = (
  "Resume levelling? Members will earn XP from chatting, voice chat, and games again, " +
  "and level up as normal."
)

const RESET_TEXT = (
  "Delete everyone's XP and levels? This will delete ALL XP for EVERY member — " +
  "everyone goes back to 0. This can't be undone. Voice-time totals are kept, and level " +
  "roles already given are not removed. Levelling stays on, so members will start earning " +
  "XP again from now on.\n\nThat's **{total:,} XP** across **{count} member{s}**."
)

interface SwitchCog {
  isEnabled: (guildId: number) => boolean
  setEnabled: (guildId: number, enabled: boolean) => Promise<void>
}

export class DangerLevel extends BaseCog {
  private switchCog: SwitchCog | null = null

  setup(): void {
    const levelsSwitch = this.bot.cogModules.get("levels_switch") as SwitchCog | undefined
    this.switchCog = levelsSwitch ?? null
  }

  private getSwitch(): SwitchCog | null {
    return this.switchCog
  }

  private enabled(guildId: number): boolean {
    const sw = this.getSwitch()
    if (sw) return sw.isEnabled(guildId)
    return !this.bot.levelsOffGuilds.has(guildId)
  }

  private async sendConfirm(message: { guild: { id: string }; channel: { send: (opts: any) => Promise<unknown> } }, title: string, text: string, action: string): Promise<void> {
    // Placeholder: the command handlers below embed directly
  }

  async dangerlvloff(message: { guild: { id: string }; channel: { send: (opts: any) => Promise<unknown> } }): Promise<void> {
    if (!this.enabled(Number(message.guild.id))) {
      await message.channel.send(embed("Levelling is already paused", OFF_TEXT, { color: WARNING }).toLayout())
      return
    }
    const sw = this.getSwitch()
    if (!sw) {
      await message.channel.send(embed("Still starting", "The levels module is still starting. Try again in a moment.", { color: WARNING }).toLayout())
      return
    }
    await sw.setEnabled(Number(message.guild.id), false)
    await message.channel.send(embed("Levelling paused", "Levelling paused — nobody earns XP right now. Everyone keeps the XP and levels they already have.", { color: WARNING }).toLayout())
  }

  async dangerlvlon(message: { guild: { id: string }; channel: { send: (opts: any) => Promise<unknown> } }): Promise<void> {
    if (this.enabled(Number(message.guild.id))) {
      await message.channel.send(embed("Levelling is already on", ON_TEXT, { color: SUCCESS }).toLayout())
      return
    }
    const sw = this.getSwitch()
    if (!sw) {
      await message.channel.send(embed("Still starting", "The levels module is still starting. Try again in a moment.", { color: WARNING }).toLayout())
      return
    }
    await sw.setEnabled(Number(message.guild.id), true)
    await message.channel.send(embed("Levelling is back on", "Levelling is back on — members will earn XP from chatting, voice chat, and games again.", { color: SUCCESS }).toLayout())
  }

  async dangerlvlreset(message: { guild: { id: string }; channel: { send: (opts: any) => Promise<unknown> } }): Promise<void> {
    const [count, total] = await this.bot.db.xpTotals(Number(message.guild.id))
    if (count === 0) {
      await message.channel.send(embed("Nothing to delete", "No one in this server has earned any XP yet.").toLayout())
      return
    }
    const s = count === 1 ? "" : "s"
    const text = RESET_TEXT.replace("{total}", total.toLocaleString()).replace("{count}", count.toLocaleString()).replace("{s}", s)
    await this.bot.db.resetGuildXp(Number(message.guild.id))
    await message.channel.send(embed(
      "Deleted everyone's XP and levels",
      `Deleted ${total.toLocaleString()} XP across ${count} member${count === 1 ? "" : "s"} — everyone is back to 0. Voice-time totals were kept, and level roles already given were not removed. Levelling stays on.`,
      { color: SUCCESS },
    ).toLayout())
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new DangerLevel(bot)
  cog.setup()
}
