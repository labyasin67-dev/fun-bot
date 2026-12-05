import express from "express"

const NAV_GROUPS: Array<{ group: string; items: Array<{ key: string; label: string; path: string }> }> = [
  { group: "Overview", items: [{ key: "overview", label: "Overview", path: "" }] },
  { group: "Moderation & Safety", items: [
    { key: "moderation", label: "Moderation", path: "/moderation" },
    { key: "alts", label: "Alt detection", path: "/alts" },
    { key: "reports", label: "Reports", path: "/reports" },
    { key: "tickets", label: "Tickets", path: "/tickets" },
    { key: "auditlogs", label: "Audit Logs", path: "/auditlogs" },
  ]},
  { group: "Roles", items: [
    { key: "customroles", label: "Custom Roles", path: "/customroles" },
    { key: "selfroles", label: "Self roles", path: "/selfroles" },
  ]},
  { group: "Community", items: [
    { key: "levels", label: "Levels", path: "/levels" },
    { key: "welcome", label: "Messages", path: "/welcome" },
    { key: "games", label: "Games", path: "/games" },
    { key: "channels", label: "Channels", path: "/channels" },
  ]},
  { group: "Creator Integration", items: [
    { key: "megaphone", label: "Creator Integration", path: "/integrations" },
  ]},
  { group: "Premium & Billing", items: [
    { key: "billing", label: "Billing", path: "/billing" },
  ]},
]

const NAV_ICONS: Record<string, string> = {
  overview: "layout-dashboard",
  moderation: "shield",
  alts: "user-search",
  reports: "flag",
  tickets: "ticket",
  auditlogs: "scroll-text",
  customroles: "palette",
  selfroles: "mouse-pointer-click",
  levels: "trophy",
  welcome: "message-square",
  games: "gamepad-2",
  channels: "hash",
  youtube: "youtube",
  integrations: "youtube",
  twitch: "twitch",
  billing: "credit-card",
  admin: "settings",
  servers: "arrow-left",
}

export function activeLabel(active: string | null): string {
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (item.key === active) return item.label
    }
  }
  return "Menu"
}

export function navList(guild: { id: number; name: string }, active: string | null, isAdmin: boolean, allLabel: string): Array<{ type: string; label?: string; path?: string; key?: string }> {
  const items: Array<{ type: string; label?: string; path?: string; key?: string }> = []
  for (const group of NAV_GROUPS) {
    items.push({ type: "header", label: group.group })
    for (const item of group.items) {
      items.push({ type: "link", key: item.key, label: item.label, path: `/servers/${guild.id}${item.path}` })
    }
  }
  if (isAdmin) {
    items.push({ type: "header", label: "Admin" })
    items.push({ type: "link", label: "Admin", path: "/admin" })
    items.push({ type: "link", label: "Admin settings", path: "/admin-settings" })
    items.push({ type: "link", label: "Coupons", path: "/admin/coupons" })
  }
  items.push({ type: "header", label: "Servers" })
  items.push({ type: "link", label: allLabel, path: "/servers" })
  return items
}

export function icon(key: string, size: number = 16): string {
  return NAV_ICONS[key] || "circle"
}

export function flash(kind: string, message: string): { kind: string; message: string } {
  return { kind, message }
}

export { NAV_GROUPS, NAV_ICONS }
