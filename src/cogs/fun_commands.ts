import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS, DANGER, V2Card } from "../utils"

const BASE_GIF_URL = "https://raw.githubusercontent.com/iceefruit/giffycdn/main"

export const ACTION_GIFS: Record<string, string[]> = {
  slap: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/slap/${i + 1}.gif`),
  kiss: Array.from({ length: 41 }, (_, i) => `${BASE_GIF_URL}/kiss/${i + 1}.gif`),
  laugh: Array.from({ length: 31 }, (_, i) => `${BASE_GIF_URL}/laugh/${i + 1}.gif`),
  boot: Array.from({ length: 12 }, (_, i) => `${BASE_GIF_URL}/punch/${i + 1}.gif`),
  yeet: Array.from({ length: 23 }, (_, i) => `${BASE_GIF_URL}/happy/${i + 1}.gif`),
  tickle: Array.from({ length: 20 }, (_, i) => `${BASE_GIF_URL}/tickle/${i + 1}.gif`),
  hug: Array.from({ length: 33 }, (_, i) => `${BASE_GIF_URL}/hug/${i + 1}.gif`),
  dap: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/brofist/${i + 1}.gif`),
  bonk: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/slap/${i + 1}.gif`),
  cuddle: Array.from({ length: 31 }, (_, i) => `${BASE_GIF_URL}/cuddle/${i + 1}.gif`),
  flirt: Array.from({ length: 9 }, (_, i) => `${BASE_GIF_URL}/love/${i + 1}.gif`),
  poke: Array.from({ length: 27 }, (_, i) => `${BASE_GIF_URL}/poke/${i + 1}.gif`),
  airkiss: Array.from({ length: 6 }, (_, i) => `${BASE_GIF_URL}/airkiss/${i + 1}.gif`),
  angrystare: Array.from({ length: 18 }, (_, i) => `${BASE_GIF_URL}/angrystare/${i + 1}.gif`),
  bite: Array.from({ length: 23 }, (_, i) => `${BASE_GIF_URL}/bite/${i + 1}.gif`),
  bleh: Array.from({ length: 7 }, (_, i) => `${BASE_GIF_URL}/bleh/${i + 1}.gif`),
  celebrate: Array.from({ length: 7 }, (_, i) => `${BASE_GIF_URL}/celebrate/${i + 1}.gif`),
  cheers: Array.from({ length: 6 }, (_, i) => `${BASE_GIF_URL}/cheers/${i + 1}.gif`),
  clap: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/clap/${i + 1}.gif`),
  confused: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/confused/${i + 1}.gif`),
  cool: Array.from({ length: 4 }, (_, i) => `${BASE_GIF_URL}/cool/${i + 1}.gif`),
  cry: Array.from({ length: 39 }, (_, i) => `${BASE_GIF_URL}/cry/${i + 1}.gif`),
  dance: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/dance/${i + 1}.gif`),
  drool: Array.from({ length: 10 }, (_, i) => `${BASE_GIF_URL}/drool/${i + 1}.gif`),
  evillaugh: Array.from({ length: 10 }, (_, i) => `${BASE_GIF_URL}/evillaugh/${i + 1}.gif`),
  facepalm: Array.from({ length: 15 }, (_, i) => `${BASE_GIF_URL}/facepalm/${i + 1}.gif`),
  handhold: Array.from({ length: 10 }, (_, i) => `${BASE_GIF_URL}/handhold/${i + 1}.gif`),
  headbang: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/headbang/${i + 1}.gif`),
  lick: Array.from({ length: 10 }, (_, i) => `${BASE_GIF_URL}/lick/${i + 1}.gif`),
  mad: Array.from({ length: 20 }, (_, i) => `${BASE_GIF_URL}/mad/${i + 1}.gif`),
  nervous: Array.from({ length: 13 }, (_, i) => `${BASE_GIF_URL}/nervous/${i + 1}.gif`),
  eat: Array.from({ length: 31 }, (_, i) => `${BASE_GIF_URL}/nom/${i + 1}.gif`),
  boop: Array.from({ length: 9 }, (_, i) => `${BASE_GIF_URL}/nuzzle/${i + 1}.gif`),
  nyah: Array.from({ length: 7 }, (_, i) => `${BASE_GIF_URL}/nyah/${i + 1}.gif`),
  pat: Array.from({ length: 31 }, (_, i) => `${BASE_GIF_URL}/pat/${i + 1}.gif`),
  peek: Array.from({ length: 6 }, (_, i) => `${BASE_GIF_URL}/peek/${i + 1}.gif`),
  pinch: Array.from({ length: 9 }, (_, i) => `${BASE_GIF_URL}/pinch/${i + 1}.gif`),
  pout: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/pout/${i + 1}.gif`),
  sad: Array.from({ length: 5 }, (_, i) => `${BASE_GIF_URL}/sad/${i + 1}.gif`),
  scared: Array.from({ length: 17 }, (_, i) => `${BASE_GIF_URL}/scared/${i + 1}.gif`),
  shout: Array.from({ length: 9 }, (_, i) => `${BASE_GIF_URL}/shout/${i + 1}.gif`),
  shrug: Array.from({ length: 12 }, (_, i) => `${BASE_GIF_URL}/shrug/${i + 1}.gif`),
  shy: Array.from({ length: 13 }, (_, i) => `${BASE_GIF_URL}/shy/${i + 1}.gif`),
  sigh: Array.from({ length: 7 }, (_, i) => `${BASE_GIF_URL}/sigh/${i + 1}.gif`),
  sip: Array.from({ length: 10 }, (_, i) => `${BASE_GIF_URL}/sip/${i + 1}.gif`),
  sleep: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/sleep/${i + 1}.gif`),
  slowclap: Array.from({ length: 3 }, (_, i) => `${BASE_GIF_URL}/slowclap/${i + 1}.gif`),
  smack: Array.from({ length: 16 }, (_, i) => `${BASE_GIF_URL}/smack/${i + 1}.gif`),
  smile: Array.from({ length: 31 }, (_, i) => `${BASE_GIF_URL}/smile/${i + 1}.gif`),
  sneeze: Array.from({ length: 4 }, (_, i) => `${BASE_GIF_URL}/sneeze/${i + 1}.gif`),
  sorry: Array.from({ length: 4 }, (_, i) => `${BASE_GIF_URL}/sorry/${i + 1}.gif`),
  stare: Array.from({ length: 27 }, (_, i) => `${BASE_GIF_URL}/stare/${i + 1}.gif`),
  surprised: Array.from({ length: 14 }, (_, i) => `${BASE_GIF_URL}/surprised/${i + 1}.gif`),
  sweat: Array.from({ length: 4 }, (_, i) => `${BASE_GIF_URL}/sweat/${i + 1}.gif`),
  thumbsup: Array.from({ length: 16 }, (_, i) => `${BASE_GIF_URL}/thumbsup/${i + 1}.gif`),
  tired: Array.from({ length: 12 }, (_, i) => `${BASE_GIF_URL}/tired/${i + 1}.gif`),
  wave: Array.from({ length: 26 }, (_, i) => `${BASE_GIF_URL}/wave/${i + 1}.gif`),
  wink: Array.from({ length: 29 }, (_, i) => `${BASE_GIF_URL}/wink/${i + 1}.gif`),
  woah: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/woah/${i + 1}.gif`),
  yawn: Array.from({ length: 9 }, (_, i) => `${BASE_GIF_URL}/yawn/${i + 1}.gif`),
  yay: Array.from({ length: 7 }, (_, i) => `${BASE_GIF_URL}/yay/${i + 1}.gif`),
  yes: Array.from({ length: 8 }, (_, i) => `${BASE_GIF_URL}/yes/${i + 1}.gif`),
}

export const ACTION_VERBS: Record<string, string> = {
  slap: "slaps", kiss: "kisses", laugh: "laughs at", boot: "kicks", yeet: "yeets",
  tickle: "tickles", hug: "hugs", dap: "daps up", bonk: "bonks", cuddle: "cuddles",
  flirt: "flirts with", poke: "pokes", airkiss: "air kisses", angrystare: "angrily stares at",
  bite: "bites", bleh: "makes a bleh face at", celebrate: "celebrates with",
  cheers: "cheers with", clap: "claps for", confused: "looks confused at",
  cool: "looks cool with", cry: "cries at", dance: "dances with", drool: "drools at",
  evillaugh: "evilly laughs at", facepalm: "facepalms at", handhold: "holds hands with",
  headbang: "headbangs with", lick: "licks", mad: "gets mad at", nervous: "gets nervous around",
  eat: "eats with", boop: "boops", nyah: "nyahs at", pat: "pats", peek: "peeks at",
  pinch: "pinches", pout: "pouts at", sad: "gets sad at", scared: "gets scared at",
  shout: "shouts at", shrug: "shrugs at", shy: "gets shy around", sigh: "sighs at",
  sip: "sips with", sleep: "sleeps with", slowclap: "slow claps for", smack: "smacks",
  smile: "smiles at", sneeze: "sneezes at", sorry: "says sorry to", stare: "stares at",
  surprised: "gets surprised at", sweat: "sweats at", thumbsup: "gives a thumbs up to",
  tired: "gets tired with", wave: "waves at", wink: "winks at", woah: "says woah at",
  yawn: "yawns with", yay: "yays with", yes: "says yes to",
}

const ACTION_SUBTEXT_TEMPLATE: Record<string, string> = {
  slap: "-# {target} got slapped by {author}.", kiss: "-# {target} got kissed by {author}.",
  laugh: "-# {target} laughed at {author}.", boot: "-# {target} got kicked by {author}.",
  yeet: "-# {target} got yeeted by {author}.", tickle: "-# {target} got tickled by {author}.",
  hug: "-# {target} got hugged by {author}.", dap: "-# {target} got dapped by {author}.",
  bonk: "-# {target} got bonked by {author}.", cuddle: "-# {target} got cuddled by {author}.",
  flirt: "-# {target} flirted with {author}.", poke: "-# {target} got poked by {author}.",
  airkiss: "-# {target} got air kissed by {author}.", angrystare: "-# {target} angrily stared at {author}.",
  bite: "-# {target} got bitten by {author}.", bleh: "-# {target} made a bleh face at {author}.",
  celebrate: "-# {target} celebrated with {author}.", cheers: "-# {target} cheered with {author}.",
  clap: "-# {target} clapped for {author}.", confused: "-# {target} looked confused at {author}.",
  cool: "-# {target} looked cool with {author}.", cry: "-# {target} cried at {author}.",
  dance: "-# {target} danced with {author}.", drool: "-# {target} drooled at {author}.",
  evillaugh: "-# {target} evilly laughed at {author}.", facepalm: "-# {target} facepalmed at {author}.",
  handhold: "-# {target} held hands with {author}.", headbang: "-# {target} headbanged with {author}.",
  lick: "-# {target} licked {author}.", mad: "-# {target} got mad at {author}.",
  nervous: "-# {target} got nervous around {author}.", eat: "-# {target} ate with {author}.",
  boop: "-# {target} booped {author}.", nyah: "-# {target} nyah'd at {author}.",
  pat: "-# {target} got patted by {author}.", peek: "-# {target} peeked at {author}.",
  pinch: "-# {target} pinched {author}.", pout: "-# {target} pouted at {author}.",
  sad: "-# {target} got sad at {author}.", scared: "-# {target} got scared at {author}.",
  shout: "-# {target} shouted at {author}.", shrug: "-# {target} shrugged at {author}.",
  shy: "-# {target} got shy around {author}.", sigh: "-# {target} sighed at {author}.",
  sip: "-# {target} sipped with {author}.", sleep: "-# {target} slept with {author}.",
  slowclap: "-# {target} slow clapped for {author}.", smack: "-# {target} smacked {author}.",
  smile: "-# {target} smiled at {author}.", sneeze: "-# {target} sneezed at {author}.",
  sorry: "-# {target} said sorry to {author}.", stare: "-# {target} stared at {author}.",
  surprised: "-# {target} got surprised at {author}.", sweat: "-# {target} sweated at {author}.",
  thumbsup: "-# {target} got a thumbs up from {author}.", tired: "-# {target} got tired with {author}.",
  wave: "-# {target} waved at {author}.", wink: "-# {target} winked at {author}.",
  woah: "-# {target} said woah at {author}.", yawn: "-# {target} yawned with {author}.",
  yay: "-# {target} yay'd with {author}.", yes: "-# {target} said yes to {author}.",
}

function gifFor(action: string): string {
  const list = ACTION_GIFS[action]
  if (!list || !list.length) return ""
  return list[Math.floor(Math.random() * list.length)]
}

export class FunCommands extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0].toLowerCase()
      const target = message.mentions.members?.first()
      const verb = ACTION_VERBS[cmd]
      if (!verb || !target) return
      if (target.id === message.author.id) {
        await message.channel.send({ embeds: [embed("Can't do that", "You can't do that to yourself.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        return
      }
      if (target.user.bot) {
        await message.channel.send({ embeds: [embed("Bots", "Bots don't need that.", { color: DANGER }).toLayout()], allowedMentions: { everyone: false, roles: [], users: false, repliedUser: false } })
        return
      }
      const gifUrl = gifFor(cmd)
      const subtext = ACTION_SUBTEXT_TEMPLATE[cmd]?.replace("{target}", target.toString()).replace("{author}", message.member.displayName) || ""
      const count = await this.bot.db.countFunSlaps(message.guild.id, target.id, cmd)
      const footer = `${target.displayName} got ${cmd === "slap" ? "slapped" : verb} ${count} time${count !== 1 ? "s" : ""}`
      const card = embed(`${message.member.displayName} ${verb} ${target.displayName}.`, `${subtext}\n${footer}`, { color: COLOR })
      if (gifUrl) card.setImage(gifUrl)
      await message.channel.send({ embeds: [card.toLayout()], allowedMentions: { everyone: false, roles: [], users: true, repliedUser: false } })
      await this.bot.db.addFunSlap(message.guild.id, message.author.id, target.id, cmd)
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new FunCommands(bot)
  await cog.setup()
}
