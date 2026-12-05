import * as path from "path"
import * as fs from "fs"

const EMOJI_DIR = path.join(__dirname, "..", "..", "assets", "emojis")

export const EMOJI_FILES: Record<string, string> = {
  white: "white.gif",
  brain: "brain.gif",
  rainbow: "rainbow.gif",
  "60_sec_timer": "60_sec_timer.gif",
  chartincreasing: "chartincreasing.gif",
  spinning_arrow_ball: "spinning_arrow_ball.gif",
  shuffleparrot: "shuffleparrot.gif",
  PurpleCity: "PurpleCity.gif",
  Notebook: "Notebook.gif",
  verified: "verified.gif",
  Star: "Star.gif",
  MinecraftTorch: "MinecraftTorch.gif",
  wordlesolve: "wordlesolve.gif",
  BluePortal: "BluePortal.gif",
  plussign: "plussign.gif",
  aEarth: "aEarth.gif",
  speakinghead: "speakinghead.gif",
  Light: "Light.gif",
  Sword: "Sword.gif",
  dollblink: "dollblink.gif",
}

export function emojiPath(name: string): string | null {
  const fname = EMOJI_FILES[name]
  if (fname === undefined) return null
  const fullPath = path.join(EMOJI_DIR, fname)
  try {
    if (fs.existsSync(fullPath)) return fullPath
  } catch {}
  return null
}

export function emojiExists(name: string): boolean {
  return emojiPath(name) !== null
}

export function emojiDiscord(name: string): string {
  const p = emojiPath(name)
  if (p !== null) return `file://${p}`
  return `:${name}:`
}

export function listAvailable(): string[] {
  return Object.keys(EMOJI_FILES).sort()
}

export function allPaths(): Record<string, string> {
  const out: Record<string, string> = {}
  for (const name of Object.keys(EMOJI_FILES)) {
    const p = emojiPath(name)
    if (p !== null) out[name] = p
  }
  return out
}
