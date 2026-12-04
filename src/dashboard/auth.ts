import { Request, Response, NextFunction } from "express"
import session from "express-session"

export interface DashboardUser {
  id: string
  username: string
  avatar?: string
}

export interface DashboardGuild {
  id: string
  name: string
  icon?: string
  permissions: number
  owner: boolean
}

export function currentUser(req: Request): DashboardUser | null {
  return (req.session as any).user ?? null
}

export function requireUser(req: Request, res: Response, next?: NextFunction): DashboardUser | null {
  const user = currentUser(req)
  if (!user) {
    res.redirect(`/login?next=${encodeURIComponent(req.url)}`)
    return null
  }
  return user
}

export function canManageGuild(req: Request, guildId: number): boolean {
  const user = currentUser(req)
  if (!user) return false
  const guilds = (req.session as any).guilds || []
  return guilds.some((g: any) => String(g.id) === String(guildId))
}

export function ensureCsrf(req: Request): string {
  let token = (req.session as any).csrf_token
  if (!token) {
    token = require("crypto").randomBytes(32).toString("hex")
    ;(req.session as any).csrf_token = token
  }
  return token
}

export function requireCsrf(req: Request): void {
  const token = (req.body as any)?.csrf_token
  const sessionToken = (req.session as any).csrf_token
  if (!token || token !== sessionToken) {
    const err: any = new Error("Invalid or missing CSRF token")
    err.status = 403
    throw err
  }
}

export function flash(req: Request, kind: string, message: string): void {
  const items: Array<{ kind: string; message: string }> = (req.session as any).flash || []
  items.push({ kind, message })
  ;(req.session as any).flash = items
}

export function popFlash(req: Request): Array<{ kind: string; message: string }> {
  const items: Array<{ kind: string; message: string }> = (req.session as any).flash || []
  ;(req.session as any).flash = []
  return items
}

export function avatarUrl(user: DashboardUser | null): string {
  if (!user) return ""
  if (user.avatar && user.id) return `https://cdn.discordapp.com/avatars/${user.id}/${user.avatar}.png?size=64`
  return "https://cdn.discordapp.com/embed/avatars/0.png"
}

export function dashboardUrl(): string {
  return process.env.DASHBOARD_URL || "http://localhost:8080"
}
