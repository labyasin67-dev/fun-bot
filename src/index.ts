import "dotenv/config"
import { Events } from "discord.js"
import express, { Request, Response } from "express"
import session from "express-session"
import { createBot, SocializeBot, registerCog } from "./types"
import { Database } from "./database"
import * as path from "path"
import { createDashboardRouter } from "./dashboard/routes"

const TOKEN = process.env.DISCORD_TOKEN || ""
const DATABASE_URL = process.env.DATABASE_URL || "postgres://postgres:postgres@localhost:5432/funbot"
const PORT = Number(process.env.PORT || 8080)

const ownerIdsRaw = process.env.OWNER_IDS || ""
const ownerIds = new Set<number>()
for (const part of ownerIdsRaw.split(",")) {
  const trimmed = part.trim()
  if (!trimmed) continue
  const n = Number(trimmed)
  if (!isNaN(n)) ownerIds.add(n)
}

const db = new Database(DATABASE_URL)
const bot = createBot(TOKEN, db, ownerIds)

async function loadCogs(): Promise<void> {
  const cogsDir = path.join(__dirname, "cogs")
  const fs = await import("fs")
  const files = fs.readdirSync(cogsDir).filter((f) => f.endsWith(".ts") || f.endsWith(".js"))
  for (const file of files) {
    const name = file.replace(/\.(ts|js)$/, "")
    try {
      const mod = await import(`./cogs/${name}`)
      if (mod && mod.setup) {
        await mod.setup(bot)
        registerCog(bot, name, mod)
        console.log(`Loaded cog: ${name}`)
      }
    } catch (err) {
      console.error(`Failed to load cog ${name}:`, err)
    }
  }
}

async function startDashboard(bot: SocializeBot): Promise<void> {
  const app = express()
  app.set("view engine", "ejs")
  app.set("views", path.join(__dirname, "dashboard", "templates"))
  app.use(express.static(path.join(__dirname, "dashboard", "static")))
  app.use(express.urlencoded({ extended: true }))
  app.use(express.json())

  const sessionSecret = process.env.SESSION_SECRET || require("crypto").randomBytes(32).toString("hex")
  app.use(session({
    secret: sessionSecret,
    name: "funbot_session",
    resave: false,
    saveUninitialized: false,
    cookie: {
      maxAge: 7 * 24 * 60 * 60 * 1000,
      secure: false,
      sameSite: "lax",
    },
  }))

  app.use((req: Request, _res: Response, next) => {
    ;(req as any).bot = bot
    next()
  })

  app.use("/", createDashboardRouter(bot, db))

  app.get("/health", (_req: Request, res: Response) => {
    res.json({ status: "ok", bot_ready: bot.isReady() })
  })

  app.listen(PORT, () => {
    console.log(`Dashboard listening on port ${PORT}`)
  })
}

async function main(): Promise<void> {
  await db.setup()
  await loadCogs()
  await startDashboard(bot)

  bot.on(Events.ClientReady, (c) => {
    console.log(`Logged in as ${c.user.tag} (${c.user.id})`)
    console.log(`Serving ${c.guilds.cache.size} guilds`)
  })

  bot.on(Events.Error, (err) => {
    console.error("Discord error:", err)
  })

  await bot.login(TOKEN)
}

main().catch((err) => {
  console.error("Fatal startup error:", err)
  process.exit(1)
})
