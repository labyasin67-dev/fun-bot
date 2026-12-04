import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"

export class EmojiAssets extends BaseCog {
  setup(): void {}
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new EmojiAssets(bot)
  await cog.setup()
}
