import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, V2Card, textLayout } from "../utils"

export const HELP_SECTIONS: Array<[string, string]> = [
  ["Games",
    "Drop a game into the channel with `.games` / `/games`, or start one directly.\n"
    + "• `.buttonhunt` `.diceduel` `.backwards` `.scramble`\n"
    + "• `.celebrity` `.landmark` (`.gtl`) `.pattern` `.capital`\n"
    + "• `.redlight` `.missingemoji` `.sequencehunt` `.colorhunt`\n"
    + "• `.emojieq` `.flag` `.reaction` `.language` `.word`\n"
    + "• `.nickname` `.trivia` `.hilo` `.uno`\n• `.endgame` / `.stopgame` — end the game in this channel"],
  ["More",
    "• `.rps [@user]` / `/rps` — rock paper scissors\n"
    + "• `.wyr` / `/wyr` — would you rather\n"
    + "• `.tod [@user]` / `/tod` — truth or dare\n"
    + "• `.truth` / `.dare` — skip the choice and get a prompt\n"
    + "• `.eightball` / `.8ball` — ask the 8-ball\n"
    + "• `.setcounting #channel` — set a counting channel (manage server)\n"
    + "• `.quote` / `/quote` — reply to a message, or `.quote <link or id>`, to save it\n"
    + "• Right-click a message → Apps → Quote Message\n"
    + "• `.quote random` / `.quote list [page] [@user]` / `.quote @user` / `.quote show <id>`\n"
    + "• `.quote delete <id>` — the saver, the original author, or a mod can delete one"],
  ["Moderation",
    "• `.ban @user [reason]` / `.unban <user_id>`\n"
    + "• `.kick @user [reason]`\n"
    + "• `.timeout @user 10m|1h|1d [reason]` / `.untimeout @user`\n"
    + "• `.mute @user 10m|1h|1d [reason]` / `.unmute @user` — same as `.timeout` / `.untimeout`\n"
    + "• `.warn @user [reason]` / `.warnings @user` / `.warn remove @user [id|latest] [reason]` / `.clearwarns @user`\n"
    + "• `.purge N` — delete recent messages\n"
    + "• `.slowmode <seconds>` — 0 turns it off\n"
    + "• `.lock` / `.unlock` `[#channel]`\n"
    + "• `.altcheck @user` — account age, score and risk\n"
    + "• `.altlist` — recent flagged joins\n"
    + "• `.altwhitelist @user` / `.altwhitelist remove @user`\n"
    + "• `.altconfig` — log channel, min age, action, quarantine role, on/off"],
  ["Channels",
    "• `.setchannel <feature> #channel` — assign a feature (`none` clears it)\n"
    + "• `.removechannel games #channel` — remove one games channel\n"
    + "• `.channels` — show current assignments\n"
    + "Features: `alts`, `modlog`, `levelups`, `welcome`, `games`, `counting`.\n"
    + "`.setwelcome`, `.setlevelchannel`, `.setcounting` and `.altconfig channel` stay in sync."],
  ["Levels",
    "Earn XP by chatting (with a short cooldown) and by spending time in voice "
    + "with at least one other person, while not AFK or self-deafened.\n"
    + "• `.rank [@user]` / `/rank`\n"
    + "• `.leaderboard` / `/leaderboard`\n"
    + "• `.voicetime [@user]` / `/voicetime`\n"
    + "• `.voiceleaderboard` / `/voiceleaderboard`\n"
    + "• `.setlevelchannel #channel` — where to announce level-ups (manage server)\n"
    + "• `.levelrole add/remove/list` — auto roles at a level (manage roles)\n"
    + "• `.addxp @member <amount>`, `.removexp`, `.setxp` — staff XP (manage server)"],
  ["Voice",
    "• `.setupjtc` / `/setupjtc` — create or set the Join to Create channel (manage channels)\n"
    + "Join that channel to get a personal voice channel, which is deleted when empty.\n"
    + "• `.vc lock/unlock/limit/rename/kick/permit/claim` — also available as slash commands\n"
    + "A button control panel is posted in the channel's chat.\n"
    + "• `.vcstats` / `/vcstats` — how many people are in voice right now"],
  ["Roles",
    "• `.role create <name> [#hex1] [#hex2]` — one custom role; two colours make a gradient\n"
    + "• `.role create gradient #hex1 #hex2 <name>` / `.role create single #hex <name>` — colour-first; no name opens the form, and if you already have a role it edits it\n"
    + "• `.role create` — open a form for the name and colours\n"
    + "• `.role name` / `.role colour` / `.role gradient` / `.role delete` / `.role info`\n"
    + "• `.role manage` — hide roles from your `.profile`\n"
    + "• `.profile [@user]` — show a member's profile and roles\n"
    + "• `.roleremoveme` — drop a custom role someone else gave you\n"
    + "• `.role toggle` / `.role minlevel` — (manage roles)\n"
    + "• `.role list [page]` — anyone can see the list; restrictions are shown privately to staff\n"
    + "• `.role give @user @role` / `.role take @user` — hand over or take back a custom role\n"
    + "• `.role restrict @user [reason]` / `.role unrestrict @user`\n"
    + "• `.role remove` — delete your own custom role\n"
    + "• `.role remove @user [@role]` / `.role add @user @role` — (manage roles)\n"
    + "• `.selfrole add/remove/list/panel` — button panel so members can pick roles"],
  ["Welcome",
    "• `.setwelcome #channel [message]` — greet new members\n"
    + "  Placeholders: `{mention}` `{user}` `{server}` `{membercount}`\n"
    + "• `.welcometest` — preview the welcome message"],
  ["Reports",
    "• `.report` — reply to a message, or `.report @user [reason]`\n"
    + "• Right-click a message → **Report Message**\n"
    + "• `.report toggle on|off` — (manage server)\n"
    + "• `.reportsetup tickets #channel` — where new reports are posted\n"
    + "• `.reportsetup closed #channel` — where approved, denied or closed reports go\n"
    + "• `.reportsetup mode channel|ticket` / `.reportsetup category` / `.reportsetup staffrole @role`\n"
    + "• `.report block @user [reason]` / `.report unblock @user`\n"
    + "Staff can claim, approve or deny a report (optional reason). The reporter is DMed the decision."],
  ["Tickets",
    "• `.ticket open <category> [subject]` — open a private ticket (Report, Premium Help, General Help…)\n"
    + "• `.ticket claim` / `.ticket close [reason]`, or `!claim` / `!close [reason]` inside the ticket\n"
    + "• `!r <message>` — staff reply in the ticket (shows your name and avatar)\n"
    + "• `!h <message>` — discreet staff reply (shows only “Staff” and the server name)\n"
    + "• `.ticket add @member` / `.ticket remove @member` / `.ticket list`\n"
    + "• `.ticket panel #channel` — post the pick-a-category menu (manage server)\n"
    + "• `.ticket category add|rename|remove|list` — (manage server)\n"
    + "Each ticket gets a unique ID like MEOW-0001. Transcripts are on the website under Moderation → Tickets. Only staff can use !r, !h, !claim and !close."],
  ["Premium",
    "Meowchi Cafe Premium is billed per server.\n"
    + "• `.premium status` — whether this server is subscribed or granted\n"
    + "The bot owner can also use `.premium grant`, `.premium revoke`, and `.premium list`."],
  ["YouTube",
    "• `/youtube post` — open a form to schedule a video post\n"
    + "• `/youtube embed <link>` — play a YouTube video as an embed\n"
    + "• `/youtube auth` — authenticate with YouTube\n"
    + "• `/youtube scheduled` — list scheduled posts"],
  ["Creator Integration",
    "Post new uploads in a channel, with an optional @everyone, @here or role ping. Needs Manage Server. Platforms: YouTube, TikTok, Dailymotion, Spotify, Google News.\n"
    + "• `.creator <platform> add <link or @handle or query> #channel [everyone|here|@role|none]` — e.g. `.creator tiktok add tiktok.com/@name #posts`\n"
    + "• `.creator <platform> list` / `.creator <platform> remove <link or #number>` / `.creator <platform> test <link or #number>`\n"
    + "• `.creator add <link> #channel` — YouTube, or auto-detected from the link\n"
    + "• `.creator list` / `.creator remove <link or #number>`\n"
    + "• `.creator message <platform> <#number> <text>` — placeholders: `{title}` `{url}` `{channel}` `{ping}`\n"
    + "• `.creator ping <platform> <#number> <everyone|here|@role|none>`\n"
    + "• `.creator toggle <platform> <#number> on|off`\n"
    + "• `.creator test <link or #number>` — posts the latest item now, without a ping\n"
    + "Also on the dashboard under **Creator Integration**. No YouTube login needed."],
  ["Twitch alerts",
    "Members link their own Twitch channel and get a live alert when they go on stream.\n"
    + "• `/twitch link <username or twitch.tv link>` / `/twitch unlink` / `/twitch me`\n"
    + "• `/twitch ended on|off` — update your alert when your stream ends (default on)\n"
    + "Admins (Manage Server): `/twitch setup [#channel] [everyone|here|@role|none]`, `/twitch list`, `/twitch remove`, `/twitch message`, `/twitch test`.\n"
    + "Members manage their link on the dashboard under **Creator Integration → Twitch alerts**."],
  ["Respect",
    "Give or take respect from another member. One vote per person per 10 minutes.\n"
    + "• `+respect @user` / `-respect @user`\n"
    + "• `.respect [@user]` — see a score\n"
    + "• `.respect top` / `.respect bottom` — paginated leaderboards"],
  ["Troll",
    "Staff-only: apply a timed message effect to a member. Their messages are deleted and re-posted as themselves with the effect applied; mentions, links and emoji are kept intact.\n"
    + "• `.troll @user <effect> [minutes]` — default 60, max 1440\n"
    + "• Effects: `drunk` `uwu` `farter` `weirdcaps` `scrambled` `reversed` `upsidedown` `invisible` `wubba` `rickroller`\n"
    + "• `.troll @user off` / `.troll clear @user` — clear it early\n"
    + "• `.troll list` — show active trolls"],
  ["Fun",
    "These take `@user` and track how often each action is used.\n"
    + "• `.slap` `.kiss` `.laugh` `.boot` `.yeet` `.tickle`\n"
    + "• `.hug` `.dap` `.bonk` `.cuddle` `.flirt` `.poke`\n"
    + "• `.airkiss` `.angrystare` `.bite` `.bleh` `.celebrate` `.cheers`\n"
    + "• `.clap` `.confused` `.cool` `.cry` `.dance` `.drool`\n"
    + "• `.evillaugh` `.facepalm` `.handhold` `.headbang` `.lick` `.mad`\n"
    + "• `.nervous` `.eat` `.boop` `.nyah` `.pat` `.peek`\n"
    + "• `.pinch` `.pout` `.sad` `.scared` `.shout` `.shrug`\n"
    + "• `.shy` `.sigh` `.sip` `.sleep` `.slowclap` `.smack`\n"
    + "• `.smile` `.sneeze` `.sorry` `.stare` `.surprised` `.sweat`\n"
    + "• `.thumbsup` `.tired` `.wave` `.wink` `.woah` `.yawn`\n"
    + "• `.yay` `.yes`"],
]

const EMBED_FIELD_VALUE_LIMIT = 1024
const EMBED_FIELD_LIMIT = 25
const EMBED_TOTAL_LIMIT = 6000
const EMBED_NAME_LIMIT = 256

function chunkText(text: string, limit = EMBED_FIELD_VALUE_LIMIT): string[] {
  text = text || "—"
  if (text.length <= limit) return [text]
  const chunks: string[] = []
  let rest = text
  while (rest) {
    if (rest.length <= limit) { chunks.push(rest); break }
    let cut = rest.lastIndexOf("\n", limit)
    if (cut < Math.floor(limit / 2)) cut = rest.lastIndexOf(" ", limit)
    if (cut < Math.floor(limit / 2)) cut = limit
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
  const chunks = chunkText(value)
  const overflow: Array<[string, string]> = []
  for (let i = 0; i < chunks.length; i++) {
    const label = i === 0 ? name : `${name} (cont.)`
    const labelClipped = label.slice(0, EMBED_NAME_LIMIT)
    if (card.fields.length >= EMBED_FIELD_LIMIT) {
      overflow.push([labelClipped, chunks[i]] as [string, string])
      overflow.push(...chunks.slice(i + 1).map((c) => [`${name} (cont.)`.slice(0, EMBED_NAME_LIMIT), c] as [string, string]))
      break
    }
    const projected = embedTextLen(card) + labelClipped.length + chunks[i].length
    if (card.fields.length > 0 && projected > EMBED_TOTAL_LIMIT) {
      overflow.push([labelClipped, chunks[i]] as [string, string])
      overflow.push(...chunks.slice(i + 1).map((c) => [`${name} (cont.)`.slice(0, EMBED_NAME_LIMIT), c] as [string, string]))
      break
    }
    card.addField(labelClipped, chunks[i], inline)
  }
  return overflow
}

function buildHelpEmbeds(sections: Array<[string, string]> | null = null): V2Card[] {
  sections = sections ?? HELP_SECTIONS
  const intro = "Every command works with a `.` prefix or as a slash command, for example `.games` and `/games`."
  const embeds: V2Card[] = []
  let current = embed("Help", intro, { color: COLOR, footer: "Made by Whiskey/WarRaven" })
  const pending = [...sections]
  while (pending.length) {
    const [name, value] = pending.shift()!
    const overflow = addHelpField(current, name, value)
    if (overflow.length) {
      embeds.push(current)
      current = embed("Help (continued)", intro, { color: COLOR, footer: "Made by Whiskey/WarRaven" })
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
        await message.channel.send({ embeds: [embed(`Help: .${sub}`, `I don't have a command called \`.${sub}\`. Try \`.help\`.`, { color: DANGER }).toLayout()] })
        return
      }
      const embeds = buildHelpEmbeds()
      await message.channel.send({ embeds: embeds.map((e) => e.toLayout()) })
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".ping")) return
      if (!message.guild) return
      const latency = Math.round(this.bot.ws.ping)
      await message.channel.send({ embeds: [embed("Pong", `Latency: **${latency}ms**.`).toLayout()] })
    })

    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".sync")) return
      if (!message.guild || !message.member) return
      if (!message.member.permissions.has("Administrator")) {
        await message.channel.send({ embeds: [embed("Not owner", "Only the bot owner can sync commands.", { color: DANGER }).toLayout()] })
        return
      }
      await message.channel.send({ embeds: [embed("Commands synced", "Synced slash commands.", { color: SUCCESS }).toLayout()] })
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new HelpCog(bot)
  await cog.setup()
}
