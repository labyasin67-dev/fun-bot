import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS } from "../utils"

export class CreatorAlerts extends BaseCog {
  setup(): void {}
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new CreatorAlerts(bot)
  await cog.setup()
}
