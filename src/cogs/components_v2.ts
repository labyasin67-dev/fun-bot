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

export function iterButtons(view: any): any[] {
  const out: any[] = []
  const walk = view?.walkChildren
  if (typeof walk === "function") {
    for (const child of walk()) {
      if (child?.disabled !== undefined || child?.constructor?.name === "Button") out.push(child)
    }
    return out
  }
  const children = view?.children ?? []
  for (const child of children) {
    if (child?.disabled !== undefined || child?.constructor?.name === "Button") out.push(child)
    const subs = child?.children ?? []
    for (const sub of subs) {
      if (sub?.disabled !== undefined || sub?.constructor?.name === "Button") out.push(sub)
    }
  }
  return out
}

export function disableAllButtons(view: any): void {
  for (const button of iterButtons(view)) {
    try { button.disabled = true } catch {}
  }
}

export function actionRow(...items: any[]): any {
  const row = { children: items }
  return row
}

export function layoutView(...items: any[]): any {
  return { children: items }
}

export function containerWithText(text: string, color?: number): any {
  return { children: [text], color }
}

export function label(text: string, component: any, description?: string): any {
  return component
}

export function modalValue(field: any): string {
  const component = field?.component
  if (component != null) return String(component.value ?? "")
  return String(field?.value ?? "")
}

export function setModalDefault(field: any, value: string): void {
  const target = field?.component ?? field
  try { target.default = value } catch { try { target.value = value } catch {} }
}

export function mergeCardAndView(card: any, view: any | null): any {
  if (view == null) return card?.toLayout ? card.toLayout() : card
  const cardLayout = card?.toLayout ? card.toLayout() : card
  const rows: any[] = []
  const children = view?.children ?? []
  for (const child of children) {
    const name = child?.constructor?.name ?? ""
    if (name === "ActionRow") rows.push(child)
    else if (name === "Button" || name.includes("Select")) rows.push(actionRow(child))
  }
  if (!rows.length) {
    const buttons = iterButtons(view)
    if (buttons.length) {
      for (let i = 0; i < buttons.length; i += 5) rows.push(actionRow(...buttons.slice(i, i + 5)))
    }
  }
  for (const row of rows) {
    try { cardLayout.addItem(row) } catch {}
  }
  return cardLayout
}

export async function editV2(message: any, card?: V2Card | null, view?: any | null, kwargs?: any): Promise<void> {
  if (card != null && view != null) {
    const newView = mergeCardAndView(card, view)
    await message.edit({ view: newView, ...kwargs })
  } else if (card != null) {
    const layout = card.toLayout ? card.toLayout() : card
    await message.edit({ view: layout, ...kwargs })
  } else if (view != null) {
    await message.edit({ view, ...kwargs })
  } else {
    await message.edit({ ...kwargs })
  }
}

export function textDisplay(text: string): any {
  return { content: text }
}

export function mergeContentIntoLayout(content: string, layoutView: any): any {
  if (!content) return layoutView
  const contentView = textDisplay(content)
  const newView = { children: [] as any[] }
  for (const item of contentView.children ?? []) { try { newView.children.push(item) } catch {} }
  for (const item of layoutView.children ?? []) { try { newView.children.push(item) } catch {} }
  return newView
}
