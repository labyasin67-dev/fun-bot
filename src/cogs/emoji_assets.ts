export function emoji_discord(name: string): string | null {
  return null
}

export function emoji_path(name: string): string | null {
  return null
}

export function is_custom_emoji(text: string): boolean {
  return /^<a?:[A-Za-z0-9_]+:\d+>$/.test(text)
}
