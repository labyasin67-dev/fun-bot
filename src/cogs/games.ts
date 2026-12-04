import { Events, Guild, User } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, SUCCESS, WARNING } from "../utils"
import { MENU_GAMES } from "./banks"

const WYR_QUESTIONS: Array<[string, string]> = [
  ["Be able to fly", "Be able to turn invisible"],
  ["Have a personal chef", "Have a personal chauffeur"],
  ["Live without music", "Live without movies"],
  ["Always be 10 minutes late", "Always be 20 minutes early"],
  ["Have unlimited takeaway", "Have unlimited first-class travel"],
  ["Be able to speak every language", "Be able to talk to animals"],
  ["Give up sweets forever", "Give up savoury snacks forever"],
  ["Have a rewind button for your life", "Have a pause button for your life"],
  ["Be famous for a talent you don't have", "Be unknown for a talent you do have"],
  ["Live in a big city", "Live in a quiet coastal town"],
]

const TRUTHS: string[] = [
  "What's the most embarrassing thing that's happened to you in a voice chat?",
  "What's a nickname you secretly don't mind?",
  "What's your most-used emoji and why?",
]

const DARES: string[] = [
  "Send a message using only emojis and make the others guess what it means.",
  "Change your nickname to something the last person who talked chooses (for 10 minutes).",
  "Do your best impression of another member (no being mean).",
]

const FALLBACK_TRIVIA: Array<{ q: string; correct: string; wrong: string[] }> = [
  { q: "What is the capital of Australia?", correct: "Canberra", wrong: ["Sydney", "Melbourne", "Perth"] },
  { q: "Which planet is known as the Red Planet?", correct: "Mars", wrong: ["Venus", "Jupiter", "Mercury"] },
  { q: "How many sides does a hexagon have?", correct: "6", wrong: ["5", "7", "8"] },
]

export class Games extends BaseCog {
  setup(): void {
    this.bot.on(Events.MessageCreate, async (message: any) => {
      if (!message.content.startsWith(".game")) return
      if (!message.guild || !message.member) return
      const args = message.content.slice(1).split(/\s+/)
      const cmd = args[0]
      if (cmd === "rps") {
        const target = message.mentions.members?.first()
        const botChoice = ["rock", "paper", "scissors"][Math.floor(Math.random() * 3)]
        const userChoice = args.slice(1).join(" ").toLowerCase()
        if (!["rock", "paper", "scissors"].includes(userChoice)) {
          await message.channel.send({ embeds: [embed("Rock Paper Scissors", "Pick rock, paper, or scissors: `.rps rock`", { color: COLOR }).toEmbed()] })
          return
        }
        let result: string
        if (userChoice === botChoice) result = `It's a draw! We both picked **${userChoice}**.`
        else if ((userChoice === "rock" && botChoice === "scissors") || (userChoice === "paper" && botChoice === "rock") || (userChoice === "scissors" && botChoice === "paper")) {
          result = `You win! You picked **${userChoice}**, I picked **${botChoice}**.`
        } else {
          result = `You lose! You picked **${userChoice}**, I picked **${botChoice}**.`
        }
        if (target) {
          await message.channel.send({ embeds: [embed("Rock Paper Scissors", `${message.member.displayName} challenged ${target.displayName}!`, { color: COLOR }).toEmbed()] })
        } else {
          await message.channel.send({ embeds: [embed("Rock Paper Scissors", result, { color: SUCCESS }).toEmbed()] })
        }
      } else if (cmd === "wyr") {
        const [a, b] = WYR_QUESTIONS[Math.floor(Math.random() * WYR_QUESTIONS.length)]
        await message.channel.send({ embeds: [embed("Would You Rather...", `**A:** ${a}\n\n**B:** ${b}`, { color: COLOR }).toEmbed()] })
      } else if (cmd === "tod") {
        const target = message.mentions.members?.first() || message.member
        const type = args[1]?.toLowerCase() === "dare" ? "Dare" : "Truth"
        const text = type === "Truth" ? TRUTHS[Math.floor(Math.random() * TRUTHS.length)] : DARES[Math.floor(Math.random() * DARES.length)]
        await message.channel.send({ embeds: [embed(`${type} for ${target.displayName}`, text, { color: COLOR }).toEmbed()] })
      } else if (cmd === "truth") {
        const target = message.mentions.members?.first() || message.member
        await message.channel.send({ embeds: [embed(`Truth for ${target.displayName}`, TRUTHS[Math.floor(Math.random() * TRUTHS.length)], { color: COLOR }).toEmbed()] })
      } else if (cmd === "dare") {
        const target = message.mentions.members?.first() || message.member
        await message.channel.send({ embeds: [embed(`Dare for ${target.displayName}`, DARES[Math.floor(Math.random() * DARES.length)], { color: COLOR }).toEmbed()] })
      } else if (cmd === "eightball" || cmd === "8ball") {
        const question = args.slice(1).join(" ") || "The 8-ball says:"
        const answer = require("./banks").EIGHTBALL[Math.floor(Math.random() * require("./banks").EIGHTBALL.length)]
        await message.channel.send({ embeds: [embed("8-ball", `**${question}**\n\n${answer}`, { color: COLOR }).toEmbed()] })
      } else if (cmd === "setcounting") {
        if (!message.member.permissions.has("ManageGuild")) return
        const channel = message.mentions.channels.first()
        if (!channel) {
          await this.bot.db.setFeatureChannel(message.guild.id, "counting", null)
          await message.channel.send({ embeds: [embed("Counting disabled", "I won't look for a counting channel any more.").toEmbed()] })
          return
        }
        await this.bot.db.setFeatureChannel(message.guild.id, "counting", channel.id)
        await message.channel.send({ embeds: [embed("Counting channel set", `Start at **1** in ${channel.toString()}.`).toEmbed()] })
      } else if (cmd === "gamesrole") {
        if (!message.member.permissions.has("ManageGuild")) return
        const raw = args.slice(1).join(" ").trim()
        if (raw.toLowerCase() === "none") {
          await this.bot.db.setGameSettings(message.guild.id, { clear_required_role: true })
          await message.channel.send({ embeds: [embed("Games open to everyone", "Anyone can play games.", { color: SUCCESS }).toEmbed()] })
          return
        }
        const role = message.mentions.roles.first()
        if (!role) {
          await message.channel.send({ embeds: [embed("Invalid role", "Mention a role (e.g. `.gamesrole @Gamers`) or type `.gamesrole none`.", { color: DANGER }).toEmbed()] })
          return
        }
        await this.bot.db.setGameSettings(message.guild.id, { required_role_id: role.id })
        await message.channel.send({ embeds: [embed("Games role set", `Only ${role.toString()}, server admins, and the server owner can play games.`, { color: SUCCESS }).toEmbed()] })
      } else if (cmd === "endgame" || cmd === "stopgame") {
        const game = this.bot.gameSessions?.get(message.channel.id)
        if (!game) {
          await message.channel.send({ embeds: [embed("No game running", "There's no game to end in this channel.", { color: DANGER }).toEmbed()] })
          return
        }
        await game.finish()
        await message.channel.send({ embeds: [embed("Game ended", "The channel is free — you can start a new game.", { color: SUCCESS }).toEmbed()] })
      } else if (cmd === "trivia") {
        const item = require("./banks").getTriviaFallback()
        const options = [...item.wrong, item.correct].sort(() => Math.random() - 0.5)
        const opts = options.map((o, i) => `${String.fromCharCode(65 + i)}. ${o}`).join("\n")
        await message.channel.send({ embeds: [embed("Trivia", `${item.q}\n\n${opts}`, { color: COLOR }).toEmbed()] })
      } else {
        const available = MENU_GAMES.map((g) => `• .${g[0]} — ${g[2]}`).join("\n")
        await message.channel.send({ embeds: [embed("Games", available, { color: COLOR }).toEmbed()] })
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Games(bot)
  await cog.setup()
}
