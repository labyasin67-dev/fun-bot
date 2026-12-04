import { Events, Guild, User, Message, Interaction, ButtonInteraction, StringSelectMenuInteraction, TextChannel } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, DANGER, WARNING, SUCCESS, V2Card, textLayout } from "../utils"
import { MENU_GAMES } from "./banks"
import { gameEmbed, resultEmbed, gameMenuLine, countdownField, withCountdown, clearCountdown, DEFAULT_PLAYERS, gamesMenuEmbed } from "./game_ui"
import { ChannelGame, GameManager, DEFAULT_WIN_XP, launchChannelGame, destUser, endGameMessage, sendDest, awardXp } from "./sessions"
import { mergeCardAndView, mergeCards, actionRow } from "./components_v2"
import { guildAccess, PremiumRequired } from "../premium"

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
  ["Never use social media again", "Never watch another TV series"],
  ["Have a photographic memory", "Be able to forget anything you want"],
  ["Fight 100 duck-sized horses", "Fight one horse-sized duck"],
  ["Always know when someone is lying", "Always get away with lying"],
  ["Be stuck in a game of Monopoly", "Be stuck in a game of Uno"],
  ["Have free Wi-Fi everywhere", "Have free coffee everywhere"],
  ["Only be able to whisper", "Only be able to shout"],
  ["Explore the deep ocean", "Explore outer space"],
  ["Lose all your photos", "Lose all your saved chats"],
  ["Be slightly too hot all the time", "Be slightly too cold all the time"],
  ["Have a dragon", "Have a unicorn"],
  ["Go without your phone for a month", "Go without dessert for a year"],
  ["Always have to sing instead of speak", "Always have to dance into every room"],
  ["Read minds", "See 10 minutes into the future"],
  ["Have a house with a cinema", "Have a house with a pool"],
  ["Never have to sleep", "Never have to eat"],
  ["Be the funniest person in the room", "Be the smartest person in the room"],
  ["Time travel to the past", "Time travel to the future"],
  ["Have a pause button for other people", "Have a skip button for awkward moments"],
  ["Only eat pizza for a year", "Only eat burgers for a year"],
  ["Have super strength", "Have super speed"],
  ["Live without air conditioning", "Live without heating"],
  ["Be able to teleport", "Be able to clone yourself"],
  ["Win $10,000 now", "Have a 10% chance of winning $1,000,000"],
  ["Have your dream job with average pay", "Have a boring job with huge pay"],
  ["Never be able to use a voice chat again", "Never be able to type in chat again"],
  ["Always have perfect timing", "Always have perfect luck"],
  ["Be great at every game", "Be great at every instrument"],
  ["Have dinner with your favourite celebrity", "Have dinner with your future self"],
  ["Keep your current friends and never make new ones", "Make new friends but forget your current ones"],
]

const TRUTHS: string[] = [
  "What's the most embarrassing thing that's happened to you in a voice chat?",
  "What's a nickname you secretly don't mind?",
  "What's your most-used emoji and why?",
  "What's a song you have on repeat that you'd be shy to admit?",
  "What's the last thing you searched for?",
  "Who in this server would you want as a teammate in a game, and why?",
  "What's a habit you're trying to break?",
  "What's the worst fashion choice you've ever made?",
  "If you had to delete one app from your phone forever, which would it be?",
  "What's a random skill you're surprisingly good at?",
  "What's your go-to comfort food?",
  "What's a hill you'll die on, even if it's silly?",
  "What's the last compliment you received that stuck with you?",
  "What's something you believed for way too long as a kid?",
  "What's your most controversial food opinion?",
  "If you could swap lives with someone in this server for a day, who would it be?",
  "What's a show you started and never finished?",
  "What's your most-used Discord feature?",
  "What's the weirdest dream you can remember?",
  "What's a hobby you dropped and kind of miss?",
  "What's your favourite way to spend a Sunday?",
  "What's something that always makes you laugh?",
  "What's a small thing that instantly improves your day?",
  "What's the last game you rage-quit?",
  "What's a talent you wish you had?",
  "What's your most unpopular opinion about a popular game or show?",
  "What's the kindest thing a stranger has done for you?",
  "What's a goal you're working on right now?",
  "If you had to eat one meal for the rest of the week, what would it be?",
  "What's a word or phrase you say way too often?",
  "What's the best DM you've ever received (keep it PG)?",
  "What's something you collect, even a little?",
  "What's a place you want to visit this year?",
  "What's your favourite voice-chat memory?",
  "What's a compliment you wish people gave you more often?",
]

const DARES: string[] = [
  "Send a message using only emojis and make the others guess what it means.",
  "Change your nickname to something the last person who talked chooses (for 10 minutes).",
  "Do your best impression of another member (no being mean).",
  "Type your next three messages in all caps.",
  "Post a voice-message style sentence in text, full of ums and pauses.",
  "Compliment three people in this channel.",
  "Talk in rhymes for the next five minutes.",
  "Share a fun fact about yourself that nobody here knows.",
  "Use a random reaction on the next 5 messages you see.",
  "Write a 2-line advertisement selling an everyday object as if it's legendary loot.",
  "Make up a dramatic backstory for your profile picture.",
  "Send a tongue twister and challenge someone to say it out loud in VC.",
  "Talk like a sports commentator about whatever is happening in chat.",
  "Start a countdown from 10 as if something huge is about to happen.",
  "Ask someone a would-you-rather you invented on the spot.",
  "Give the group a 30-second pep talk.",
  "Use only questions for your next five messages.",
  "Recommend a song and explain it in exactly one sentence.",
  "Create a new inside joke in one message and try to make it stick.",
  "Pretend you're a greeter at the server door and welcome everyone again.",
  "Share your current song or the last song you played.",
  "Describe your day as a movie trailer.",
  "Let the group pick a word you have to sneak into your next three messages.",
  "Do a dramatic reading of the last message in the channel.",
  "Invent a mini rule for the next 10 minutes of chat and enforce it kindly.",
  "Send a motivational quote you just made up.",
  "Draw an ASCII animal and post it.",
  "Rate the last game, song or show you enjoyed, out of 10, and defend the score.",
  "Start a one-minute story and let the next person continue it.",
  "Tell the group what your role or colour would be if this server were a game class.",
  "Speak only in movie titles (or close enough) for three messages.",
  "Give someone a mock award with a made-up category.",
  "Write a haiku about voice chat.",
  "Challenge someone to rock-paper-scissors with `.rps`.",
  "Post your best (harmless) pickup line for a video game item.",
]

const FALLBACK_TRIVIA: Array<{ q: string; correct: string; wrong: string[] }> = [
  { q: "What is the capital of Australia?", correct: "Canberra", wrong: ["Sydney", "Melbourne", "Perth"] },
  { q: "How many players are on the field for one side in a game of soccer?", correct: "11", wrong: ["10", "9", "12"] },
  { q: "Which planet is known as the Red Planet?", correct: "Mars", wrong: ["Venus", "Jupiter", "Mercury"] },
  { q: "What year did Discord officially launch?", correct: "2015", wrong: ["2013", "2016", "2014"] },
  { q: "In rock-paper-scissors, what beats paper?", correct: "Scissors", wrong: ["Rock", "Paper", "Lizard"] },
  { q: "How many minutes are in a full day?", correct: "1440", wrong: ["1400", "1600", "1240"] },
  { q: "Which ocean is the largest?", correct: "Pacific", wrong: ["Atlantic", "Indian", "Arctic"] },
  { q: "What is the chemical symbol for gold?", correct: "Au", wrong: ["Ag", "Gd", "Go"] },
  { q: "Who painted the Mona Lisa?", correct: "Leonardo da Vinci", wrong: ["Michelangelo", "Van Gogh", "Picasso"] },
  { q: "What is the smallest prime number?", correct: "2", wrong: ["1", "3", "0"] },
  { q: "Which country is home to the kangaroo?", correct: "Australia", wrong: ["New Zealand", "South Africa", "Brazil"] },
  { q: "How many keys does a standard piano have?", correct: "88", wrong: ["76", "100", "64"] },
  { q: "What does CPU stand for?", correct: "Central Processing Unit", wrong: ["Computer Power Unit", "Central Program Utility", "Core Processing Upgrade"] },
  { q: "Which Shakespeare play features the characters Romeo and Juliet?", correct: "Romeo and Juliet", wrong: ["Hamlet", "Macbeth", "Othello"] },
  { q: "What is the fastest land animal?", correct: "Cheetah", wrong: ["Lion", "Pronghorn", "Greyhound"] },
  { q: "How many sides does a hexagon have?", correct: "6", wrong: ["5", "7", "8"] },
  { q: "Which gas do plants absorb from the air?", correct: "Carbon dioxide", wrong: ["Oxygen", "Nitrogen", "Helium"] },
  { q: "What is the largest mammal?", correct: "Blue whale", wrong: ["Elephant", "Giraffe", "Orca"] },
  { q: "In which sport would you perform a slam dunk?", correct: "Basketball", wrong: ["Volleyball", "Tennis", "Rugby"] },
  { q: "What's the name of the 0 point of temperature in Celsius, in terms of water?", correct: "Freezing point of water", wrong: ["Boiling point of water", "Absolute zero", "Room temperature"] },
]

function _rpsResult(a: string, b: string): number {
  if (a === b) return 0
  const wins: Record<string, string> = { rock: "scissors", paper: "rock", scissors: "paper" }
  return wins[a] === b ? 1 : -1
}

function _memberName(user: any): string {
  return user?.displayName || user?.username || "Unknown"
}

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
        else if (_rpsResult(userChoice, botChoice) === 1) {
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
