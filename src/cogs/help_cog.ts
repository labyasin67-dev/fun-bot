import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, V2Card, tighten_v2_text } from "../utils"
import { mergeCards } from "./components_v2"

const HELP_SECTIONS: Array<[string, string]> = [
  ["Games",
    "Drop a game into the channel with `.games`.\n"
    + "• `.buttonhunt` `.diceduel` `.backwards` `.scramble`\n"
    + "• `.celebrity` `.landmark` `.pattern` `.capital`\n"
    + "• `.redlight` `.missingemoji` `.sequencehunt` `.colorhunt`\n"
    + "• `.emojieq` `.flag` `.reaction` `.language` `.word`\n"
    + "• `.nickname` `.trivia` `.hilo` `.uno`\n"
    + "• `.endgame` / `.stopgame` — end the game in this channel"],
  ["More",
    "• `.rps [@user]` — rock paper scissors\n"
    + "• `.wyr` — would you rather\n"
    + "• `.tod [@user]` — truth or dare\n"
    + "• `.eightball` — ask the 8-ball\n"
    + "• `.setcounting #channel` — set a counting channel\n"
    + "• `.quote random` / `.quote list` / `.quote @user` / `.quote show <id>`\n"
    + "• `.quote delete <id>`"],
  ["Moderation",
    "• `.ban @user [reason]` / `.unban <user_id>`\n"
    + "• `.kick @user [reason]`\n"
    + "• `.timeout @user 10m|1h|1d [reason]` / `.untimeout @user`\n"
    + "• `.warn @user [reason]` / `.warnings @user` / `.clearwarns @user`\n"
    + "• `.purge N` — delete recent messages\n"
    + "• `.slowmode <seconds>`\n"
    + "• `.lock` / `.unlock` `[#channel]`\n"
    + "• `.altcheck @user` — account age, score and risk\n"
    + "• `.altlist` — recent flagged joins\n"
    + "• `.altconfig` — log channel, min age, action, quarantine role"],
  ["Channels",
    "• `.setchannel <feature> #channel` — assign a feature (`none` clears it)\n"
    + "• `.removechannel games #channel` — remove one games channel\n"
    + "• `.channels` — show current assignments\n"
    + "Features: `alts`, `modlog`, `levelups`, `welcome`, `games`, `counting`"],
  ["Levels",
    "Earn XP by chatting and voice time.\n"
    + "• `.rank [@user]` / `.leaderboard`\n"
    + "• `.voicetime [@user]` / `.voiceleaderboard`\n"
    + "• `.setlevelchannel #channel` — level-up announcements\n"
    + "• `.levelrole add/remove/list` — auto roles at a level\n"
    + "• `.addxp @member <amount>`, `.removexp`, `.setxp` — staff XP"],
  ["Voice",
    "• `.setupjtc` — create or set the Join to Create channel\n"
    + "• `.vc lock/unlock/limit/rename/kick/permit/claim` — voice controls\n"
    + "• `.vcstats` — how many people are in voice right now"],
  ["Roles",
    "• `.role create <name>` — one custom role\n"
    + "• `.role name` / `.role colour` / `.role delete` / `.role info`\n"
    + "• `.role manage` — hide roles from your `.profile`\n"
    + "• `.profile [@user]` — show a member's profile and roles\n"
    + "• `.roleremoveme` — drop a custom role someone else gave you\n"
    + "• `.selfrole add/remove/list/panel` — button panel for self-roles"],
  ["Welcome",
    "• `.setwelcome #channel [message]` — greet new members\n"
    + "  Placeholders: `{mention}` `{user}` `{server}` `{membercount}`\n"
    + "• `.welcometest` — preview the welcome message"],
  ["Reports",
    "• `.report @user [reason]` — report a user\n"
    + "• `.report toggle on|off` — (manage server)\n"
    + "• `.reportsetup tickets #channel` — where new reports are posted\n"
    + "• `.reportsetup closed #channel` — where reports go when closed"],
  ["Tickets",
    "• `.ticket open <category> [subject]` — open a private ticket\n"
    + "• `.ticket claim` / `.ticket close [reason]`\n"
    + "• `.ticket add @member` / `.ticket remove @member` / `.ticket list`"],
  ["Premium",
    "Meowchi Cafe Premium is billed per server.\n"
    + "• `.premium status` — whether this server is subscribed or granted"],
  ["YouTube",
    "• `/youtube post` — schedule a video post\n"
    + "• `/youtube embed <link>` — play a YouTube video as an embed\n"
    + "• `/youtube auth` — authenticate with YouTube"],
  ["Creator Integration",
    "Post new uploads in a channel, with an optional ping.\n"
    + "Platforms: YouTube, TikTok, Dailymotion, Spotify, Google News.\n"
    + "• `.creator <platform> add <link> #channel [everyone|here|@role|none]`\n"
    + "• `.creator <platform> list` / `.creator <platform> remove` / `.creator <platform> test`"],
  ["Twitch alerts",
    "Members link their own Twitch channel and get a live alert.\n"
    + "• `/twitch link <username>` / `/twitch unlink` / `/twitch me`\n"
    + "Admins: `/twitch setup [#channel] [everyone|here|@role|none]`"],
  ["Respect",
    "Give or take respect from another member. One vote per person per 10 minutes.\n"
    + "• `+respect @user` / `-respect @user`\n"
    + "• `.respect [@user]` — see a score\n"
    + "• `.respect top` / `.respect bottom` — leaderboards"],
  ["Troll",
    "Staff-only: apply a timed message effect to a member.\n"
    + "• `.troll @user <effect> [minutes]` — default 60, max 1440\n"
    + "• Effects: `drunk` `uwu` `farter` `weirdcaps` `scrambled` `reversed` `upsidedown` `invisible` `wubba` `rickroller`\n"
    + "• `.troll @user off` / `.troll clear @user` — clear it early\n"
    + "• `.troll list` — show active trolls"],
  ["Fun",
    "These take `@user` and track usage.\n"
    + "• `.slap` `.kiss` `.hug` `.boop` `.pat` `.tickle`\n"
    + "• `.bonk` `.poke` `.cuddle` `.flirt` `.airkiss` `.angrystare`\n"
    + "• `.bite` `.bleh` `.celebrate` `.cheers` `.clap` `.confused`"],
]

function chunkText(text: string, limit = 1024): string[] {
  text = text || "\u2014"
  if (text.length <= limit) return [text]
  const chunks: string[] = []
  let rest = text
  while (rest) {
    if (rest.length <= limit) { chunks.push(rest); break }
    let cut = rest.lastIndexOf("\n", limit)
    if (cut < limit / 2) cut = rest.lastIndexOf(" ", limit)
    if (cut < limit / 2) cut = limit
    chunks.push(rest.slice(0, cut).trimEnd())
    rest = rest.slice(cut).trimStart()
  }
  return chunks
}

function embedTextLen(card: V2Card): number {
  let total = (card.title?.length ?? 0) + (card.description?.length ?? 0)
  if (card.footer?.text) total += card.footer.text.length
  if (card.author?.name) total += card.author.name.length
  for (const f of card.fields) total += (f.name?.length ?? 0) + (f.value?.length ?? 0)
  return total
}

function addHelpField(card: V2Card, name: string, value: string, inline = false): Array<[string, string]> {
  const overflow: Array<[string, string]> = []
  const chunks = chunkText(value)
  for (let i = 0; i < chunks.length; i++) {
    const label = i === 0 ? name : `${name} (cont.)`
    if (card.fields.length >= 25) {
      overflow.push([label, chunks[i]] as [string, string])
      overflow.push(...chunks.slice(i + 1).map((c) => [`${name} (cont.)`, c] as [string, string]))
      break
    }
    const projected = embedTextLen(card) + label.length + chunks[i].length
    if (card.fields.length > 0 && projected > 6000) {
      overflow.push([label, chunks[i]] as [string, string])
      overflow.push(...chunks.slice(i + 1).map((c) => [`${name} (cont.)`, c] as [string, string]))
      break
    }
    card.addField(label, chunks[i], inline)
  }
  return overflow
}

function buildHelpEmbeds(sections: Array<[string, string]> | null = null): V2Card[] {
  sections = sections ?? HELP_SECTIONS
  const intro = "Every command works with a `.` prefix."
  const embeds: V2Card[] = []
  let current = embed("Help", intro)
  const pending = [...sections]
  while (pending.length) {
    const [name, value] = pending.shift()!
    const overflow = addHelpField(current, name, value)
    if (overflow.length) {
      embeds.push(current)
      current = embed("Help (continued)", intro)
      pending.unshift(...overflow)
    }
  }
  embeds.push(current)
  return embeds
}

export class HelpCog extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".help")) return
      if (!message.guild) return
      const args = message.content.slice(1).split(/\s+/)
      const sub = args[1]
      if (sub) {
        await message.channel.send({ embeds: [embed(`Help: .${sub}`, `I don't have a command called \`.${sub}\`. Try \`.help\`.`, { color: DANGER }).toEmbed()] })
        return
      }
      const embeds = buildHelpEmbeds()
      await message.channel.send({ embeds: embeds.map((e) => e.toEmbed()) })
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".ping")) return
      if (!message.guild) return
      const latency = Math.round(this.bot.ws.ping)
      await message.channel.send({ embeds: [embed("Pong", `Latency: **${latency}ms**.`).toEmbed()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new HelpCog(bot)
  await cog.setup()
}
