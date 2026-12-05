import { Pool, PoolClient, QueryResult } from "pg"

export interface DatabaseRow {
  [key: string]: any
}

export class Database {
  private pool: Pool

  constructor(connectionString: string) {
    this.pool = new Pool({
      connectionString,
      max: 20,
      idleTimeoutMillis: 30000,
      connectionTimeoutMillis: 5000,
    })
  }

  async setup(): Promise<void> {
    const client = await this.pool.connect()
    try {
      await client.query(SCHEMA)
      await this._migrateFeatureChannels(client)
      await this._migrateAltFlags(client)
      await this._migrateGuildSettingsColumns(client)
      await this._migrateCustomRolesColumns(client)
      await this._migrateReportColumns(client)
      await this._migrateFunSlapsColumns(client)
      await this._migrateQuotesColumns(client)
      await this._migrateAnonSettingsColumns(client)
      await client.query("COMMIT")
    } finally {
      client.release()
    }
  }

  async close(): Promise<void> {
    await this.pool.end()
  }

  async query(text: string, params?: any[]): Promise<QueryResult> {
    return this.pool.query(text, params)
  }

  // --- guild settings ---

  async getSettings(guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM guild_settings WHERE guild_id = $1", [guildId])
    return res.rows[0] ?? null
  }

  async ensureSettings(guildId: number): Promise<DatabaseRow> {
    let row = await this.getSettings(guildId)
    if (row === null) {
      await this.query("INSERT INTO guild_settings (guild_id) VALUES ($1)", [guildId])
      row = await this.getSettings(guildId)
      if (row === null) throw new Error("Failed to create guild settings")
    }
    return row
  }

  async updateSettings(guildId: number, fields: Record<string, any>): Promise<void> {
    await this.ensureSettings(guildId)
    if (!fields || Object.keys(fields).length === 0) return
    const cols = Object.keys(fields).map((k) => `${k} = $${Object.keys(fields).indexOf(k) + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE guild_settings SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
  }

  // --- members / XP ---

  async getMember(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM members WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows[0] ?? null
  }

  async ensureMember(guildId: number, userId: number): Promise<DatabaseRow> {
    let row = await this.getMember(guildId, userId)
    if (row === null) {
      await this.query("INSERT INTO members (guild_id, user_id) VALUES ($1, $2)", [guildId, userId])
      row = await this.getMember(guildId, userId)
      if (row === null) throw new Error("Failed to create member row")
    }
    return row
  }

  async addXp(guildId: number, userId: number, amount: number, messageTs?: number): Promise<[number, number]> {
    await this.ensureMember(guildId, userId)
    const row = await this.getMember(guildId, userId)
    const old = Number(row?.xp ?? 0)
    if (messageTs !== undefined) {
      await this.query(
        "UPDATE members SET xp = xp + $1, last_message_xp = $2 WHERE guild_id = $3 AND user_id = $4",
        [amount, messageTs / 1000, guildId, userId],
      )
    } else {
      await this.query("UPDATE members SET xp = xp + $1 WHERE guild_id = $2 AND user_id = $3", [amount, guildId, userId])
    }
    return [old, old + amount]
  }

  async addVoiceXpAndSeconds(guildId: number, userId: number, xpAmount: number, seconds: number): Promise<[number, number]> {
    await this.ensureMember(guildId, userId)
    const row = await this.getMember(guildId, userId)
    const old = Number(row?.xp ?? 0)
    await this.query(
      "UPDATE members SET xp = xp + $1, voice_seconds = voice_seconds + $2 WHERE guild_id = $3 AND user_id = $4",
      [xpAmount, seconds, guildId, userId],
    )
    return [old, old + xpAmount]
  }

  async setXp(guildId: number, userId: number, xp: number): Promise<[number, number]> {
    await this.ensureMember(guildId, userId)
    const row = await this.getMember(guildId, userId)
    const old = Number(row?.xp ?? 0)
    const newXp = Math.max(0, Math.floor(xp))
    await this.query("UPDATE members SET xp = $1 WHERE guild_id = $2 AND user_id = $3", [newXp, guildId, userId])
    return [old, newXp]
  }

  async addVoiceSeconds(guildId: number, userId: number, seconds: number): Promise<number> {
    await this.ensureMember(guildId, userId)
    await this.query("UPDATE members SET voice_seconds = voice_seconds + $1 WHERE guild_id = $2 AND user_id = $3", [seconds, guildId, userId])
    const row = await this.getMember(guildId, userId)
    return Number(row?.voice_seconds ?? 0)
  }

  async topXp(guildId: number, limit = 10): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM members WHERE guild_id = $1 ORDER BY xp DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  async topVoice(guildId: number, limit = 10): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM members WHERE guild_id = $1 ORDER BY voice_seconds DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  async xpTotals(guildId: number): Promise<[number, number]> {
    const res = await this.query("SELECT COUNT(*) AS cnt, COALESCE(SUM(xp), 0) AS total FROM members WHERE guild_id = $1", [guildId])
    const row = res.rows[0]
    return [Number(row.cnt), Number(row.total)]
  }

  async resetGuildXp(guildId: number): Promise<[number, number]> {
    const [members, total] = await this.xpTotals(guildId)
    await this.query("UPDATE members SET xp = 0 WHERE guild_id = $1", [guildId])
    return [members, total]
  }

  async xpRank(guildId: number, userId: number): Promise<number> {
    const res = await this.query(
      `SELECT 1 + COUNT(*) AS rank FROM members WHERE guild_id = $1 AND xp > COALESCE((SELECT xp FROM members WHERE guild_id = $1 AND user_id = $2), 0)`,
      [guildId, userId],
    )
    return Number(res.rows[0]?.rank ?? 1)
  }

  async voiceRank(guildId: number, userId: number): Promise<number> {
    const res = await this.query(
      `SELECT 1 + COUNT(*) AS rank FROM members WHERE guild_id = $1 AND voice_seconds > COALESCE((SELECT voice_seconds FROM members WHERE guild_id = $1 AND user_id = $2), 0)`,
      [guildId, userId],
    )
    return Number(res.rows[0]?.rank ?? 1)
  }

  // --- level roles ---

  async setLevelRole(guildId: number, level: number, roleId: number): Promise<void> {
    await this.query(
      `INSERT INTO level_roles (guild_id, level, role_id) VALUES ($1, $2, $3)
       ON CONFLICT (guild_id, level) DO UPDATE SET role_id = EXCLUDED.role_id`,
      [guildId, level, roleId],
    )
  }

  async removeLevelRole(guildId: number, level: number): Promise<boolean> {
    const res = await this.query("DELETE FROM level_roles WHERE guild_id = $1 AND level = $2", [guildId, level])
    return (res.rowCount ?? 0) > 0
  }

  async levelRoles(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM level_roles WHERE guild_id = $1 ORDER BY level ASC", [guildId])
    return res.rows
  }

  // --- self roles ---

  async addSelfRole(guildId: number, roleId: number, label: string, emoji: string | null): Promise<void> {
    const res = await this.query("SELECT COALESCE(MAX(sort_order), 0) + 1 AS n FROM self_roles WHERE guild_id = $1", [guildId])
    const order = Number(res.rows[0]?.n ?? 1)
    await this.query(
      `INSERT INTO self_roles (guild_id, role_id, label, emoji, sort_order) VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (guild_id, role_id) DO UPDATE SET label = EXCLUDED.label, emoji = EXCLUDED.emoji`,
      [guildId, roleId, label, emoji, order],
    )
  }

  async removeSelfRole(guildId: number, roleId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM self_roles WHERE guild_id = $1 AND role_id = $2", [guildId, roleId])
    return (res.rowCount ?? 0) > 0
  }

  async selfRoles(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM self_roles WHERE guild_id = $1 ORDER BY sort_order ASC", [guildId])
    return res.rows
  }

  // --- temp voice ---

  async addTempVoice(channelId: number, guildId: number, ownerId: number, panelMessageId: number | null): Promise<void> {
    await this.query(
      `INSERT INTO temp_voice (channel_id, guild_id, owner_id, panel_message_id) VALUES ($1, $2, $3, $4)
       ON CONFLICT (channel_id) DO UPDATE SET owner_id = EXCLUDED.owner_id, panel_message_id = EXCLUDED.panel_message_id`,
      [channelId, guildId, ownerId, panelMessageId],
    )
  }

  async getTempVoice(channelId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM temp_voice WHERE channel_id = $1", [channelId])
    return res.rows[0] ?? null
  }

  async tempVoiceForOwner(guildId: number, ownerId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM temp_voice WHERE guild_id = $1 AND owner_id = $2", [guildId, ownerId])
    return res.rows[0] ?? null
  }

  async setTempOwner(channelId: number, ownerId: number): Promise<void> {
    await this.query("UPDATE temp_voice SET owner_id = $1 WHERE channel_id = $2", [ownerId, channelId])
  }

  async setTempLocked(channelId: number, locked: boolean): Promise<void> {
    await this.query("UPDATE temp_voice SET locked = $1 WHERE channel_id = $2", [locked ? 1 : 0, channelId])
  }

  async setPanelMessage(channelId: number, messageId: number): Promise<void> {
    await this.query("UPDATE temp_voice SET panel_message_id = $1 WHERE channel_id = $2", [messageId, channelId])
  }

  async deleteTempVoice(channelId: number): Promise<void> {
    await this.query("DELETE FROM temp_voice WHERE channel_id = $1", [channelId])
  }

  async allTempVoice(guildId?: number): Promise<DatabaseRow[]> {
    if (guildId === undefined) {
      const res = await this.query("SELECT * FROM temp_voice")
      return res.rows
    }
    const res = await this.query("SELECT * FROM temp_voice WHERE guild_id = $1", [guildId])
    return res.rows
  }

  // --- warnings ---

  async addWarning(guildId: number, userId: number, moderatorId: number, reason: string | null): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at) VALUES ($1, $2, $3, $4, $5) RETURNING id",
      [guildId, userId, moderatorId, reason, now],
    )
    return Number(res.rows[0].id)
  }

  async getWarnings(guildId: number, userId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM warnings WHERE guild_id = $1 AND user_id = $2 ORDER BY created_at ASC", [guildId, userId])
    return res.rows
  }

  async clearWarnings(guildId: number, userId: number, removedBy: number, removedByName: string | null, userName: string | null, removalReason: string | null): Promise<number> {
    const rows = await this.getWarnings(guildId, userId)
    for (const row of rows) {
      await this._insertWarningRemoval(row, { removedBy, removedByName, userName, removalReason })
    }
    const res = await this.query("DELETE FROM warnings WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return Number(res.rowCount ?? 0)
  }

  async deleteWarning(guildId: number, userId: number, warningId: number, removedBy: number, removedByName: string | null, userName: string | null, removalReason: string | null): Promise<boolean> {
    const rows = await this.getWarnings(guildId, userId)
    const row = rows.find((r) => Number(r.id) === warningId)
    if (!row) return false
    await this._insertWarningRemoval(row, { removedBy, removedByName, userName, removalReason })
    const res = await this.query("DELETE FROM warnings WHERE guild_id = $1 AND user_id = $2 AND id = $3", [guildId, userId, warningId])
    return (res.rowCount ?? 0) > 0
  }

  async deleteLatestWarning(guildId: number, userId: number, removedBy: number, removedByName: string | null, userName: string | null, removalReason: string | null): Promise<DatabaseRow | null> {
    const rows = await this.getWarnings(guildId, userId)
    if (!rows.length) return null
    const latest = rows[rows.length - 1]
    const ok = await this.deleteWarning(guildId, userId, Number(latest.id), removedBy, removedByName, userName, removalReason)
    return ok ? latest : null
  }

  async listWarningRemovals(guildId: number, limit = 80): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM warning_removals WHERE guild_id = $1 ORDER BY removed_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  private async _insertWarningRemoval(row: DatabaseRow, opts: { removedBy: number; removedByName: string | null; userName: string | null; removalReason: string | null }): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO warning_removals (guild_id, warning_id, user_id, user_name, original_reason, removed_by, removed_by_name, removal_reason, removed_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)`,
      [row.guild_id, row.id, row.user_id, opts.userName, row.reason, opts.removedBy, opts.removedByName, opts.removalReason, now],
    )
  }

  // --- feature channels ---

  async getFeatureChannels(guildId: number, feature: string): Promise<number[]> {
    const res = await this.query("SELECT channel_id FROM guild_channels WHERE guild_id = $1 AND feature = $2 ORDER BY rowid", [guildId, feature])
    let ids = res.rows.map((r) => Number(r.channel_id))
    if (ids.length > 0) return ids
    // Fallback to legacy columns
    const FEATURE_SETTINGS_COLUMN: Record<string, string> = {
      welcome: "welcome_channel_id",
      levelups: "levelup_channel_id",
      counting: "counting_channel_id",
    }
    if (feature in FEATURE_SETTINGS_COLUMN) {
      const settings = await this.getSettings(guildId)
      const col = FEATURE_SETTINGS_COLUMN[feature]
      if (settings && settings[col]) {
        const channelId = Number(settings[col])
        await this.query("INSERT OR IGNORE INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, $2, $3)", [guildId, feature, channelId])
        return [channelId]
      }
    }
    if (feature === "alts") {
      const cfg = await this.getAltConfig(guildId)
      if (cfg && cfg.log_channel_id) {
        const channelId = Number(cfg.log_channel_id)
        await this.query("INSERT OR IGNORE INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, $2, $3)", [guildId, feature, channelId])
        return [channelId]
      }
    }
    return []
  }

  async getFeatureChannel(guildId: number, feature: string): Promise<number | null> {
    const channels = await this.getFeatureChannels(guildId, feature)
    return channels[0] ?? null
  }

  async listFeatureChannels(guildId: number): Promise<Record<string, number[]>> {
    const res = await this.query("SELECT feature, channel_id FROM guild_channels WHERE guild_id = $1 ORDER BY feature", [guildId])
    const out: Record<string, number[]> = {}
    for (const row of res.rows) {
      if (!out[row.feature]) out[row.feature] = []
      out[row.feature].push(Number(row.channel_id))
    }
    return out
  }

  async setFeatureChannel(guildId: number, feature: string, channelId: number | null): Promise<void> {
    await this.query("DELETE FROM guild_channels WHERE guild_id = $1 AND feature = $2", [guildId, feature])
    if (channelId !== null) {
      await this.query("INSERT INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, $2, $3)", [guildId, feature, channelId])
    }
    const FEATURE_SETTINGS_COLUMN: Record<string, string> = {
      welcome: "welcome_channel_id",
      levelups: "levelup_channel_id",
      counting: "counting_channel_id",
    }
    if (feature in FEATURE_SETTINGS_COLUMN) {
      await this.updateSettings(guildId, { [FEATURE_SETTINGS_COLUMN[feature]]: channelId })
    }
    if (feature === "alts") {
      await this._upsertAltConfig(guildId, { log_channel_id: channelId })
    }
  }

  async addFeatureChannel(guildId: number, feature: string, channelId: number): Promise<boolean> {
    const existing = await this.query("SELECT 1 FROM guild_channels WHERE guild_id = $1 AND feature = $2 AND channel_id = $3", [guildId, feature, channelId])
    if (existing.rows.length > 0) return false
    await this.query("INSERT INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, $2, $3)", [guildId, feature, channelId])
    return true
  }

  async removeFeatureChannel(guildId: number, feature: string, channelId: number | null = null): Promise<boolean> {
    let res
    if (channelId === null) {
      res = await this.query("DELETE FROM guild_channels WHERE guild_id = $1 AND feature = $2", [guildId, feature])
    } else {
      res = await this.query("DELETE FROM guild_channels WHERE guild_id = $1 AND feature = $2 AND channel_id = $3", [guildId, feature, channelId])
    }
    const removed = (res.rowCount ?? 0) > 0
    const FEATURE_SETTINGS_COLUMN: Record<string, string> = {
      welcome: "welcome_channel_id",
      levelups: "levelup_channel_id",
      counting: "counting_channel_id",
    }
    if (feature in FEATURE_SETTINGS_COLUMN) {
      const remaining = await this.getFeatureChannels(guildId, feature)
      await this.updateSettings(guildId, { [FEATURE_SETTINGS_COLUMN[feature]]: remaining[0] ?? null })
    }
    if (feature === "alts") {
      const remaining = await this.getFeatureChannels(guildId, feature)
      await this._upsertAltConfig(guildId, { log_channel_id: remaining[0] ?? null })
    }
    return removed
  }

  async setFeatureChannels(guildId: number, feature: string, channelIds: number[]): Promise<void> {
    await this.query("DELETE FROM guild_channels WHERE guild_id = $1 AND feature = $2", [guildId, feature])
    for (const channelId of channelIds) {
      await this.query("INSERT INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, $2, $3)", [guildId, feature, channelId])
    }
  }

  // --- anonymous channels ---

  async getAnonSettings(guildId: number, channelId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM anon_settings WHERE guild_id = $1 AND channel_id = $2", [guildId, channelId])
    return res.rows[0] ?? null
  }

  async setAnonSettings(guildId: number, channelId: number, fields: Record<string, any>): Promise<DatabaseRow> {
    const allowed = { allow_images: 1, allow_links: 1, slowmode_seconds: 1, modal_only: 1, bump_control: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown anonymous settings: ${unknown.join(", ")}`)
    await this.query("INSERT INTO anon_settings (guild_id, channel_id) VALUES ($1, $2) ON CONFLICT DO NOTHING", [guildId, channelId])
    const clean: Record<string, any> = {}
    for (const [key, value] of Object.entries(fields)) {
      if (key === "slowmode_seconds") clean[key] = Math.max(0, Math.min(120, Number(value)))
      else clean[key] = value ? 1 : 0
    }
    if (Object.keys(clean).length > 0) {
      const cols = Object.keys(clean).map((k, i) => `${k} = $${i + 3}`).join(", ")
      const values = Object.values(clean)
      await this.query(`UPDATE anon_settings SET ${cols} WHERE guild_id = $1 AND channel_id = $2`, [guildId, channelId, ...values])
    }
    const res = await this.query("SELECT * FROM anon_settings WHERE guild_id = $1 AND channel_id = $2", [guildId, channelId])
    return res.rows[0]
  }

  async getAllAnonSettings(guildId: number): Promise<Map<number, DatabaseRow>> {
    const res = await this.query("SELECT * FROM anon_settings WHERE guild_id = $1", [guildId])
    const map = new Map<number, DatabaseRow>()
    for (const row of res.rows) map.set(Number(row.channel_id), row)
    return map
  }

  async getAnonIdentity(guildId: number, channelId: number, userId: number, now?: number): Promise<[number, number, number] | null> {
    const ts = now ?? Date.now() / 1000
    const res = await this.query("SELECT anon_number, avatar_idx, expires_at FROM anon_identities WHERE guild_id = $1 AND channel_id = $2 AND user_id = $3", [guildId, channelId, userId])
    const row = res.rows[0]
    if (!row || Number(row.expires_at) <= ts) return null
    return [Number(row.anon_number), Number(row.avatar_idx), Number(row.expires_at)]
  }

  async getOrCreateAnonIdentity(guildId: number, channelId: number, userId: number, now?: number): Promise<[number, number, number]> {
    const ts = now ?? Date.now() / 1000
    const res = await this.query("SELECT * FROM anon_identities WHERE guild_id = $1 AND channel_id = $2 AND user_id = $3", [guildId, channelId, userId])
    const row = res.rows[0]
    if (row && Number(row.expires_at) > ts) {
      return [Number(row.anon_number), Number(row.avatar_idx), Number(row.expires_at)]
    }
    const takenRes = await this.query("SELECT anon_number FROM anon_identities WHERE guild_id = $1 AND channel_id = $2 AND expires_at > $3", [guildId, channelId, ts])
    const taken = new Set(takenRes.rows.map((r) => Number(r.anon_number)))
    if (row) taken.delete(Number(row.anon_number))
    let candidate: number | null = null
    for (let i = 0; i < 30; i++) {
      const n = Math.floor(Math.random() * 9000) + 1000
      if (!taken.has(n)) {
        candidate = n
        break
      }
    }
    if (candidate === null) {
      const free: number[] = []
      for (let n = 1000; n < 10000; n++) if (!taken.has(n)) free.push(n)
      candidate = free.length > 0 ? free[0] : Math.floor(Math.random() * 9000) + 1000
    }
    const avatarIdx = Math.floor(Math.random() * 5)
    const expiresAt = ts + 86400
    await this.query(
      `INSERT INTO anon_identities (guild_id, channel_id, user_id, anon_number, avatar_idx, expires_at, created_at, last_posted_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, NULL)
       ON CONFLICT (guild_id, channel_id, user_id) DO UPDATE SET
         anon_number = EXCLUDED.anon_number, avatar_idx = EXCLUDED.avatar_idx, expires_at = EXCLUDED.expires_at, created_at = EXCLUDED.created_at`,
      [guildId, channelId, userId, candidate, avatarIdx, expiresAt, ts],
    )
    return [candidate, avatarIdx, expiresAt]
  }

  async anonSlowmodeRemaining(guildId: number, channelId: number, userId: number, now?: number): Promise<number> {
    const settings = await this.getAnonSettings(guildId, channelId)
    const slow = settings ? Number(settings.slowmode_seconds) : 5
    if (slow <= 0) return 0
    const ts = now ?? Date.now() / 1000
    const res = await this.query("SELECT last_posted_at FROM anon_identities WHERE guild_id = $1 AND channel_id = $2 AND user_id = $3", [guildId, channelId, userId])
    const row = res.rows[0]
    if (!row || row.last_posted_at === null) return 0
    return Math.max(0, slow - (ts - Number(row.last_posted_at)))
  }

  async markAnonPosted(guildId: number, channelId: number, userId: number, now?: number): Promise<void> {
    const ts = now ?? Date.now() / 1000
    await this.query("UPDATE anon_identities SET last_posted_at = $1 WHERE guild_id = $2 AND channel_id = $3 AND user_id = $4", [ts, guildId, channelId, userId])
  }

  async logAnonMessage(guildId: number, channelId: number, anonMessageId: number, realUserId: number, anonNumber: number, content: string | null): Promise<void> {
    if (!anonMessageId) return
    const preview = (content ?? "").slice(0, 500)
    await this.query(
      `INSERT INTO anonymous_messages (guild_id, channel_id, anon_message_id, real_user_id, anon_number, content_preview, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT DO NOTHING`,
      [guildId, channelId, anonMessageId, realUserId, anonNumber, preview, Date.now() / 1000],
    )
  }

  async getAnonMessageOwner(guildId: number, channelId: number, anonMessageId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM anonymous_messages WHERE guild_id = $1 AND channel_id = $2 AND anon_message_id = $3", [guildId, channelId, anonMessageId])
    return res.rows[0] ?? null
  }

  async logAnonReaction(guildId: number, channelId: number, anonMessageId: number, realUserId: number, reaction: string): Promise<void> {
    if (!anonMessageId) return
    await this.query(
      `INSERT INTO anonymous_reactions (guild_id, channel_id, anon_message_id, real_user_id, reaction, created_at)
       VALUES ($1, $2, $3, $4, $5, $6)`,
      [guildId, channelId, anonMessageId, realUserId, reaction, Date.now() / 1000],
    )
  }

  // --- alt detection ---

  async _upsertAltConfig(guildId: number, fields: Record<string, any>): Promise<void> {
    await this.query("INSERT INTO alt_config (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    if (fields && Object.keys(fields).length > 0) {
      const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
      const values = Object.values(fields)
      await this.query(`UPDATE alt_config SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
    }
  }

  async getAltConfig(guildId: number): Promise<DatabaseRow> {
    await this.query("INSERT INTO alt_config (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    const res = await this.query("SELECT * FROM alt_config WHERE guild_id = $1", [guildId])
    return res.rows[0]
  }

  async setAltConfig(guildId: number, fields: Record<string, any>): Promise<DatabaseRow> {
    await this._upsertAltConfig(guildId, fields)
    if (fields.log_channel_id !== undefined) {
      await this.query("DELETE FROM guild_channels WHERE guild_id = $1 AND feature = 'alts'", [guildId])
      if (fields.log_channel_id !== null) {
        await this.query("INSERT INTO guild_channels (guild_id, feature, channel_id) VALUES ($1, 'alts', $2)", [guildId, fields.log_channel_id])
      }
    }
    return this.getAltConfig(guildId)
  }

  async isAltWhitelisted(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM alt_whitelist WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows.length > 0
  }

  async addAltWhitelist(guildId: number, userId: number, moderatorId: number): Promise<boolean> {
    const now = Date.now() / 1000
    try {
      await this.query("INSERT INTO alt_whitelist (guild_id, user_id, moderator_id, created_at) VALUES ($1, $2, $3, $4)", [guildId, userId, moderatorId, now])
      return true
    } catch {
      return false
    }
  }

  async removeAltWhitelist(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM alt_whitelist WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return (res.rowCount ?? 0) > 0
  }

  async addAltFlag(
    guildId: number,
    userId: number,
    score: number,
    verdict: string,
    reasons: string,
    opts?: { username?: string; display_name?: string; avatar_url?: string; account_created_at?: number; joined_at?: number; action_taken?: string; status?: string },
  ): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      `INSERT INTO alt_flags (guild_id, user_id, score, verdict, reasons, created_at, username, display_name, avatar_url, account_created_at, joined_at, action_taken, status)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13) RETURNING id`,
      [guildId, userId, score, verdict, reasons, now, opts?.username ?? null, opts?.display_name ?? null, opts?.avatar_url ?? null, opts?.account_created_at ?? null, opts?.joined_at ?? null, opts?.action_taken ?? null, opts?.status ?? null],
    )
    return Number(res.rows[0].id)
  }

  async getAltFlag(flagId: number, guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM alt_flags WHERE id = $1 AND guild_id = $2", [flagId, guildId])
    return res.rows[0] ?? null
  }

  async updateAltFlagAction(opts: {
    flagId?: number; guildId: number; userId?: number; actionTaken: string; actionBy?: number; status?: string
  }): Promise<void> {
    const now = Date.now() / 1000
    if (opts.flagId !== undefined) {
      await this.query(
        `UPDATE alt_flags SET action_taken = $1, action_by = $2, action_at = $3, status = COALESCE($4, status) WHERE id = $5 AND guild_id = $6`,
        [opts.actionTaken, opts.actionBy ?? null, now, opts.status ?? null, opts.flagId, opts.guildId],
      )
    } else if (opts.userId !== undefined) {
      await this.query(
        `UPDATE alt_flags SET action_taken = $1, action_by = $2, action_at = $3, status = COALESCE($4, status)
         WHERE id = (SELECT id FROM alt_flags WHERE guild_id = $5 AND user_id = $6 ORDER BY created_at DESC LIMIT 1)`,
        [opts.actionTaken, opts.actionBy ?? null, now, opts.status ?? null, opts.guildId, opts.userId],
      )
    }
  }

  async recentAltFlags(guildId: number, limit = 15): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM alt_flags WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  async searchAltFlags(guildId: number, opts?: { userId?: number; minScore?: number; verdict?: string; status?: string; limit?: number }): Promise<DatabaseRow[]> {
    const conditions: string[] = ["guild_id = $1"]
    const params: any[] = [guildId]
    let paramIdx = 2
    if (opts?.userId !== undefined) {
      conditions.push(`user_id = $${paramIdx++}`)
      params.push(opts.userId)
    }
    if (opts?.minScore !== undefined) {
      conditions.push(`score >= $${paramIdx++}`)
      params.push(opts.minScore)
    }
    if (opts?.verdict) {
      conditions.push(`verdict = $${paramIdx++}`)
      params.push(opts.verdict)
    }
    if (opts?.status) {
      conditions.push(`status = $${paramIdx++}`)
      params.push(opts.status)
    }
    conditions.push(`ORDER BY created_at DESC`)
    if (opts?.limit !== undefined) {
      conditions.push(`LIMIT $${paramIdx++}`)
      params.push(opts.limit)
    }
    const sql = `SELECT * FROM alt_flags WHERE ${conditions.join(" AND ")}`
    const res = await this.query(sql, params)
    return res.rows
  }

  async addAltModAction(guildId: number, userId: number, action: string, accountCreatedAt: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("INSERT INTO alt_mod_actions (guild_id, user_id, action, account_created_at, created_at) VALUES ($1, $2, $3, $4, $5)", [guildId, userId, action, accountCreatedAt, now])
  }

  async recentBannedAccountCreations(guildId: number, since: number, excludeUserId: number): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT DISTINCT user_id, account_created_at FROM alt_mod_actions WHERE guild_id = $1 AND action = 'ban' AND created_at >= $2 AND user_id != $3 AND account_created_at IS NOT NULL`,
      [guildId, since, excludeUserId],
    )
    return res.rows
  }

  async priorAltModActions(guildId: number, userId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT action, created_at FROM alt_mod_actions WHERE guild_id = $1 AND user_id = $2 ORDER BY created_at DESC", [guildId, userId])
    return res.rows
  }

  async listAltWhitelist(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM alt_whitelist WHERE guild_id = $1 ORDER BY created_at DESC", [guildId])
    return res.rows
  }

  // --- mod log ---

  async addModLog(guildId: number, action: string, detail: string | null, userId?: number | null, moderatorId?: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("INSERT INTO mod_log (guild_id, action, user_id, moderator_id, detail, created_at) VALUES ($1, $2, $3, $4, $5, $6)", [guildId, action, userId ?? null, moderatorId ?? null, detail, now])
  }

  async recentModLog(guildId: number, limit = 40): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM mod_log WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  async recentWarningsGuild(guildId: number, limit = 40): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM warnings WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  // --- disabled games ---

  async disabledGameKeys(guildId: number): Promise<Set<string>> {
    const res = await this.query("SELECT game_key FROM disabled_games WHERE guild_id = $1", [guildId])
    return new Set(res.rows.map((r) => String(r.game_key)))
  }

  async isGameEnabled(guildId: number, gameKey: string): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM disabled_games WHERE guild_id = $1 AND game_key = $2", [guildId, gameKey])
    return res.rows.length === 0
  }

  async setGameEnabled(guildId: number, gameKey: string, enabled: boolean): Promise<void> {
    if (enabled) {
      await this.query("DELETE FROM disabled_games WHERE guild_id = $1 AND game_key = $2", [guildId, gameKey])
    } else {
      await this.query("INSERT INTO disabled_games (guild_id, game_key) VALUES ($1, $2) ON CONFLICT DO NOTHING", [guildId, gameKey])
    }
  }

  // --- game settings ---

  async getGameSettings(guildId: number): Promise<{ required_role_id: number | null; win_xp: number; cooldown_seconds: number }> {
    const res = await this.query("SELECT required_role_id, win_xp, cooldown_seconds FROM game_settings WHERE guild_id = $1", [guildId])
    const row = res.rows[0]
    if (!row) return { required_role_id: null, win_xp: 25, cooldown_seconds: 0 }
    return { required_role_id: row.required_role_id ?? null, win_xp: Number(row.win_xp ?? 25), cooldown_seconds: Number(row.cooldown_seconds ?? 0) }
  }

  async setGameSettings(guildId: number, opts?: { required_role_id?: number; clear_required_role?: boolean; win_xp?: number; cooldown_seconds?: number }): Promise<{ required_role_id: number | null; win_xp: number; cooldown_seconds: number }> {
    const current = await this.getGameSettings(guildId)
    let requiredRoleId = current.required_role_id
    if (opts?.clear_required_role) requiredRoleId = null
    else if (opts?.required_role_id !== undefined) requiredRoleId = opts.required_role_id
    let winXp = current.win_xp
    if (opts?.win_xp !== undefined) winXp = Math.max(0, Math.min(1000, opts.win_xp))
    let cooldownSeconds = current.cooldown_seconds
    if (opts?.cooldown_seconds !== undefined) cooldownSeconds = Math.max(0, Math.min(3600, opts.cooldown_seconds))
    await this.query(
      `INSERT INTO game_settings (guild_id, required_role_id, win_xp, cooldown_seconds, updated_at) VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (guild_id) DO UPDATE SET required_role_id = EXCLUDED.required_role_id, win_xp = EXCLUDED.win_xp, cooldown_seconds = EXCLUDED.cooldown_seconds, updated_at = EXCLUDED.updated_at`,
      [guildId, requiredRoleId, winXp, cooldownSeconds, Date.now() / 1000],
    )
    return { required_role_id: requiredRoleId, win_xp: winXp, cooldown_seconds: cooldownSeconds }
  }

  async memberHasGamesRole(guildId: number, member: any): Promise<boolean> {
    if (!member) return false
    const settings = await this.getGameSettings(guildId)
    const roleId = settings.required_role_id
    if (!roleId) return true
    const perms = member.guild?.permissions
    if (perms?.Administrator) return true
    if (member.guild?.ownerId === member.id) return true
    return member.roles.cache.some((r: any) => Number(r.id) === roleId)
  }

  async recordGamePlay(guildId: number, userId: number | null, gameKey: string, channelId: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("INSERT INTO game_plays (guild_id, user_id, game_key, channel_id, created_at) VALUES ($1, $2, $3, $4, $5)", [guildId, userId, gameKey, channelId, now])
  }

  async recentGamePlays(guildId: number, limit = 15): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM game_plays WHERE guild_id = $1 ORDER BY created_at DESC, id DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  // --- payments ---

  async recordPayment(opts: {
    guildId?: number | null; plan?: string | null; status: string; amountCents?: number | null; currency?: string | null;
    amountDiscountCents?: number; couponCode?: string | null; stripeCustomerId?: string | null; stripePaymentIntentId?: string | null
  }): Promise<void> {
    const now = Date.now() / 1000
    if (opts.stripePaymentIntentId) {
      const existing = await this.query("SELECT id FROM payments WHERE stripe_payment_intent_id = $1", [opts.stripePaymentIntentId])
      if (existing.rows.length > 0) {
        await this.query("UPDATE payments SET status = $1, amount_cents = COALESCE($2, amount_cents), updated_at = $3 WHERE id = $4", [opts.status, opts.amountCents ?? null, now, existing.rows[0].id])
        return
      }
    }
    await this.query(
      `INSERT INTO payments (guild_id, plan, status, amount_cents, currency, amount_discount_cents, coupon_code, stripe_customer_id, stripe_payment_intent_id, created_at, updated_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $10)`,
      [opts.guildId ?? null, opts.plan ?? null, opts.status, opts.amountCents ?? null, opts.currency ?? null, opts.amountDiscountCents ?? 0, opts.couponCode ?? null, opts.stripeCustomerId ?? null, opts.stripePaymentIntentId ?? null, now],
    )
  }

  async listPayments(guildId?: number, limit = 200): Promise<DatabaseRow[]> {
    if (guildId !== undefined) {
      const res = await this.query("SELECT * FROM payments WHERE guild_id = $1 ORDER BY created_at DESC, id DESC LIMIT $2", [guildId, limit])
      return res.rows
    }
    const res = await this.query("SELECT * FROM payments ORDER BY created_at DESC, id DESC LIMIT $1", [limit])
    return res.rows
  }

  async paymentsTotals(): Promise<{ count: number; paid_cents: number; refunded_cents: number; discount_cents: number }> {
    const res = await this.query(
      `SELECT COUNT(*) AS count,
        COALESCE(SUM(CASE WHEN status = 'paid' THEN amount_cents ELSE 0 END), 0) AS paid_cents,
        COALESCE(SUM(CASE WHEN status = 'refunded' THEN amount_cents ELSE 0 END), 0) AS refunded_cents,
        COALESCE(SUM(amount_discount_cents), 0) AS discount_cents
       FROM payments`,
    )
    const row = res.rows[0]
    return { count: Number(row.count), paid_cents: Number(row.paid_cents), refunded_cents: Number(row.refunded_cents), discount_cents: Number(row.discount_cents) }
  }

  // --- premium / subscriptions ---

  async upsertSubscription(opts: {
    guildId: number; payerUserId?: number | null; stripeCustomerId?: string | null; stripeSubscriptionId?: string | null;
    plan?: string | null; status: string; currentPeriodEnd?: number | null; clearCurrentPeriodEnd?: boolean
  }): Promise<void> {
    const now = Date.now() / 1000
    let existing: DatabaseRow | null = null
    if (opts.stripeSubscriptionId) {
      const res = await this.query("SELECT * FROM subscriptions WHERE stripe_subscription_id = $1", [opts.stripeSubscriptionId])
      existing = res.rows[0] ?? null
    }
    if (!existing && opts.stripeCustomerId) {
      const res = await this.query("SELECT * FROM subscriptions WHERE guild_id = $1 AND stripe_customer_id = $2 ORDER BY updated_at DESC LIMIT 1", [opts.guildId, opts.stripeCustomerId])
      existing = res.rows[0] ?? null
    }
    let effectivePeriodEnd: number | null = null
    if (opts.clearCurrentPeriodEnd) effectivePeriodEnd = null
    else if (opts.currentPeriodEnd !== undefined) effectivePeriodEnd = opts.currentPeriodEnd
    else if (existing) effectivePeriodEnd = existing.current_period_end ?? null
    if (!existing) {
      await this.query(
        `INSERT INTO subscriptions (guild_id, payer_user_id, stripe_customer_id, stripe_subscription_id, plan, status, current_period_end, created_at, updated_at)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $8)`,
        [opts.guildId, opts.payerUserId ?? null, opts.stripeCustomerId ?? null, opts.stripeSubscriptionId ?? null, opts.plan ?? null, opts.status, effectivePeriodEnd, now],
      )
    } else {
      await this.query(
        `UPDATE subscriptions SET guild_id = $1, payer_user_id = COALESCE($2, payer_user_id), stripe_customer_id = COALESCE($3, stripe_customer_id),
         stripe_subscription_id = COALESCE($4, stripe_subscription_id), plan = COALESCE($5, plan), status = $6, current_period_end = $7, updated_at = $8 WHERE id = $9`,
        [opts.guildId, opts.payerUserId ?? null, opts.stripeCustomerId ?? null, opts.stripeSubscriptionId ?? null, opts.plan ?? null, opts.status, effectivePeriodEnd, now, existing.id],
      )
    }
  }

  async getSubscriptionByStripeId(stripeSubscriptionId: string): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM subscriptions WHERE stripe_subscription_id = $1", [stripeSubscriptionId])
    return res.rows[0] ?? null
  }

  async getSubscriptionForGuild(guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM subscriptions WHERE guild_id = $1 ORDER BY updated_at DESC, id DESC LIMIT 1", [guildId])
    return res.rows[0] ?? null
  }

  async listSubscriptions(): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM subscriptions ORDER BY updated_at DESC, id DESC")
    return res.rows
  }

  async addPremiumGrant(opts: {
    grantType: string; guildId?: number | null; userId?: number | null; expiresAt?: number | null; note?: string | null; grantedBy?: number | null
  }): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      `INSERT INTO premium_grants (grant_type, guild_id, user_id, expires_at, note, granted_by, created_at, revoked_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, NULL) RETURNING id`,
      [opts.grantType, opts.guildId ?? null, opts.userId ?? null, opts.expiresAt ?? null, opts.note ?? null, opts.grantedBy ?? null, now],
    )
    return Number(res.rows[0].id)
  }

  async revokePremiumGrant(grantId: number): Promise<boolean> {
    const now = Date.now() / 1000
    const res = await this.query("UPDATE premium_grants SET revoked_at = $1 WHERE id = $2 AND revoked_at IS NULL", [now, grantId])
    return (res.rowCount ?? 0) > 0
  }

  async revokeGuildGrants(guildId: number): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query("UPDATE premium_grants SET revoked_at = $1 WHERE grant_type = 'guild' AND guild_id = $2 AND revoked_at IS NULL", [now, guildId])
    return Number(res.rowCount ?? 0)
  }

  async getPremiumGrant(grantId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM premium_grants WHERE id = $1", [grantId])
    return res.rows[0] ?? null
  }

  async listPremiumGrants(activeOnly = false): Promise<DatabaseRow[]> {
    if (activeOnly) {
      const now = Date.now() / 1000
      const res = await this.query("SELECT * FROM premium_grants WHERE revoked_at IS NULL AND (expires_at IS NULL OR expires_at > $1) ORDER BY created_at DESC, id DESC", [now])
      return res.rows
    }
    const res = await this.query("SELECT * FROM premium_grants ORDER BY created_at DESC, id DESC")
    return res.rows
  }

  async listActiveGuildGrants(guildId: number, now?: number): Promise<DatabaseRow[]> {
    const ts = now ?? Date.now() / 1000
    const res = await this.query(
      "SELECT * FROM premium_grants WHERE grant_type = 'guild' AND guild_id = $1 AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > $2) ORDER BY created_at DESC",
      [guildId, ts],
    )
    return res.rows
  }

  async listActiveUserGrants(userId: number, now?: number): Promise<DatabaseRow[]> {
    const ts = now ?? Date.now() / 1000
    const res = await this.query(
      "SELECT * FROM premium_grants WHERE grant_type = 'user' AND user_id = $1 AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > $2) ORDER BY created_at DESC",
      [userId, ts],
    )
    return res.rows
  }

  async hasInitialGuildGrant(guildId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM premium_grants WHERE grant_type = 'guild' AND guild_id = $1 AND note = 'initial' AND revoked_at IS NULL LIMIT 1", [guildId])
    return res.rows.length > 0
  }

  // --- site pages ---

  async getSitePage(key: string): Promise<string | null> {
    const res = await this.query("SELECT body FROM site_pages WHERE key = $1", [key])
    return res.rows[0]?.body ?? null
  }

  async setSitePage(key: string, body: string): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO site_pages (key, body, updated_at) VALUES ($1, $2, $3)
       ON CONFLICT (key) DO UPDATE SET body = EXCLUDED.body, updated_at = EXCLUDED.updated_at`,
      [key, body, now],
    )
  }

  // --- owner settings ---

  async getOwnerSetting(key: string): Promise<string | null> {
    const res = await this.query("SELECT value FROM owner_settings WHERE key = $1", [key])
    return res.rows[0]?.value ?? null
  }

  async setOwnerSetting(key: string, value: string): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO owner_settings (key, value, updated_at) VALUES ($1, $2, $3)
       ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at`,
      [key, value, now],
    )
  }

  async deleteOwnerSetting(key: string): Promise<void> {
    await this.query("DELETE FROM owner_settings WHERE key = $1", [key])
  }

  async getOwnerSettings(): Promise<Record<string, string>> {
    const res = await this.query("SELECT key, value FROM owner_settings")
    const out: Record<string, string> = {}
    for (const row of res.rows) out[String(row.key)] = String(row.value)
    return out
  }

  // --- admin users ---

  async addAdminUser(userId: number, addedBy: number): Promise<boolean> {
    const now = Date.now() / 1000
    try {
      await this.query("INSERT INTO admin_users (user_id, added_by, added_at) VALUES ($1, $2, $3)", [userId, addedBy, now])
      return true
    } catch {
      return false
    }
  }

  async removeAdminUser(userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM admin_users WHERE user_id = $1", [userId])
    return (res.rowCount ?? 0) > 0
  }

  async listAdminUsers(): Promise<Array<{ user_id: number; added_by: number; added_at: number }>> {
    const res = await this.query("SELECT user_id, added_by, added_at FROM admin_users ORDER BY added_at DESC")
    return res.rows.map((r) => ({ user_id: Number(r.user_id), added_by: Number(r.added_by), added_at: Number(r.added_at) }))
  }

  async isAdminUser(userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM admin_users WHERE user_id = $1", [userId])
    return res.rows.length > 0
  }

  // --- custom roles ---

  async getCustomRoleSettings(guildId: number): Promise<DatabaseRow> {
    await this.query("INSERT INTO customrole_settings (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    const res = await this.query("SELECT * FROM customrole_settings WHERE guild_id = $1", [guildId])
    return res.rows[0]
  }

  async setCustomRoleSettings(guildId: number, fields: Record<string, any>): Promise<DatabaseRow> {
    await this.getCustomRoleSettings(guildId)
    const allowed = { enabled: 1, min_level: 1, anchor_role_id: 1, give_enabled: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown custom role settings: ${unknown.join(", ")}`)
    const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE customrole_settings SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
    return this.getCustomRoleSettings(guildId)
  }

  async getCustomRole(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_roles WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows[0] ?? null
  }

  async getCustomRoleByRoleId(guildId: number, roleId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_roles WHERE guild_id = $1 AND role_id = $2", [guildId, roleId])
    return res.rows[0] ?? null
  }

  async listCustomRoles(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM custom_roles WHERE guild_id = $1 ORDER BY created_at DESC", [guildId])
    return res.rows
  }

  async addCustomRole(guildId: number, userId: number, roleId: number, secondaryColour?: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      "INSERT INTO custom_roles (guild_id, user_id, role_id, created_at, secondary_colour, holder_id) VALUES ($1, $2, $3, $4, $5, $6)",
      [guildId, userId, roleId, now, secondaryColour ?? null, userId],
    )
  }

  async setCustomRoleSecondary(guildId: number, userId: number, secondaryColour: number | null): Promise<void> {
    await this.query("UPDATE custom_roles SET secondary_colour = $1 WHERE guild_id = $2 AND user_id = $3", [secondaryColour, guildId, userId])
  }

  async getCustomRoleHeld(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_roles WHERE guild_id = $1 AND COALESCE(holder_id, user_id) = $2", [guildId, userId])
    return res.rows[0] ?? null
  }

  async setCustomRoleHolder(guildId: number, ownerId: number, holderId: number): Promise<void> {
    await this.query("UPDATE custom_roles SET holder_id = $1 WHERE guild_id = $2 AND user_id = $3", [holderId, guildId, ownerId])
  }

  async deleteCustomRole(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const row = await this.getCustomRole(guildId, userId)
    if (!row) return null
    await this.query("DELETE FROM custom_roles WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return row
  }

  async deleteCustomRoleByRoleId(guildId: number, roleId: number): Promise<DatabaseRow | null> {
    const row = await this.getCustomRoleByRoleId(guildId, roleId)
    if (!row) return null
    await this.query("DELETE FROM custom_roles WHERE guild_id = $1 AND role_id = $2", [guildId, roleId])
    return row
  }

  async isCustomRoleRestricted(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM custom_role_restrictions WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows.length > 0
  }

  async getCustomRoleRestriction(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_role_restrictions WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows[0] ?? null
  }

  async restrictCustomRoleUser(guildId: number, userId: number, reason: string | null, by: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO custom_role_restrictions (guild_id, user_id, reason, by, at) VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (guild_id, user_id) DO UPDATE SET reason = EXCLUDED.reason, by = EXCLUDED.by, at = EXCLUDED.at`,
      [guildId, userId, reason, by, now],
    )
  }

  async unrestrictCustomRoleUser(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM custom_role_restrictions WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return (res.rowCount ?? 0) > 0
  }

  async listCustomRoleRestrictions(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM custom_role_restrictions WHERE guild_id = $1 ORDER BY at DESC", [guildId])
    return res.rows
  }

  async getProfileHiddenRoles(guildId: number, userId: number): Promise<number[]> {
    const res = await this.query("SELECT role_id FROM profile_hidden_roles WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows.map((r) => Number(r.role_id))
  }

  async setProfileHiddenRoles(guildId: number, userId: number, roleIds: number[]): Promise<void> {
    await this.query("DELETE FROM profile_hidden_roles WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    const unique = [...new Set(roleIds)]
    for (const roleId of unique) {
      await this.query("INSERT INTO profile_hidden_roles (guild_id, user_id, role_id) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING", [guildId, userId, roleId])
    }
  }

  async isCustomRoleGiveBlocked(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM custom_role_give_blocks WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows.length > 0
  }

  async blockCustomRoleGive(guildId: number, userId: number, reason: string | null, by: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO custom_role_give_blocks (guild_id, user_id, reason, by, at) VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (guild_id, user_id) DO UPDATE SET reason = EXCLUDED.reason, by = EXCLUDED.by, at = EXCLUDED.at`,
      [guildId, userId, reason, by, now],
    )
  }

  async unblockCustomRoleGive(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM custom_role_give_blocks WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return (res.rowCount ?? 0) > 0
  }

  async listCustomRoleGiveBlocks(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM custom_role_give_blocks WHERE guild_id = $1 ORDER BY at DESC", [guildId])
    return res.rows
  }

  async getCustomRolePerms(guildId: number, userId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_role_perms WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows[0] ?? null
  }

  async setCustomRolePerms(guildId: number, userId: number, enabled?: number, minLevel?: number): Promise<void> {
    await this.query("INSERT INTO custom_role_perms (guild_id, user_id, enabled, min_level) VALUES ($1, $2, 1, 0) ON CONFLICT DO NOTHING", [guildId, userId])
    const fields: string[] = []
    const values: any[] = []
    if (enabled !== undefined) { fields.push("enabled = ?"); values.push(enabled) }
    if (minLevel !== undefined) { fields.push("min_level = ?"); values.push(minLevel) }
    if (fields.length > 0) {
      values.push(guildId, userId)
      await this.query(`UPDATE custom_role_perms SET ${fields.join(", ")} WHERE guild_id = $${values.length - 1} AND user_id = $${values.length}`, values)
    }
  }

  async getCustomRolePermissions(guildId: number, userId: number): Promise<string[]> {
    const res = await this.query("SELECT permission FROM custom_role_perm_list WHERE guild_id = $1 AND user_id = $2 ORDER BY permission", [guildId, userId])
    return res.rows.map((r) => String(r.permission))
  }

  async setCustomRolePermission(guildId: number, userId: number, permission: string, enabled: boolean): Promise<void> {
    if (enabled) {
      await this.query("INSERT INTO custom_role_perm_list (guild_id, user_id, permission) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING", [guildId, userId, permission])
    } else {
      await this.query("DELETE FROM custom_role_perm_list WHERE guild_id = $1 AND user_id = $2 AND permission = $3", [guildId, userId, permission])
    }
  }

  async clearCustomRolePermissions(guildId: number, userId: number): Promise<void> {
    await this.query("DELETE FROM custom_role_perm_list WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
  }

  async hasCustomRolePermission(guildId: number, userId: number, permission: string): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM custom_role_perm_list WHERE guild_id = $1 AND user_id = $2 AND permission = $3", [guildId, userId, permission])
    return res.rows.length > 0
  }

  async listCustomRolePermsRows(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM custom_role_perms WHERE guild_id = $1 ORDER BY user_id", [guildId])
    return res.rows
  }

  async getCustomRoleGlobalSettings(guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM custom_role_global_settings WHERE guild_id = $1", [guildId])
    return res.rows[0] ?? null
  }

  async setCustomRoleGlobalSettings(guildId: number, enabled?: number, minLevel?: number): Promise<void> {
    await this.query("INSERT INTO custom_role_global_settings (guild_id, enabled, min_level) VALUES ($1, 1, 0) ON CONFLICT DO NOTHING", [guildId])
    const fields: string[] = []
    const values: any[] = []
    if (enabled !== undefined) { fields.push("enabled = ?"); values.push(enabled) }
    if (minLevel !== undefined) { fields.push("min_level = ?"); values.push(minLevel) }
    if (fields.length > 0) {
      values.push(guildId)
      await this.query(`UPDATE custom_role_global_settings SET ${fields.join(", ")} WHERE guild_id = $${values.length}`, values)
    }
  }

  async getCustomRoleGlobalPermissions(guildId: number): Promise<string[]> {
    const res = await this.query("SELECT permission FROM custom_role_global_perms WHERE guild_id = $1 ORDER BY permission", [guildId])
    return res.rows.map((r) => String(r.permission))
  }

  async setCustomRoleGlobalPermission(guildId: number, permission: string, enabled: boolean): Promise<void> {
    if (enabled) {
      await this.query("INSERT INTO custom_role_global_perms (guild_id, permission) VALUES ($1, $2) ON CONFLICT DO NOTHING", [guildId, permission])
    } else {
      await this.query("DELETE FROM custom_role_global_perms WHERE guild_id = $1 AND permission = $2", [guildId, permission])
    }
  }

  async hasCustomRoleGlobalPermission(guildId: number, permission: string): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM custom_role_global_perms WHERE guild_id = $1 AND permission = $2", [guildId, permission])
    return res.rows.length > 0
  }

  async clearCustomRoleGlobalPermissions(guildId: number): Promise<void> {
    await this.query("DELETE FROM custom_role_global_perms WHERE guild_id = $1", [guildId])
  }

  async altFlagCreatedTimes(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT user_id, MAX(account_created_at) AS account_created_at FROM alt_flags WHERE guild_id = $1 GROUP BY user_id", [guildId])
    return res.rows
  }

  async hasAltFlag(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM alt_flags WHERE guild_id = $1 AND user_id = $2 LIMIT 1", [guildId, userId])
    return res.rows.length > 0
  }

  // --- reports ---

  async getReportSettings(guildId: number): Promise<DatabaseRow> {
    await this.query("INSERT INTO report_settings (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    const res = await this.query("SELECT * FROM report_settings WHERE guild_id = $1", [guildId])
    return res.rows[0]
  }

  async setReportSettings(guildId: number, fields: Record<string, any>): Promise<DatabaseRow> {
    await this.getReportSettings(guildId)
    const allowed = { enabled: 1, mode: 1, category_id: 1, alert_channel_id: 1, closed_channel_id: 1, staff_role_id: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown report settings: ${unknown.join(", ")}`)
    if (fields.mode && !["channel", "ticket"].includes(fields.mode)) throw new Error("mode must be channel or ticket")
    const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE report_settings SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
    return this.getReportSettings(guildId)
  }

  async createReportTicket(opts: {
    guildId: number; reporterId: number; reporterName?: string | null; reporterAvatar?: string | null;
    reportedUserId?: number | null; reportedName?: string | null; reportedAvatar?: string | null;
    messageLink?: string | null; messagePreview?: string | null; reason?: string | null;
    channelId?: number | null; messageChannelId?: number | null; messageId?: number | null
  }): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      `INSERT INTO report_tickets (guild_id, channel_id, message_channel_id, message_id, reporter_id, reporter_name, reporter_avatar,
       reported_user_id, reported_name, reported_avatar, message_link, message_preview, reason, status, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, 'open', $14) RETURNING id`,
      [opts.guildId, opts.channelId ?? null, opts.messageChannelId ?? null, opts.messageId ?? null, opts.reporterId, opts.reporterName ?? null, opts.reporterAvatar ?? null,
       opts.reportedUserId ?? null, opts.reportedName ?? null, opts.reportedAvatar ?? null, opts.messageLink ?? null, opts.messagePreview ?? null, opts.reason ?? null, now],
    )
    return Number(res.rows[0].id)
  }

  async setReportPanel(ticketId: number, opts: { channelId?: number | null; messageChannelId: number; messageId: number; announceChannelId?: number | null; announceMessageId?: number | null }): Promise<void> {
    await this.query(
      `UPDATE report_tickets SET channel_id = $1, message_channel_id = $2, message_id = $3, announce_channel_id = $4, announce_message_id = $5 WHERE id = $6`,
      [opts.channelId ?? null, opts.messageChannelId, opts.messageId, opts.announceChannelId ?? null, opts.announceMessageId ?? null, ticketId],
    )
  }

  async setReportDmMessage(ticketId: number, channelId: number, messageId: number): Promise<void> {
    await this.query("UPDATE report_tickets SET reporter_dm_channel_id = $1, reporter_dm_message_id = $2 WHERE id = $3", [channelId, messageId, ticketId])
  }

  async getReportTicket(ticketId: number, guildId?: number | null): Promise<DatabaseRow | null> {
    if (guildId === null || guildId === undefined) {
      const res = await this.query("SELECT * FROM report_tickets WHERE id = $1", [ticketId])
      return res.rows[0] ?? null
    }
    const res = await this.query("SELECT * FROM report_tickets WHERE id = $1 AND guild_id = $2", [ticketId, guildId])
    return res.rows[0] ?? null
  }

  async listReportTickets(guildId: number, status?: string, limit = 50, offset = 0): Promise<DatabaseRow[]> {
    if (status) {
      const res = await this.query("SELECT * FROM report_tickets WHERE guild_id = $1 AND status = $2 ORDER BY created_at DESC LIMIT $3 OFFSET $4", [guildId, status, limit, offset])
      return res.rows
    }
    const res = await this.query("SELECT * FROM report_tickets WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2 OFFSET $3", [guildId, limit, offset])
    return res.rows
  }

  async countReports(guildId: number, status?: string): Promise<number> {
    if (status) {
      const res = await this.query("SELECT COUNT(*) AS n FROM report_tickets WHERE guild_id = $1 AND status = $2", [guildId, status])
      return Number(res.rows[0].n)
    }
    const res = await this.query("SELECT COUNT(*) AS n FROM report_tickets WHERE guild_id = $1", [guildId])
    return Number(res.rows[0].n)
  }

  async countOpenReports(guildId: number, reporterId: number): Promise<number> {
    const res = await this.query("SELECT COUNT(*) AS n FROM report_tickets WHERE guild_id = $1 AND reporter_id = $2 AND status = 'open'", [guildId, reporterId])
    return Number(res.rows[0].n)
  }

  async lastReportAt(guildId: number, reporterId: number): Promise<number | null> {
    const res = await this.query("SELECT MAX(created_at) AS ts FROM report_tickets WHERE guild_id = $1 AND reporter_id = $2", [guildId, reporterId])
    const row = res.rows[0]
    if (!row || row.ts === null) return null
    return Number(row.ts)
  }

  async claimReportTicket(ticketId: number, userId: number, name: string | null, avatar: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("UPDATE report_tickets SET claimed_by = $1, claimed_by_name = $2, claimed_by_avatar = $3, claimed_at = $4 WHERE id = $5", [userId, name, avatar, now, ticketId])
  }

  async decideReportTicket(ticketId: number, status: string, decidedBy: number, decidedByName: string | null, decidedByAvatar: string | null, decisionReason: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      "UPDATE report_tickets SET status = $1, decided_by = $2, decided_by_name = $3, decided_by_avatar = $4, decided_at = $5, decision_reason = $6 WHERE id = $7",
      [status, decidedBy, decidedByName, decidedByAvatar, now, decisionReason, ticketId],
    )
  }

  async closeReportTicket(ticketId: number, closedBy: number | null, closedByName: string | null, closedByAvatar: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      "UPDATE report_tickets SET status = CASE WHEN status = 'open' THEN 'closed' ELSE status END, closed_at = $1, closed_by = $2, closed_by_name = $3, closed_by_avatar = $4 WHERE id = $5",
      [now, closedBy, closedByName, closedByAvatar, ticketId],
    )
  }

  async deleteReportTicket(ticketId: number, guildId: number): Promise<boolean> {
    await this.query("DELETE FROM report_notes WHERE ticket_id = $1 AND guild_id = $2", [ticketId, guildId])
    const res = await this.query("DELETE FROM report_tickets WHERE id = $1 AND guild_id = $2", [ticketId, guildId])
    return (res.rowCount ?? 0) > 0
  }

  async addReportNote(ticketId: number, guildId: number, authorId: number | null, authorName: string | null, authorAvatar: string | null, body: string): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      "INSERT INTO report_notes (ticket_id, guild_id, author_id, author_name, author_avatar, body, created_at) VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id",
      [ticketId, guildId, authorId, authorName, authorAvatar, body, now],
    )
    return Number(res.rows[0].id)
  }

  async listReportNotes(ticketId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM report_notes WHERE ticket_id = $1 ORDER BY created_at ASC", [ticketId])
    return res.rows
  }

  async listReportNotesFor(ticketIds: number[]): Promise<Map<number, DatabaseRow[]>> {
    const out = new Map<number, DatabaseRow[]>()
    if (!ticketIds.length) return out
    const placeholders = ticketIds.map((_, i) => `$${i + 1}`).join(",")
    const res = await this.query(`SELECT * FROM report_notes WHERE ticket_id IN (${placeholders}) ORDER BY created_at ASC`, ticketIds)
    for (const row of res.rows) {
      const tid = Number(row.ticket_id)
      if (!out.has(tid)) out.set(tid, [])
      out.get(tid)!.push(row)
    }
    return out
  }

  async isReportBlocked(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("SELECT 1 FROM report_blocks WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return res.rows.length > 0
  }

  async blockReporter(guildId: number, userId: number, reason: string | null, by: number | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      `INSERT INTO report_blocks (guild_id, user_id, reason, by, at) VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (guild_id, user_id) DO UPDATE SET reason = EXCLUDED.reason, by = EXCLUDED.by, at = EXCLUDED.at`,
      [guildId, userId, reason, by, now],
    )
  }

  async unblockReporter(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM report_blocks WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return (res.rowCount ?? 0) > 0
  }

  async listReportBlocks(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM report_blocks WHERE guild_id = $1 ORDER BY at DESC", [guildId])
    return res.rows
  }

  // --- YouTube settings ---

  async getYouTubeSettings(guildId: number): Promise<DatabaseRow> {
    await this.query("INSERT INTO youtube_settings (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    const res = await this.query("SELECT * FROM youtube_settings WHERE guild_id = $1", [guildId])
    return res.rows[0]
  }

  async setYouTubeSettings(guildId: number, fields: Record<string, any>): Promise<DatabaseRow> {
    await this.getYouTubeSettings(guildId)
    const allowed = { enabled: 1, channel_id: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown YouTube settings: ${unknown.join(", ")}`)
    const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE youtube_settings SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
    return this.getYouTubeSettings(guildId)
  }

  async isYouTubeEnabled(guildId: number): Promise<boolean> {
    const row = await this.getYouTubeSettings(guildId)
    return Number(row.enabled ?? 0) === 1
  }

  // --- YouTube schedule ---

  async addYouTubeSchedule(guildId: number, channelId: number, videoUrl: string, scheduledAt: number): Promise<number> {
    const res = await this.query("INSERT INTO youtube_schedule (guild_id, channel_id, video_url, scheduled_at, posted) VALUES ($1, $2, $3, $4, 0) RETURNING id", [guildId, channelId, videoUrl, scheduledAt])
    return Number(res.rows[0].id)
  }

  async listYouTubeSchedule(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM youtube_schedule WHERE guild_id = $1 AND posted = 0 ORDER BY scheduled_at ASC", [guildId])
    return res.rows
  }

  async markYouTubePosted(scheduleId: number): Promise<void> {
    const now = Date.now() / 1000
    await this.query("UPDATE youtube_schedule SET posted = 1, posted_at = $1 WHERE id = $2", [now, scheduleId])
  }

  async deleteYouTubeSchedule(scheduleId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM youtube_schedule WHERE id = $1", [scheduleId])
    return (res.rowCount ?? 0) > 0
  }

  // --- YouTube tokens ---

  async saveYouTubeToken(userId: number, guildId: number | null, accessToken: string, refreshToken: string | null, expiresAt: number): Promise<void> {
    await this.query(
      `INSERT INTO youtube_tokens (user_id, guild_id, access_token, refresh_token, expires_at, created_at) VALUES ($1, $2, $3, $4, $5, $6)
       ON CONFLICT (user_id, guild_id) DO UPDATE SET access_token = EXCLUDED.access_token, refresh_token = EXCLUDED.refresh_token, expires_at = EXCLUDED.expires_at, created_at = EXCLUDED.created_at`,
      [userId, guildId, accessToken, refreshToken, expiresAt, Date.now() / 1000],
    )
  }

  async getYouTubeToken(userId: number, guildId: number | null): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM youtube_tokens WHERE user_id = $1 AND guild_id = $2", [userId, guildId])
    return res.rows[0] ?? null
  }

  async deleteYouTubeToken(userId: number, guildId: number | null): Promise<boolean> {
    const res = await this.query("DELETE FROM youtube_tokens WHERE user_id = $1 AND guild_id = $2", [userId, guildId])
    return (res.rowCount ?? 0) > 0
  }

  // --- fun slaps ---

  async addFunSlap(guildId: number, slapperId: number, slappedId: number, action = "slap"): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query("INSERT INTO fun_slaps (guild_id, slapper_id, slapped_id, action, created_at) VALUES ($1, $2, $3, $4, $5) RETURNING id", [guildId, slapperId, slappedId, action, now])
    return Number(res.rows[0].id)
  }

  async countFunSlaps(guildId: number, slappedId: number, action = "slap"): Promise<number> {
    const res = await this.query("SELECT COUNT(*) AS n FROM fun_slaps WHERE guild_id = $1 AND slapped_id = $2 AND action = $3", [guildId, slappedId, action])
    return Number(res.rows[0].n)
  }

  async listRecentSlaps(guildId: number, limit = 10): Promise<DatabaseRow[]> {
    const res = await this.query("SELECT * FROM fun_slaps WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  // --- troll effects ---

  async setTrollEffect(guildId: number, userId: number, effect: string, expiresAt: number): Promise<void> {
    await this.query(
      `INSERT INTO troll_effects (guild_id, user_id, effect, expires_at) VALUES ($1, $2, $3, $4)
       ON CONFLICT (guild_id, user_id) DO UPDATE SET effect = EXCLUDED.effect, expires_at = EXCLUDED.expires_at`,
      [guildId, userId, effect, expiresAt],
    )
  }

  async getTrollEffect(guildId: number, userId: number): Promise<{ effect: string; expires_at: number } | null> {
    const res = await this.query("SELECT effect, expires_at FROM troll_effects WHERE guild_id = $1 AND user_id = $2 AND expires_at > $3", [guildId, userId, Date.now() / 1000])
    const row = res.rows[0]
    if (!row) return null
    return { effect: String(row.effect), expires_at: Number(row.expires_at) }
  }

  async clearTrollEffect(guildId: number, userId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM troll_effects WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    return (res.rowCount ?? 0) > 0
  }

  async listTrollEffects(guildId: number): Promise<Array<{ user_id: number; effect: string; expires_at: number }>> {
    const res = await this.query("SELECT user_id, effect, expires_at FROM troll_effects WHERE guild_id = $1 AND expires_at > $2 ORDER BY expires_at ASC", [guildId, Date.now() / 1000])
    return res.rows.map((r: any) => ({ user_id: Number(r.user_id), effect: String(r.effect), expires_at: Number(r.expires_at) }))
  }

  // --- respect scores ---

  async getRespectScore(guildId: number, userId: number): Promise<{ score: number; given: number; received: number } | null> {
    const res = await this.query("SELECT score, given, received FROM respect_scores WHERE guild_id = $1 AND user_id = $2", [guildId, userId])
    if (!res.rows.length) return null
    return { score: Number(res.rows[0].score), given: Number(res.rows[0].given), received: Number(res.rows[0].received) }
  }

  async upsertRespectScore(guildId: number, userId: number): Promise<void> {
    await this.query("INSERT INTO respect_scores (guild_id, user_id, score, given, received) VALUES ($1, $2, 0, 0, 0) ON CONFLICT (guild_id, user_id) DO NOTHING", [guildId, userId])
  }

  async addRespectLog(guildId: number, giverId: number, targetId: number, delta: number, createdAt: number): Promise<void> {
    await this.query("INSERT INTO respect_log (guild_id, giver_id, target_id, delta, created_at) VALUES ($1, $2, $3, $4, $5)", [guildId, giverId, targetId, delta, createdAt])
  }

  async updateRespectScore(guildId: number, userId: number, delta: number, field: "score" | "given" | "received"): Promise<void> {
    await this.query(`UPDATE respect_scores SET ${field} = ${field} + $1 WHERE guild_id = $2 AND user_id = $3`, [delta, guildId, userId])
  }

  async getLastRespectVote(guildId: number, giverId: number, targetId: number): Promise<number | null> {
    const res = await this.query("SELECT created_at FROM respect_log WHERE guild_id = $1 AND giver_id = $2 AND target_id = $3 ORDER BY created_at DESC LIMIT 1", [guildId, giverId, targetId])
    if (!res.rows.length) return null
    return Number(res.rows[0].created_at)
  }

  async countRespectToday(guildId: number, giverId: number, since: number): Promise<number> {
    const res = await this.query("SELECT COUNT(*) AS n FROM respect_log WHERE guild_id = $1 AND giver_id = $2 AND created_at >= $3", [guildId, giverId, since])
    return Number(res.rows[0].n)
  }

  async topRespect(guildId: number, direction: string, limit = 1000): Promise<any[]> {
    const order = direction === "top" ? "score DESC, received DESC" : "score ASC, received DESC"
    const res = await this.query(`SELECT user_id, score, given, received FROM respect_scores WHERE guild_id = $1 ORDER BY ${order} LIMIT $2`, [guildId, limit])
    return res.rows
  }

  // --- ticket settings ---

  async getTicketSettings(guildId: number): Promise<any> {
    await this.query("INSERT INTO ticket_settings (guild_id) VALUES ($1) ON CONFLICT DO NOTHING", [guildId])
    const res = await this.query("SELECT * FROM ticket_settings WHERE guild_id = $1", [guildId])
    return res.rows[0]
  }

  async setTicketSettings(guildId: number, fields: Record<string, any>): Promise<any> {
    await this.getTicketSettings(guildId)
    const allowed = { enabled: 1, alert_channel_id: 1, closed_channel_id: 1, category_id: 1, staff_role_id: 1, mode: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown ticket settings: ${unknown.join(", ")}`)
    const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE ticket_settings SET ${cols} WHERE guild_id = $1`, [guildId, ...values])
    return this.getTicketSettings(guildId)
  }

  async ticketSettings(guildId: number): Promise<any> {
    return this.getTicketSettings(guildId)
  }

  // --- ticket categories ---

  async listTicketCategories(guildId: number, enabledOnly = false): Promise<any[]> {
    if (enabledOnly) {
      const res = await this.query("SELECT * FROM ticket_categories WHERE guild_id = $1 AND enabled = 1 ORDER BY id ASC", [guildId])
      return res.rows
    }
    const res = await this.query("SELECT * FROM ticket_categories WHERE guild_id = $1 ORDER BY id ASC", [guildId])
    return res.rows
  }

  async getTicketCategory(guildId: number, categoryId: number): Promise<any | null> {
    const res = await this.query("SELECT * FROM ticket_categories WHERE guild_id = $1 AND id = $2", [guildId, categoryId])
    return res.rows[0] ?? null
  }

  async findTicketCategory(guildId: number, name: string): Promise<any | null> {
    const res = await this.query("SELECT * FROM ticket_categories WHERE guild_id = $1 AND lower(name) = lower($2)", [guildId, name.trim()])
    return res.rows[0] ?? null
  }

  async addTicketCategory(guildId: number, name: string, parentId: number | null, premiumOnly: boolean): Promise<any> {
    const exists = await this.findTicketCategory(guildId, name)
    if (exists) throw new Error("A category with that name already exists.")
    const res = await this.query("INSERT INTO ticket_categories (guild_id, name, parent_id, premium_only, enabled) VALUES ($1, $2, $3, $4, 1) RETURNING *", [guildId, name.trim(), parentId, premiumOnly ? 1 : 0])
    return res.rows[0]
  }

  async updateTicketCategory(guildId: number, categoryId: number, fields: Record<string, any>): Promise<any> {
    const allowed = { name: 1, parent_id: 1, premium_only: 1, enabled: 1, emoji: 1, route: 1 }
    const unknown = Object.keys(fields).filter((k) => !(k in allowed))
    if (unknown.length > 0) throw new Error(`Unknown category fields: ${unknown.join(", ")}`)
    if ("premium_only" in fields) fields.premium_only = fields.premium_only ? 1 : 0
    if ("enabled" in fields) fields.enabled = fields.enabled ? 1 : 0
    const cols = Object.keys(fields).map((k, i) => `${k} = $${i + 2}`).join(", ")
    const values = Object.values(fields)
    await this.query(`UPDATE ticket_categories SET ${cols} WHERE guild_id = $1 AND id = $${values.length + 1}`, [guildId, ...values])
    return this.getTicketCategory(guildId, categoryId)
  }

  async deleteTicketCategory(guildId: number, categoryId: number): Promise<void> {
    await this.query("DELETE FROM ticket_categories WHERE guild_id = $1 AND id = $2", [guildId, categoryId])
  }

  // --- tickets ---

  async nextTicketCode(guildId: number): Promise<string> {
    const res = await this.query("SELECT MAX(CAST(substr(code, 6) AS INTEGER)) AS max_code FROM tickets WHERE guild_id = $1", [guildId])
    const maxCode = res.rows[0]?.max_code ?? 0
    const nextCode = Number(maxCode) + 1
    return `MEOW-${String(nextCode).padStart(4, "0")}`
  }

  async createTicket(opts: {
    guildId: number; code: string; openerId: number; openerName?: string | null; openerAvatar?: string | null;
    categoryId?: number | null; categoryName?: string | null; subject?: string | null; channelId?: number | null;
    messageChannelId?: number | null; messageId?: number | null; announceChannelId?: number | null; announceMessageId?: number | null
  }): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      `INSERT INTO tickets (guild_id, code, opener_id, opener_name, opener_avatar, category_id, category_name, subject, status, channel_id, message_channel_id, message_id, announce_channel_id, announce_message_id, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'open', $9, $10, $11, $12, $13, $14) RETURNING id`,
      [opts.guildId, opts.code, opts.openerId, opts.openerName ?? null, opts.openerAvatar ?? null, opts.categoryId ?? null, opts.categoryName ?? null, opts.subject ?? null, opts.channelId ?? null, opts.messageChannelId ?? null, opts.messageId ?? null, opts.announceChannelId ?? null, opts.announceMessageId ?? null, now],
    )
    return Number(res.rows[0].id)
  }

  async getTicket(guildId: number, ticketId: number): Promise<any | null> {
    const res = await this.query("SELECT * FROM tickets WHERE guild_id = $1 AND id = $2", [guildId, ticketId])
    return res.rows[0] ?? null
  }

  async getTicketByCode(guildId: number, code: string): Promise<any | null> {
    const res = await this.query("SELECT * FROM tickets WHERE guild_id = $1 AND code = $2", [guildId, code])
    return res.rows[0] ?? null
  }

  async ticketForChannel(guildId: number, channelId: number): Promise<any | null> {
    const res = await this.query("SELECT * FROM tickets WHERE guild_id = $1 AND channel_id = $2", [guildId, channelId])
    return res.rows[0] ?? null
  }

  async listTickets(guildId: number, state?: string, limit = 20): Promise<any[]> {
    if (state) {
      const res = await this.query("SELECT * FROM tickets WHERE guild_id = $1 AND status = $2 ORDER BY created_at DESC LIMIT $3", [guildId, state, limit])
      return res.rows
    }
    const res = await this.query("SELECT * FROM tickets WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2", [guildId, limit])
    return res.rows
  }

  async claimTicket(guildId: number, ticketId: number, userId: number, userName: string | null, userAvatar: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("UPDATE tickets SET claimed_by = $1, claimed_by_name = $2, claimed_by_avatar = $3, claimed_at = $4, status = 'claimed' WHERE id = $5 AND guild_id = $6 AND status = 'open'", [userId, userName ?? null, userAvatar ?? null, now, ticketId, guildId])
  }

  async closeTicket(guildId: number, ticketId: number, userId: number | null, userName: string | null, userAvatar: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query("UPDATE tickets SET status = CASE WHEN status IN ('open','claimed') THEN 'closed' ELSE status END, closed_at = $1, closed_by = $2, closed_by_name = $3, closed_by_avatar = $4 WHERE id = $5 AND guild_id = $6", [now, userId, userName ?? null, userAvatar ?? null, ticketId, guildId])
  }

  async decideTicket(guildId: number, ticketId: number, status: string, decidedBy: number | null, decidedByName: string | null, decidedByAvatar: string | null, decisionReason: string | null): Promise<void> {
    const now = Date.now() / 1000
    await this.query(
      "UPDATE tickets SET status = $1, decided_by = $2, decided_by_name = $3, decided_by_avatar = $4, decided_at = $5, decision_reason = $6 WHERE id = $7 AND guild_id = $8 AND status = 'open'",
      [status, decidedBy, decidedByName ?? null, decidedByAvatar ?? null, now, decisionReason ?? null, ticketId, guildId],
    )
  }

  async deleteTicket(guildId: number, ticketId: number): Promise<boolean> {
    const res = await this.query("DELETE FROM tickets WHERE guild_id = $1 AND id = $2", [guildId, ticketId])
    return (res.rowCount ?? 0) > 0
  }

  async setTicketPanel(ticketId: number, opts: { channelId?: number | null; messageChannelId?: number | null; messageId?: number | null; announceChannelId?: number | null; announceMessageId?: number | null }): Promise<void> {
    await this.query(
      `UPDATE tickets SET channel_id = $1, message_channel_id = $2, message_id = $3, announce_channel_id = $4, announce_message_id = $5 WHERE id = $6`,
      [opts.channelId ?? null, opts.messageChannelId ?? null, opts.messageId ?? null, opts.announceChannelId ?? null, opts.announceMessageId ?? null, ticketId],
    )
  }

  async setTicketReporterDM(ticketId: number, channelId: number, messageId: number): Promise<void> {
    await this.query("UPDATE tickets SET reporter_dm_channel_id = $1, reporter_dm_message_id = $2 WHERE id = $3", [channelId, messageId, ticketId])
  }

  async ticketChannelStats(guildId: number): Promise<{ open: number; closed: number; total: number }> {
    const res = await this.query("SELECT status, COUNT(*) AS n FROM tickets WHERE guild_id = $1 GROUP BY status", [guildId])
    const stats = { open: 0, closed: 0, total: 0 }
    for (const row of res.rows) {
      stats.total += Number(row.n)
      if (row.status === "open") stats.open = Number(row.n)
      else if (row.status === "closed" || row.status === "claimed") stats.closed = Number(row.n)
    }
    return stats
  }

  async setTicketChannel(ticketId: number, channelId: number | null): Promise<void> {
    await this.query("UPDATE tickets SET channel_id = $1 WHERE id = $2", [channelId, ticketId])
  }

  // --- ticket messages ---

  async addTicketMessage(ticketId: number, opts: { guildId: number; channelId: number; authorId: number; authorName: string; content: string; attachments?: string | null; embeds?: string | null }): Promise<number> {
    const now = Date.now() / 1000
    const res = await this.query(
      `INSERT INTO ticket_messages (guild_id, ticket_id, channel_id, author_id, author_name, content, attachments, embeds, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id`,
      [opts.guildId, ticketId, opts.channelId, opts.authorId, opts.authorName, opts.content, opts.attachments ?? null, opts.embeds ?? null, now],
    )
    return Number(res.rows[0].id)
  }

  async listTicketMessages(ticketId: number, limit = 500): Promise<any[]> {
    const res = await this.query("SELECT * FROM ticket_messages WHERE ticket_id = $1 ORDER BY created_at ASC LIMIT $2", [ticketId, limit])
    return res.rows
  }

  // --- quotes ---

  async getQuote(guildId: number, number: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 AND guild_quote_id = $2", [guildId, number])
    return res.rows[0] ?? null
  }

  async getQuoteByMessage(guildId: number, messageId: number): Promise<DatabaseRow | null> {
    const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 AND message_id = $2", [guildId, messageId])
    return res.rows[0] ?? null
  }

  async addQuote(opts: {
    guildId: number; messageId: number; channelId: number; authorId: number; authorName: string;
    authorUsername?: string | null; authorAvatar?: string | null; content: string; attachmentUrl?: string | null;
    jumpUrl: string; createdAt: number; savedBy: number
  }): Promise<[DatabaseRow, boolean]> {
    const existing = await this.getQuoteByMessage(opts.guildId, opts.messageId)
    if (existing) return [existing, false]
    const savedAt = Date.now() / 1000
    const content = (opts.content ?? "").slice(0, 2000)
    const authorName = (opts.authorName ?? "Unknown").slice(0, 100)
    const authorUsername = (opts.authorUsername ?? "").replace(/^@/, "").slice(0, 32) || null
    let number = 1
    for (let i = 0; i < 5; i++) {
      const res = await this.query("SELECT COALESCE(MAX(guild_quote_id), 0) + 1 AS n FROM quotes WHERE guild_id = $1", [opts.guildId])
      number = Number(res.rows[0].n ?? 1)
      try {
        await this.query(
          `INSERT INTO quotes (guild_id, guild_quote_id, message_id, channel_id, author_id, author_name, author_username, author_avatar, content, attachment_url, jump_url, created_at, saved_at, saved_by)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)`,
          [opts.guildId, number, opts.messageId, opts.channelId, opts.authorId, authorName, authorUsername, opts.authorAvatar ?? null, content, opts.attachmentUrl ?? null, opts.jumpUrl, opts.createdAt, savedAt, opts.savedBy],
        )
        const saved = await this.getQuote(opts.guildId, number)
        if (!saved) throw new Error("Could not save quote")
        return [saved, true]
      } catch (err: any) {
        if (err.code === "23505") {
          const existing2 = await this.getQuoteByMessage(opts.guildId, opts.messageId)
          if (existing2) return [existing2, false]
          continue
        }
        throw err
      }
    }
    throw new Error("Could not save quote")
  }

  async countQuotes(guildId: number, authorId?: number | null): Promise<number> {
    if (authorId === undefined || authorId === null) {
      const res = await this.query("SELECT COUNT(*) AS n FROM quotes WHERE guild_id = $1", [guildId])
      return Number(res.rows[0].n)
    }
    const res = await this.query("SELECT COUNT(*) AS n FROM quotes WHERE guild_id = $1 AND author_id = $2", [guildId, authorId])
    return Number(res.rows[0].n)
  }

  async listQuotes(guildId: number, authorId?: number | null, offset = 0, limit = 8): Promise<DatabaseRow[]> {
    if (authorId === undefined || authorId === null) {
      const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 ORDER BY guild_quote_id DESC LIMIT $2 OFFSET $3", [guildId, limit, offset])
      return res.rows
    }
    const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 AND author_id = $2 ORDER BY guild_quote_id DESC LIMIT $3 OFFSET $4", [guildId, authorId, limit, offset])
    return res.rows
  }

  async randomQuote(guildId: number, authorId?: number | null): Promise<DatabaseRow | null> {
    if (authorId === undefined || authorId === null) {
      const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 ORDER BY RANDOM() LIMIT 1", [guildId])
      return res.rows[0] ?? null
    }
    const res = await this.query("SELECT * FROM quotes WHERE guild_id = $1 AND author_id = $2 ORDER BY RANDOM() LIMIT 1", [guildId, authorId])
    return res.rows[0] ?? null
  }

  async deleteQuote(guildId: number, number: number): Promise<DatabaseRow | null> {
    const row = await this.getQuote(guildId, number)
    if (!row) return null
    await this.query("DELETE FROM quotes WHERE guild_id = $1 AND guild_quote_id = $2", [guildId, number])
    return row
  }

  // --- migrations ---

  private async _migrateFeatureChannels(client: PoolClient): Promise<void> {
    await client.query(
      `INSERT INTO guild_channels (guild_id, feature, channel_id)
       SELECT guild_id, 'welcome', welcome_channel_id FROM guild_settings WHERE welcome_channel_id IS NOT NULL
       ON CONFLICT DO NOTHING`,
    )
    await client.query(
      `INSERT INTO guild_channels (guild_id, feature, channel_id)
       SELECT guild_id, 'levelups', levelup_channel_id FROM guild_settings WHERE levelup_channel_id IS NOT NULL
       ON CONFLICT DO NOTHING`,
    )
    await client.query(
      `INSERT INTO guild_channels (guild_id, feature, channel_id)
       SELECT guild_id, 'counting', counting_channel_id FROM guild_settings WHERE counting_channel_id IS NOT NULL
       ON CONFLICT DO NOTHING`,
    )
    await client.query(
      `INSERT INTO guild_channels (guild_id, feature, channel_id)
       SELECT guild_id, 'alts', log_channel_id FROM alt_config WHERE log_channel_id IS NOT NULL
       ON CONFLICT DO NOTHING`,
    )
  }

  private async _migrateAltFlags(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'alt_flags'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    const additions: Record<string, string> = {
      username: "TEXT", display_name: "TEXT", avatar_url: "TEXT", account_created_at: "REAL",
      joined_at: "REAL", action_taken: "TEXT", action_by: "INTEGER", action_at: "REAL", status: "TEXT",
    }
    for (const [name, typ] of Object.entries(additions)) {
      if (!cols.has(name)) {
        await client.query(`ALTER TABLE alt_flags ADD COLUMN ${name} ${typ}`)
      }
    }
    await client.query("CREATE INDEX IF NOT EXISTS idx_alt_flags_guild_created ON alt_flags(guild_id, created_at DESC)")
  }

  private async _migrateGuildSettingsColumns(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'guild_settings'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    const additions: Record<string, string> = {
      ban_dm_enabled: "INTEGER NOT NULL DEFAULT 0", ban_dm_message: "TEXT",
      ban_announce_enabled: "INTEGER NOT NULL DEFAULT 0", ban_announce_message: "TEXT", ban_announce_channel_id: "INTEGER",
      leave_enabled: "INTEGER NOT NULL DEFAULT 0", leave_message: "TEXT", leave_channel_id: "INTEGER",
    }
    for (const [name, typ] of Object.entries(additions)) {
      if (!cols.has(name)) {
        await client.query(`ALTER TABLE guild_settings ADD COLUMN ${name} ${typ}`)
      }
    }
  }

  private async _migrateAnonSettingsColumns(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'anon_settings'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    if (!cols.has("bump_control")) {
      await client.query("ALTER TABLE anon_settings ADD COLUMN bump_control INTEGER NOT NULL DEFAULT 1")
    }
  }

  private async _migrateCustomRolesColumns(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'custom_roles'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    if (cols.size > 0) {
      if (!cols.has("secondary_colour")) await client.query("ALTER TABLE custom_roles ADD COLUMN secondary_colour INTEGER")
      if (!cols.has("holder_id")) await client.query("ALTER TABLE custom_roles ADD COLUMN holder_id INTEGER")
      await client.query("UPDATE custom_roles SET holder_id = user_id WHERE holder_id IS NULL")
    }
    await client.query(`CREATE TABLE IF NOT EXISTS custom_role_give_blocks (
      guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, reason TEXT, by INTEGER, at REAL NOT NULL,
      PRIMARY KEY (guild_id, user_id))`)
    await client.query(`CREATE TABLE IF NOT EXISTS profile_hidden_roles (
      guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, role_id INTEGER NOT NULL,
      PRIMARY KEY (guild_id, user_id, role_id))`)
    await client.query(`CREATE TABLE IF NOT EXISTS custom_role_perms (
      guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
      min_level INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id, user_id))`)
    await client.query(`CREATE TABLE IF NOT EXISTS custom_role_perm_list (
      guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, permission TEXT NOT NULL,
      PRIMARY KEY (guild_id, user_id, permission))`)
    await client.query(`CREATE TABLE IF NOT EXISTS custom_role_global_settings (
      guild_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, min_level INTEGER NOT NULL DEFAULT 0)`)
    await client.query(`CREATE TABLE IF NOT EXISTS custom_role_global_perms (
      guild_id INTEGER NOT NULL, permission TEXT NOT NULL, PRIMARY KEY (guild_id, permission))`)
  }

  private async _migrateReportColumns(client: PoolClient): Promise<void> {
    const settingsColsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'report_settings'")
    const settingsCols = new Set(settingsColsRes.rows.map((r) => r.column_name))
    if (settingsCols.size > 0 && !settingsCols.has("closed_channel_id")) {
      await client.query("ALTER TABLE report_settings ADD COLUMN closed_channel_id INTEGER")
    }
    const ticketsColsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'report_tickets'")
    const ticketsCols = new Set(ticketsColsRes.rows.map((r) => r.column_name))
    if (ticketsCols.size > 0) {
      const additions: Record<string, string> = {
        announce_channel_id: "INTEGER", announce_message_id: "INTEGER", reporter_name: "TEXT",
        reporter_avatar: "TEXT", reported_name: "TEXT", reported_avatar: "TEXT", claimed_by_name: "TEXT",
        claimed_by_avatar: "TEXT", decided_by_name: "TEXT", decided_by_avatar: "TEXT",
        closed_by_name: "TEXT", closed_by_avatar: "TEXT", reporter_dm_channel_id: "INTEGER",
        reporter_dm_message_id: "INTEGER",
      }
      for (const [name, typ] of Object.entries(additions)) {
        if (!ticketsCols.has(name)) await client.query(`ALTER TABLE report_tickets ADD COLUMN ${name} ${typ}`)
      }
    }
    await client.query(`CREATE TABLE IF NOT EXISTS report_notes (
      id SERIAL PRIMARY KEY, ticket_id INTEGER NOT NULL, guild_id INTEGER NOT NULL,
      author_id INTEGER, author_name TEXT, author_avatar TEXT, body TEXT NOT NULL, created_at REAL NOT NULL)`)
    await client.query("CREATE INDEX IF NOT EXISTS idx_report_notes_ticket ON report_notes(ticket_id, created_at)")
  }

  private async _migrateFunSlapsColumns(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'fun_slaps'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    if (cols.size > 0 && !cols.has("action")) {
      await client.query("ALTER TABLE fun_slaps ADD COLUMN action TEXT DEFAULT 'slap'")
    }
  }

  private async _migrateQuotesColumns(client: PoolClient): Promise<void> {
    const colsRes = await client.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'quotes'")
    const cols = new Set(colsRes.rows.map((r) => r.column_name))
    if (cols.size > 0 && !cols.has("author_username")) {
      await client.query("ALTER TABLE quotes ADD COLUMN author_username TEXT")
    }
  }

  // ===== Premium package methods =====
  async getActivePackage(guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query(
      `SELECT * FROM premium_grants WHERE guild_id = $1 AND (expires_at IS NULL OR expires_at > $2) AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1`,
      [guildId, Date.now() / 1000],
    )
    return res.rows[0] ?? null
  }

  async guildHasPremium(guildId: number): Promise<boolean> {
    const res = await this.query(
      `SELECT 1 FROM premium_grants WHERE grant_type = 'guild' AND guild_id = $1 AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > $2) LIMIT 1`,
      [guildId, Date.now() / 1000],
    )
    return res.rows.length > 0
  }

  async grantPackage(opts: { guildId: number; packageKey: string; grantedBy: number; grantedVia: string; note: string | null; startsAt: number; endsAt: number | null }): Promise<void> {
    await this.query(
      `INSERT INTO premium_grants (grant_type, guild_id, expires_at, note, granted_by, created_at)
       VALUES ($1, $2, $3, $4, $5, $6)`,
      [opts.packageKey, opts.guildId, opts.endsAt, opts.note, opts.grantedBy, opts.startsAt],
    )
  }

  async revokePackage(guildId: number, grantedBy: number, note: string | null): Promise<boolean> {
    const res = await this.query(
      `UPDATE premium_grants SET revoked_at = $1 WHERE guild_id = $2 AND revoked_at IS NULL`,
      [Date.now() / 1000, guildId],
    )
    return (res.rowCount ?? 0) > 0
  }

  async getPackageHistory(guildId: number, limit = 10): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT * FROM premium_grants WHERE guild_id = $1 ORDER BY created_at DESC LIMIT $2`,
      [guildId, limit],
    )
    return res.rows
  }

  async hasUsedTrial(guildId: number, key: string): Promise<boolean> {
    const res = await this.query(
      `SELECT 1 FROM premium_grants WHERE guild_id = $1 AND grant_type = $2 LIMIT 1`,
      [guildId, key],
    )
    return res.rows.length > 0
  }

  async hasUsedAnyTrial(guildId: number): Promise<boolean> {
    const res = await this.query(
      `SELECT 1 FROM premium_grants WHERE guild_id = $1 AND grant_type = 'trial' LIMIT 1`,
      [guildId],
    )
    return res.rows.length > 0
  }

  // ===== YouTube methods =====
  async isYoutubeEnabled(guildId: number): Promise<boolean> {
    const res = await this.query(`SELECT enabled FROM youtube_settings WHERE guild_id = $1`, [guildId])
    return res.rows.length > 0 && Number(res.rows[0].enabled) === 1
  }

  async setYoutubeEnabled(guildId: number, enabled: boolean): Promise<void> {
    await this.query(
      `INSERT INTO youtube_settings (guild_id, enabled) VALUES ($1, $2)
       ON CONFLICT (guild_id) DO UPDATE SET enabled = EXCLUDED.enabled`,
      [guildId, enabled ? 1 : 0],
    )
  }

  async getYoutubeToken(userId: number, guildId: number): Promise<DatabaseRow | null> {
    const res = await this.query(
      `SELECT * FROM youtube_tokens WHERE user_id = $1 AND guild_id = $2`,
      [userId, guildId],
    )
    return res.rows[0] ?? null
  }

  async saveYoutubeToken(userId: number, guildId: number, accessToken: string, refreshToken: string | null, expiresAt: number): Promise<void> {
    await this.query(
      `INSERT INTO youtube_tokens (user_id, guild_id, access_token, refresh_token, expires_at, created_at)
       VALUES ($1, $2, $3, $4, $5, $6)
       ON CONFLICT (user_id, guild_id) DO UPDATE SET access_token = EXCLUDED.access_token, refresh_token = EXCLUDED.refresh_token, expires_at = EXCLUDED.expires_at`,
      [userId, guildId, accessToken, refreshToken, expiresAt, Date.now() / 1000],
    )
  }

  async addYoutubeSchedule(guildId: number, channelId: number, videoUrl: string, scheduledAt: number): Promise<number> {
    const res = await this.query(
      `INSERT INTO youtube_schedule (guild_id, channel_id, video_url, scheduled_at, posted, posted_at)
       VALUES ($1, $2, $3, $4, 0, NULL) RETURNING id`,
      [guildId, channelId, videoUrl, scheduledAt],
    )
    return Number(res.rows[0].id)
  }

  async listYoutubeSchedule(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT * FROM youtube_schedule WHERE guild_id = $1 AND posted = 0 ORDER BY scheduled_at ASC`,
      [guildId],
    )
    return res.rows
  }

  // ===== Creator platform methods =====
  async getCreatorPlatform(guildId: number, userId: number): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT * FROM creator_platforms WHERE guild_id = $1 AND user_id = $2`,
      [guildId, userId],
    )
    return res.rows
  }

  async addCreatorPlatform(guildId: number, userId: number, platform: string, handle: string): Promise<void> {
    await this.query(
      `INSERT INTO creator_platforms (guild_id, user_id, platform, handle) VALUES ($1, $2, $3, $4)
       ON CONFLICT (guild_id, user_id, platform) DO UPDATE SET handle = EXCLUDED.handle`,
      [guildId, userId, platform, handle],
    )
  }

  async removeCreatorPlatform(guildId: number, userId: number, platform: string): Promise<boolean> {
    const res = await this.query(
      `DELETE FROM creator_platforms WHERE guild_id = $1 AND user_id = $2 AND platform = $3`,
      [guildId, userId, platform],
    )
    return (res.rowCount ?? 0) > 0
  }

  async hasCreatorPlatform(guildId: number, userId: number, platform: string): Promise<boolean> {
    const res = await this.query(
      `SELECT 1 FROM creator_platforms WHERE guild_id = $1 AND user_id = $2 AND platform = $3 LIMIT 1`,
      [guildId, userId, platform],
    )
    return res.rows.length > 0
  }

  async countCreatorLinks(guildId: number, userId: number): Promise<number> {
    const res = await this.query(
      `SELECT COUNT(*) as c FROM creator_platforms WHERE guild_id = $1 AND user_id = $2`,
      [guildId, userId],
    )
    return Number(res.rows[0].c)
  }

  async maxCreatorLinks(guildId: number, userId: number): Promise<number | null> {
    const res = await this.query(
      `SELECT value FROM owner_settings WHERE key = 'max_creator_links'`,
      [],
    )
    return res.rows.length ? Number(res.rows[0].value) : null
  }

  // ===== Creator alert methods =====
  async enableCreatorAlert(guildId: number, userId: number, platform: string): Promise<void> {
    await this.query(
      `INSERT INTO creator_alerts (guild_id, user_id, platform, enabled) VALUES ($1, $2, $3, 1)
       ON CONFLICT (guild_id, user_id, platform) DO UPDATE SET enabled = 1`,
      [guildId, userId, platform],
    )
  }

  async disableCreatorAlert(guildId: number, userId: number, platform: string): Promise<void> {
    await this.query(
      `INSERT INTO creator_alerts (guild_id, user_id, platform, enabled) VALUES ($1, $2, $3, 0)
       ON CONFLICT (guild_id, user_id, platform) DO UPDATE SET enabled = 0`,
      [guildId, userId, platform],
    )
  }

  async getCreatorAlerts(guildId: number, userId: number): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT * FROM creator_alerts WHERE guild_id = $1 AND user_id = $2`,
      [guildId, userId],
    )
    return res.rows
  }

  async setCreatorAlertChannel(guildId: number, channelId: number): Promise<void> {
    await this.query(
      `INSERT INTO creator_alert_channels (guild_id, channel_id) VALUES ($1, $2)
       ON CONFLICT (guild_id) DO UPDATE SET channel_id = EXCLUDED.channel_id`,
      [guildId, channelId],
    )
  }

  // ===== Twitch methods =====
  async setTwitchEnabled(guildId: number, enabled: boolean): Promise<void> {
    await this.query(
      `INSERT INTO twitch_settings (guild_id, enabled) VALUES ($1, $2)
       ON CONFLICT (guild_id) DO UPDATE SET enabled = EXCLUDED.enabled`,
      [guildId, enabled ? 1 : 0],
    )
  }

  async setTwitchChannel(guildId: number, channelId: number): Promise<void> {
    await this.query(
      `INSERT INTO twitch_settings (guild_id, channel_id) VALUES ($1, $2)
       ON CONFLICT (guild_id) DO UPDATE SET channel_id = EXCLUDED.channel_id`,
      [guildId, channelId],
    )
  }

  async getTrackedStreamers(guildId: number): Promise<DatabaseRow[]> {
    const res = await this.query(
      `SELECT * FROM tracked_streamers WHERE guild_id = $1`,
      [guildId],
    )
    return res.rows
  }

  async addTrackedStreamer(guildId: number, slug: string): Promise<void> {
    await this.query(
      `INSERT INTO tracked_streamers (guild_id, slug) VALUES ($1, $2) ON CONFLICT DO NOTHING`,
      [guildId, slug],
    )
  }

  async removeTrackedStreamer(guildId: number, slug: string): Promise<boolean> {
    const res = await this.query(
      `DELETE FROM tracked_streamers WHERE guild_id = $1 AND slug = $2`,
      [guildId, slug],
    )
    return (res.rowCount ?? 0) > 0
  }

  async isTwitchEnabled(guildId: number): Promise<boolean> {
    const res = await this.query(`SELECT enabled FROM twitch_settings WHERE guild_id = $1`, [guildId])
    return res.rows.length > 0 && Number(res.rows[0].enabled) === 1
  }

  async getTwitchChannel(guildId: number): Promise<number | null> {
    const res = await this.query(`SELECT channel_id FROM twitch_settings WHERE guild_id = $1`, [guildId])
    return res.rows.length ? Number(res.rows[0].channel_id) : null
  }
}

export const SCHEMA = `
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id BIGINT PRIMARY KEY,
    welcome_channel_id BIGINT,
    welcome_message TEXT,
    counting_channel_id BIGINT,
    counting_next INTEGER NOT NULL DEFAULT 1,
    counting_last_user BIGINT,
    counting_high INTEGER NOT NULL DEFAULT 0,
    levelup_channel_id BIGINT,
    jtc_channel_id BIGINT,
    jtc_category_id BIGINT,
    ban_dm_enabled INTEGER NOT NULL DEFAULT 0,
    ban_dm_message TEXT,
    ban_announce_enabled INTEGER NOT NULL DEFAULT 0,
    ban_announce_message TEXT,
    ban_announce_channel_id BIGINT,
    leave_enabled INTEGER NOT NULL DEFAULT 0,
    leave_message TEXT,
    leave_channel_id BIGINT
);

CREATE TABLE IF NOT EXISTS members (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    voice_seconds INTEGER NOT NULL DEFAULT 0,
    last_message_xp REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS level_roles (
    guild_id BIGINT NOT NULL,
    level INTEGER NOT NULL,
    role_id BIGINT NOT NULL,
    PRIMARY KEY (guild_id, level)
);

CREATE TABLE IF NOT EXISTS self_roles (
    guild_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    label TEXT NOT NULL,
    emoji TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS temp_voice (
    channel_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    owner_id BIGINT NOT NULL,
    panel_message_id BIGINT,
    locked INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS warnings (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    reason TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS warning_removals (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    warning_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    user_name TEXT,
    original_reason TEXT,
    removed_by BIGINT NOT NULL,
    removed_by_name TEXT,
    removal_reason TEXT,
    removed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warning_removals_guild ON warning_removals(guild_id, removed_at DESC);

CREATE TABLE IF NOT EXISTS guild_channels (
    guild_id BIGINT NOT NULL,
    feature TEXT NOT NULL,
    channel_id BIGINT NOT NULL,
    PRIMARY KEY (guild_id, feature, channel_id)
);

CREATE TABLE IF NOT EXISTS alt_config (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    log_channel_id BIGINT,
    min_age_days INTEGER NOT NULL DEFAULT 7,
    action TEXT NOT NULL DEFAULT 'log',
    quarantine_role_id BIGINT
);

CREATE TABLE IF NOT EXISTS alt_whitelist (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS alt_flags (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    score INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    reasons TEXT NOT NULL,
    created_at REAL NOT NULL,
    username TEXT,
    display_name TEXT,
    avatar_url TEXT,
    account_created_at REAL,
    joined_at REAL,
    action_taken TEXT,
    action_by BIGINT,
    action_at REAL,
    status TEXT
);

CREATE TABLE IF NOT EXISTS alt_mod_actions (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    action TEXT NOT NULL,
    account_created_at REAL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS disabled_games (
    guild_id BIGINT NOT NULL,
    game_key TEXT NOT NULL,
    PRIMARY KEY (guild_id, game_key)
);

CREATE TABLE IF NOT EXISTS mod_log (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    action TEXT NOT NULL,
    user_id BIGINT,
    moderator_id BIGINT,
    detail TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    payer_user_id BIGINT,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    plan TEXT,
    status TEXT NOT NULL,
    current_period_end REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_guild ON subscriptions(guild_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_subscriptions_stripe ON subscriptions(stripe_subscription_id) WHERE stripe_subscription_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS payments (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT,
    plan TEXT,
    status TEXT NOT NULL,
    amount_cents INTEGER,
    currency TEXT,
    amount_discount_cents INTEGER DEFAULT 0,
    coupon_code TEXT,
    stripe_customer_id TEXT,
    stripe_payment_intent_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payments_guild ON payments(guild_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_intent ON payments(stripe_payment_intent_id) WHERE stripe_payment_intent_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS game_settings (
    guild_id BIGINT PRIMARY KEY,
    required_role_id BIGINT,
    win_xp INTEGER NOT NULL DEFAULT 25,
    cooldown_seconds INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS game_plays (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT,
    game_key TEXT NOT NULL,
    channel_id BIGINT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_game_plays_guild ON game_plays(guild_id, created_at DESC);

CREATE TABLE IF NOT EXISTS premium_grants (
    id SERIAL PRIMARY KEY,
    grant_type TEXT NOT NULL,
    guild_id BIGINT,
    user_id BIGINT,
    expires_at REAL,
    note TEXT,
    granted_by BIGINT,
    created_at REAL NOT NULL,
    revoked_at REAL
);
CREATE INDEX IF NOT EXISTS idx_grants_guild ON premium_grants(guild_id);
CREATE INDEX IF NOT EXISTS idx_grants_user ON premium_grants(user_id);

CREATE TABLE IF NOT EXISTS site_pages (
    key TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS owner_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_users (
    user_id BIGINT PRIMARY KEY,
    added_by BIGINT NOT NULL,
    added_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS customrole_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    min_level INTEGER NOT NULL DEFAULT 10,
    anchor_role_id BIGINT,
    give_enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS custom_roles (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    created_at REAL NOT NULL,
    secondary_colour INTEGER,
    holder_id BIGINT,
    PRIMARY KEY (guild_id, user_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_custom_roles_role ON custom_roles(guild_id, role_id);

CREATE TABLE IF NOT EXISTS custom_role_restrictions (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    reason TEXT,
    by BIGINT,
    at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS custom_role_give_blocks (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    reason TEXT,
    by BIGINT,
    at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS profile_hidden_roles (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    PRIMARY KEY (guild_id, user_id, role_id)
);

CREATE TABLE IF NOT EXISTS custom_role_perms (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    min_level INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS custom_role_perm_list (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    permission TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, permission)
);

CREATE TABLE IF NOT EXISTS custom_role_global_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    min_level INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS custom_role_global_perms (
    guild_id BIGINT NOT NULL,
    permission TEXT NOT NULL,
    PRIMARY KEY (guild_id, permission)
);

CREATE TABLE IF NOT EXISTS report_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'channel',
    category_id BIGINT,
    alert_channel_id BIGINT,
    closed_channel_id BIGINT,
    staff_role_id BIGINT
);

CREATE TABLE IF NOT EXISTS report_tickets (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT,
    message_channel_id BIGINT,
    message_id BIGINT,
    announce_channel_id BIGINT,
    announce_message_id BIGINT,
    reporter_id BIGINT NOT NULL,
    reporter_name TEXT,
    reporter_avatar TEXT,
    reported_user_id BIGINT,
    reported_name TEXT,
    reported_avatar TEXT,
    message_link TEXT,
    message_preview TEXT,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    claimed_by BIGINT,
    claimed_by_name TEXT,
    claimed_by_avatar TEXT,
    claimed_at REAL,
    decided_by BIGINT,
    decided_by_name TEXT,
    decided_by_avatar TEXT,
    decided_at REAL,
    decision_reason TEXT,
    created_at REAL NOT NULL,
    closed_at REAL,
    closed_by BIGINT,
    closed_by_name TEXT,
    closed_by_avatar TEXT,
    reporter_dm_channel_id BIGINT,
    reporter_dm_message_id BIGINT
);
CREATE TABLE IF NOT EXISTS report_notes (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    ticket_id BIGINT NOT NULL,
    author_id BIGINT NOT NULL,
    author_name TEXT NOT NULL,
    author_avatar TEXT,
    body TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_report_notes_ticket ON report_notes(ticket_id, created_at);
CREATE INDEX IF NOT EXISTS idx_report_tickets_guild ON report_tickets(guild_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_report_tickets_reporter ON report_tickets(guild_id, reporter_id, status);

CREATE TABLE IF NOT EXISTS report_blocks (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    reason TEXT,
    by BIGINT,
    at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS youtube_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    channel_id BIGINT
);

CREATE TABLE IF NOT EXISTS youtube_schedule (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    video_url TEXT NOT NULL,
    scheduled_at REAL NOT NULL,
    posted INTEGER NOT NULL DEFAULT 0,
    posted_at REAL
);
CREATE INDEX IF NOT EXISTS idx_youtube_schedule_guild ON youtube_schedule(guild_id, scheduled_at);

CREATE TABLE IF NOT EXISTS troll_effects (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    effect TEXT NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS fun_slaps (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    slapper_id BIGINT NOT NULL,
    slapped_id BIGINT NOT NULL,
    action TEXT NOT NULL DEFAULT 'slap',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fun_slaps_guild ON fun_slaps(guild_id, slapped_id, action);

CREATE TABLE IF NOT EXISTS youtube_tokens (
    user_id BIGINT NOT NULL,
    guild_id BIGINT,
    access_token TEXT NOT NULL,
    refresh_token TEXT,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, guild_id)
);
CREATE INDEX IF NOT EXISTS idx_youtube_tokens_user ON youtube_tokens(user_id);

CREATE TABLE IF NOT EXISTS anon_settings (
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    allow_images INTEGER NOT NULL DEFAULT 1,
    allow_links INTEGER NOT NULL DEFAULT 1,
    slowmode_seconds INTEGER NOT NULL DEFAULT 5,
    modal_only INTEGER NOT NULL DEFAULT 0,
    bump_control INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS anon_identities (
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    anon_number INTEGER NOT NULL,
    avatar_idx INTEGER NOT NULL DEFAULT 0,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL,
    last_posted_at REAL,
    PRIMARY KEY (guild_id, channel_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_anon_identities_number ON anon_identities(guild_id, channel_id, anon_number);

CREATE TABLE IF NOT EXISTS anonymous_messages (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    anon_message_id BIGINT NOT NULL,
    real_user_id BIGINT NOT NULL,
    anon_number INTEGER NOT NULL,
    content_preview TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anonymous_messages_lookup ON anonymous_messages(guild_id, channel_id, anon_message_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_anonymous_messages_unique ON anonymous_messages(guild_id, channel_id, anon_message_id);

CREATE TABLE IF NOT EXISTS anonymous_reactions (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    anon_message_id BIGINT NOT NULL,
    real_user_id BIGINT NOT NULL,
    reaction TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anonymous_reactions_lookup ON anonymous_reactions(guild_id, channel_id, anon_message_id);

CREATE TABLE IF NOT EXISTS quotes (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    guild_quote_id INTEGER NOT NULL,
    message_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    author_id BIGINT NOT NULL,
    author_name TEXT NOT NULL,
    author_username TEXT,
    author_avatar TEXT,
    content TEXT NOT NULL DEFAULT '',
    attachment_url TEXT,
    jump_url TEXT NOT NULL,
    created_at REAL NOT NULL,
    saved_at REAL NOT NULL,
    saved_by BIGINT NOT NULL,
    UNIQUE (guild_id, guild_quote_id),
    UNIQUE (guild_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_quotes_guild ON quotes(guild_id, guild_quote_id);
CREATE INDEX IF NOT EXISTS idx_quotes_author ON quotes(guild_id, author_id);

CREATE TABLE IF NOT EXISTS respect_scores (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    given INTEGER NOT NULL DEFAULT 0,
    received INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS respect_log (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    giver_id BIGINT NOT NULL,
    target_id BIGINT NOT NULL,
    delta INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_respect_log_giver ON respect_log(guild_id, giver_id, target_id, created_at);

CREATE TABLE IF NOT EXISTS ticket_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    alert_channel_id BIGINT,
    closed_channel_id BIGINT,
    category_id BIGINT,
    staff_role_id BIGINT,
    mode TEXT NOT NULL DEFAULT 'channel'
);

CREATE TABLE IF NOT EXISTS ticket_categories (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    name TEXT NOT NULL,
    parent_id BIGINT,
    premium_only INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    emoji TEXT,
    route TEXT NOT NULL DEFAULT 'channel',
    UNIQUE (guild_id, name)
);

CREATE TABLE IF NOT EXISTS tickets (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    code TEXT NOT NULL,
    opener_id BIGINT NOT NULL,
    opener_name TEXT,
    opener_avatar TEXT,
    category_id BIGINT,
    category_name TEXT,
    subject TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    claimed_by BIGINT,
    claimed_by_name TEXT,
    claimed_by_avatar TEXT,
    claimed_at REAL,
    decided_by BIGINT,
    decided_by_name TEXT,
    decided_by_avatar TEXT,
    decided_at REAL,
    decision_reason TEXT,
    created_at REAL NOT NULL,
    closed_at REAL,
    closed_by BIGINT,
    closed_by_name TEXT,
    closed_by_avatar TEXT,
    channel_id BIGINT,
    message_channel_id BIGINT,
    message_id BIGINT,
    announce_channel_id BIGINT,
    announce_message_id BIGINT,
    reporter_dm_channel_id BIGINT,
    reporter_dm_message_id BIGINT
);
CREATE INDEX IF NOT EXISTS idx_tickets_guild ON tickets(guild_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_code ON tickets(guild_id, code);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_code_guild ON tickets(guild_id, code);

CREATE TABLE IF NOT EXISTS ticket_messages (
    id SERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    ticket_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    author_id BIGINT NOT NULL,
    author_name TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    attachments TEXT,
    embeds TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticket_messages_ticket ON ticket_messages(ticket_id, created_at);

CREATE TABLE IF NOT EXISTS creator_platforms (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    platform TEXT NOT NULL,
    handle TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id, platform)
);

CREATE TABLE IF NOT EXISTS creator_alerts (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    platform TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (guild_id, user_id, platform)
);

CREATE TABLE IF NOT EXISTS creator_alert_channels (
    guild_id BIGINT PRIMARY KEY,
    channel_id BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS twitch_settings (
    guild_id BIGINT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 0,
    channel_id BIGINT
);

CREATE TABLE IF NOT EXISTS tracked_streamers (
    guild_id BIGINT NOT NULL,
    slug TEXT NOT NULL,
    PRIMARY KEY (guild_id, slug)
);
`;

