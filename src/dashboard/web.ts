import express from "express"
import session from "express-session"
import path from "path"
import { createDashboardRouter } from "./routes"

export function createDashboardApp(bot: any, db: any): express.Application {
  const app = express()
  app.set("view engine", "ejs")
  app.set("views", path.join(__dirname, "templates"))
  app.use(express.static(path.join(__dirname, "static")))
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

  app.use((req: any, _res: any, next: any) => {
    req.bot = bot
    next()
  })

  app.use("/", createDashboardRouter(bot, db))

  app.get("/health", (_req: any, res: any) => {
    res.json({ status: "ok", bot_ready: bot.isReady?.() })
  })

  return app
}

export function startDashboard(bot: any, db: any, port: number): void {
  const app = createDashboardApp(bot, db)
  app.listen(port, () => {
    console.log(`Dashboard listening on port ${port}`)
  })
}
