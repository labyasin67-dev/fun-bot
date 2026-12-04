import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { V2Card, embed } from "../utils"

export function separator(opts?: { visible?: boolean }): any { return null }
export function mergeCards(cards: V2Card[]): V2Card {
  if (!cards.length) return new V2Card()
  const base = cards[0].copy()
  for (const c of cards.slice(1)) {
    if (c.title) base.addField(c.title, c.description ?? "", false)
    else if (c.description) base.addField("\u200B", c.description, false)
    for (const f of c.fields) base.addField(f.name, f.value, f.inline ?? false)
  }
  return base
}
export function mergeContentAndCard(content: string | null, card: V2Card | null): V2Card {
  if (!card) return embed("", content ?? "")
  const c = card.copy()
  if (content) c.description = c.description ? `${content}\n${c.description}` : content
  return c
}

export async function setup(bot: SocializeBot): Promise<void> {}
