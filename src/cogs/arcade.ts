import { Events, Guild, User, Message, Interaction, ButtonInteraction, StringSelectMenuInteraction } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, WARNING, SUCCESS, V2Card, textLayout } from "../utils"
import { MENU_GAMES, GAME_META, MENU_EMOJI, scrambleWord, getTriviaFallback } from "./banks"
import { gameEmbed, resultEmbed, gameMenuLine, countdownField, withCountdown, clearCountdown, DEFAULT_PLAYERS, gamesMenuEmbed } from "./game_ui"
import { ChannelGame, GameManager, DEFAULT_WIN_XP, launchChannelGame, destUser, endGameMessage, sendDest, normalizeAnswer, answersMatch, awardXp } from "./sessions"
import { mergeCardAndView, mergeCards, actionRow } from "./components_v2"

const EMOJI_EQUAL = (guess: string, target: string): boolean => {
  const clean = (s: string) => s.replace(/\uFE0F/g, "").replace(/\uFE0E/g, "").trim()
  return clean(guess) === clean(target) && Boolean(clean(guess))
}

function avatarUrl(user: any): string | null {
  const avatar = user?.displayAvatar?.()
  return avatar ? avatar.url : null
}

function hostDetails(dest: any, hostId: number): [string | null, string | null] {
  const user = destUser(dest)
  const name = user?.displayName || user?.username || `<@${hostId}>`
  return [name, avatarUrl(user)]
}

export class Arcade extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".games")) return
      if (!message.guild) return
      try {
        const disabled = await this.bot.db.disabledGameKeys(message.guild.id)
        const available = MENU_GAMES.filter((g) => !disabled.has(g[0]))
        const desc = available.map((g) => `${g[1]} **${g[2]}** \u2022 .${g[0]}${GAME_META[g[0]]?.players ? ` \u2022 ${GAME_META[g[0]].players}` : ""}`).join("\n")
        await message.channel.send({ embeds: [embed("Games", desc || "No games available.", { color: COLOR }).toEmbed()] })
      } catch {}
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Arcade(bot)
  await cog.setup()
}
