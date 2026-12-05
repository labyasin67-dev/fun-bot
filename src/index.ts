import "dotenv/config"
import { Events, ActivityType } from "discord.js"
import express, { Request, Response } from "express"
import session from "express-session"
import * as fs from "fs"
import * as path from "path"
import { createBot, SocializeBot, registerCog } from "./types"
import { Database } from "./database"
import { ownerIdsFromEnv, PremiumRequired } from "./premium"
import { createDashboardRouter } from "./dashboard/routes"
import { ensureStripePricesForDb, loadStripeCredentials } from "./stripe_billing"

const TOKEN = process.env.DISCORD_TOKEN || ""
const DATABASE_URL = process.env.DATABASE_URL || "postgres://postgres:postgres@localhost:5432/funbot"
const PORT = Number(process.env.PORT || 8080)
const DATA_DIR = process.env.DATA_DIR || "./data"

const ownerIds = ownerIdsFromEnv()
const db = new Database(DATABASE_URL)
const bot = createBot(TOKEN, db, ownerIds)
bot.setMaxListeners(0)

async function ensureDataDir(): Promise<void> {
  const dir = path.resolve(DATA_DIR)
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true })
}

async function loadCogs(): Promise<void> {
  const cogsDir = path.join(__dirname, "cogs")
  const files = fs.readdirSync(cogsDir).filter((f) => (f.endsWith(".ts") || f.endsWith(".js")) && !f.endsWith(".d.ts"))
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
  await ensureDataDir()
  await db.setup()

  // Load owner IDs from env and Discord app info
  try {
    const info = await bot.application?.fetch()
    if (info?.owner) ownerIds.add(Number(info.owner.id))
  } catch {
    console.error("Could not fetch the application owner id")
  }
  bot.ownerIds = ownerIds
  bot.appOwnerIds = new Set(ownerIds)
  console.log(`Premium admin owners loaded: ${ownerIds.size} id(s)`)

  // Bootstrap Stripe prices
  bot.stripePrices = {}
  let stripeCreds: any = null
  try {
    stripeCreds = await loadStripeCredentials(db)
  } catch {
    stripeCreds = null
  }
  if (stripeCreds === null) {
    console.info("Stripe is not connected; /pricing will show payments unavailable until the owner connects Stripe in /admin")
  } else {
    bot.stripeCredentials = stripeCreds
    try {
      bot.stripePrices = await ensureStripePricesForDb(stripeCreds)
      console.info("Stripe prices are ready")
    } catch {
      console.error("Could not ensure Stripe prices; checkout will stay unavailable")
    }
  }

  await loadCogs()
  await startDashboard(bot)

  bot.on(Events.ClientReady, async (c) => {
    console.log(`Logged in as ${c.user.tag} (${c.user.id})`)
    console.log(`Serving ${c.guilds.cache.size} guilds`)

    // Initial premium grants
    if (!(bot as any)._initialPremiumGranted) {
      let granted = 0
      for (const guild of c.guilds.cache.values()) {
        const gid = Number(guild.id)
        if (await db.hasInitialGuildGrant(gid)) continue
        await db.addPremiumGrant({
          grantType: "guild",
          guildId: gid,
          expiresAt: null,
          note: "initial",
          grantedBy: null,
        })
        granted++
      }
      ;(bot as any)._initialPremiumGranted = true
      console.log(`Granted initial lifetime premium to ${granted} server(s)`)
    }

    try {
      const synced = await c.application?.commands?.set([])
      console.log(`Synced app commands`)
    } catch {
      console.error("Failed to sync application commands")
    }

    await c.user?.setPresence?.({
      activities: [{ type: ActivityType.Playing, name: ".games | /help" }],
      status: "online",
    })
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
