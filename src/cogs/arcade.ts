import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, WARNING, SUCCESS, V2Card, embed } from "../utils"
import { MENU_GAMES, GAME_META, MENU_EMOJI } from "./banks"
import { mergeCardAndView } from "./components_v2"
import { Message } from "discord.js"

async function channelSend(channel: Message["channel"], opts: unknown): Promise<void> {
  if ("send" in channel) {
    await (channel.send as (o: unknown) => Promise<unknown>)(opts)
  }
}

export class Arcade extends BaseCog {
  setup(): void {
    this.bot.on("messageCreate", async (message: Message) => {
      if (!message.content.startsWith(".games")) return
      if (!message.guild) return
      try {
        const disabled = await this.bot.db.disabledGameKeys(Number(message.guild.id))
        const available = MENU_GAMES.filter((g) => !disabled.has(g[0]))
        const desc = available.map((g) => `${g[1]} **${g[2]}** \u2022 .${g[0]}${GAME_META[g[0]]?.players ? ` \u2022 ${GAME_META[g[0]].players}` : ""}`).join("\n")
        await channelSend(message.channel, { embeds: [embed("Games", desc || "No games available.", { color: COLOR }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Arcade(bot)
  cog.setup()
}
