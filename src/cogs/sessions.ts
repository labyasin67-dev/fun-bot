import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"

export class Sessions extends BaseCog {
  setup(): void {}
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Sessions(bot)
  await cog.setup()
}
