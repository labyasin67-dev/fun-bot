import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { COLOR, DANGER, SUCCESS, WARNING, embed, textLayout } from "../utils"
import { Message } from "discord.js"

const YOUTUBE_URL_RE = /(?:https?:\/)?(?:www\.)?(?:youtube\.com\/watch\?v=|youtu\.be\/)([A-Za-z0-9_-]{11})/

export function extractVideoId(url: string): string | null {
  const m = YOUTUBE_URL_RE.exec(url.trim())
  return m ? m[1] : null
}

class YoutubeScheduleModal {
  private cog: any

  constructor(cog: any) {
    this.cog = cog
  }

  build(): any {
    const { TextInputBuilder, TextInputStyle, ModalBuilder, ActionRowBuilder } = require("discord.js")
    const videoLink = new TextInputBuilder()
      .setCustomId("yt_video_link")
      .setLabel("YouTube video link")
      .setPlaceholder("https://youtube.com/watch?v=...")
      .setRequired(true)
      .setMaxLength(200)
      .setStyle(TextInputStyle.Short)
    const channel = new TextInputBuilder()
      .setCustomId("yt_channel")
      .setLabel("Destination channel (ID or #mention)")
      .setPlaceholder("#announcements or 123456789")
      .setRequired(true)
      .setMaxLength(50)
      .setStyle(TextInputStyle.Short)
    const scheduledAt = new TextInputBuilder()
      .setCustomId("yt_scheduled_at")
      .setLabel("Schedule time (ISO 8601 or seconds from now)")
      .setPlaceholder("2026-12-01T20:00:00 or 3600")
      .setRequired(true)
      .setMaxLength(50)
      .setStyle(TextInputStyle.Short)
    const row1 = new ActionRowBuilder().addComponents(videoLink)
    const row2 = new ActionRowBuilder().addComponents(channel)
    const row3 = new ActionRowBuilder().addComponents(scheduledAt)
    return new ModalBuilder().setCustomId("yt_schedule_modal").setTitle("Schedule YouTube Post").addComponents(row1, row2, row3)
  }

  async onSubmit(interaction: any): Promise<void> {
    if (!interaction.guild) return
    const videoLink = interaction.fields?.getTextInputValue?.("yt_video_link") ?? ""
    const channelInput = interaction.fields?.getTextInputValue?.("yt_channel") ?? ""
    const scheduledAtInput = interaction.fields?.getTextInputValue?.("yt_scheduled_at") ?? ""

    const videoId = extractVideoId(videoLink)
    if (!videoId) {
      await interaction.response.sendMessage(embed("Invalid link", "That doesn't look like a YouTube URL.", { color: DANGER }).toLayout(), { ephemeral: true })
      return
    }

    let target: any = null
    const raw = channelInput.trim()
    const m = raw.match(/<#(\d+)>/)
    if (m) {
      target = interaction.guild.channels.cache.get(m[1])
    } else if (/^\d+$/.test(raw)) {
      target = interaction.guild.channels.cache.get(raw)
    }
    if (!target) {
      await interaction.response.sendMessage(embed("Invalid channel", "Could not resolve that channel.", { color: DANGER }).toLayout(), { ephemeral: true })
      return
    }

    const rawTime = scheduledAtInput.trim()
    let runAt: number
    try {
      if (/^\d+$/.test(rawTime)) {
        runAt = Date.now() / 1000 + Number(rawTime)
      } else {
        runAt = new Date(rawTime).getTime() / 1000
      }
    } catch {
      await interaction.response.sendMessage(embed("Invalid time", "Use ISO 8601 (e.g. 2026-12-01T20:00:00) or seconds from now (e.g. 3600).", { color: DANGER }).toLayout(), { ephemeral: true })
      return
    }

    if (runAt <= Date.now() / 1000) {
      await interaction.response.sendMessage(embed("Time in the past", "Schedule a time in the future.", { color: DANGER }).toLayout(), { ephemeral: true })
      return
    }

    const sid = await this.cog.bot.db.addYoutubeSchedule(interaction.guild.id, target.id, "https://youtu.be/" + videoId, runAt)
    await interaction.response.sendMessage(embed(
      "YouTube post scheduled",
      "Video: https://youtu.be/" + videoId + "\nChannel: " + target.toString() + "\nTime: <t:" + Math.floor(runAt) + ":F>",
      { color: SUCCESS },
    ).toLayout(), { ephemeral: true })
  }
}

export class YoutubeGroup {
  private cog: any

  constructor(cog: any) {
    this.cog = cog
  }

  async cogEnabled(guildId: string): Promise<boolean> {
    return await this.cog.bot.db.isYoutubeEnabled(guildId)
  }

  async getValidAccessToken(guildId: string, userId: string): Promise<string | null> {
    const row = await this.cog.bot.db.getYoutubeToken(Number(userId), Number(guildId))
    if (!row) return null

    const accessToken = row.access_token
    const refreshToken = row.refresh_token
    const expiresAt = row.expires_at

    if (expiresAt - Date.now() / 1000 > 60) return accessToken

    const clientId = process.env.YOUTUBE_CLIENT_ID
    const clientSecret = process.env.YOUTUBE_CLIENT_SECRET
    if (!clientId || !clientSecret) return null

    try {
      const resp = await fetch("https://oauth2.googleapis.com/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: "client_id=" + encodeURIComponent(clientId) + "&client_secret=" + encodeURIComponent(clientSecret) + "&refresh_token=" + encodeURIComponent(refreshToken ?? "") + "&grant_type=refresh_token",
      })
      if (resp.status !== 200) return null
      const data = (await resp.json()) as { access_token?: string; refresh_token?: string; expires_in?: number }
      const newAccessToken = data.access_token
      const newExpiresAt = Date.now() / 1000 + (data.expires_in ?? 3600)
      await this.cog.bot.db.saveYoutubeToken(Number(userId), Number(guildId), newAccessToken, refreshToken ?? null, newExpiresAt)
      return newAccessToken ?? null
    } catch {
      return null
    }
  }

  async post(interaction: any): Promise<void> {
    if (!interaction.guild) return
    if (!(await this.cogEnabled(interaction.guild.id))) {
      await interaction.response.sendMessage(embed("Disabled", "YouTube is disabled in this server. Enable it in the dashboard.", { color: WARNING }).toLayout(), { ephemeral: true })
      return
    }
    const token = await this.getValidAccessToken(interaction.guild.id, interaction.user.id)
    if (!token) {
      await interaction.response.sendMessage(embed(
        "YouTube Not Authenticated",
        "You need to authenticate with YouTube first. Use `/youtube auth` to get started.",
        { color: WARNING },
      ).toLayout(), { ephemeral: true })
      return
    }
    await interaction.response.showModal(new YoutubeScheduleModal(this.cog).build())
  }

  async embed(interaction: any, link: string): Promise<void> {
    if (!interaction.guild) return
    if (!(await this.cogEnabled(interaction.guild.id))) {
      await interaction.response.sendMessage(embed("Disabled", "YouTube is disabled in this server. Enable it in the dashboard.", { color: WARNING }).toLayout(), { ephemeral: true })
      return
    }
    const videoId = extractVideoId(link)
    if (!videoId) {
      await interaction.response.sendMessage(embed("Invalid link", "That doesn't look like a YouTube URL.", { color: DANGER }).toLayout(), { ephemeral: true })
      return
    }
    await interaction.response.sendMessage(textLayout("https://youtu.be/" + videoId))
  }

  async auth(interaction: any): Promise<void> {
    const clientId = process.env.YOUTUBE_CLIENT_ID
    if (!clientId) {
      await interaction.response.sendMessage(embed(
        "YouTube Auth Not Configured",
        "YouTube OAuth client ID is not set. Ask the bot owner to set the `YOUTUBE_CLIENT_ID` environment variable.",
        { color: DANGER },
      ).toLayout(), { ephemeral: true })
      return
    }
    const authUrl = "https://accounts.google.com/o/oauth2/v2/auth"
    const params = new URLSearchParams({
      client_id: clientId,
      redirect_uri: "urn:ietf:wg:oauth:2.0:oob",
      response_type: "code",
      scope: "https://www.googleapis.com/auth/youtube.upload",
      access_type: "offline",
      prompt: "consent",
    })
    const url = authUrl + "?" + params.toString()
    const e = embed(
      "YouTube Auth",
      "1. [Click here to authenticate with YouTube](" + url + ")\n"
      + "2. Log in and grant permissions\n"
      + "3. Copy the authorization code\n"
      + "4. Run `/youtube auth code:<code>` with the code you received",
      { color: COLOR },
    )
    await interaction.response.sendMessage(e.toLayout(), { ephemeral: true })
  }

  async authCode(interaction: any, code: string): Promise<void> {
    if (!interaction.guild) return
    const clientId = process.env.YOUTUBE_CLIENT_ID
    const clientSecret = process.env.YOUTUBE_CLIENT_SECRET
    if (!clientId || !clientSecret) {
      await interaction.response.sendMessage(embed(
        "YouTube Auth Not Configured",
        "YouTube OAuth client ID or secret is not set. Ask the bot owner to configure them.",
        { color: DANGER },
      ).toLayout(), { ephemeral: true })
      return
    }

    try {
      const resp = await fetch("https://oauth2.googleapis.com/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: "client_id=" + encodeURIComponent(clientId) + "&client_secret=" + encodeURIComponent(clientSecret) + "&code=" + encodeURIComponent(code) + "&grant_type=authorization_code&redirect_uri=urn:ietf:wg:oauth:2.0:oob",
      })
      if (resp.status !== 200) {
        const errorText = await resp.text()
        await interaction.response.sendMessage(embed(
          "YouTube Auth Failed",
          "Failed to exchange code: " + errorText.slice(0, 200),
          { color: DANGER },
        ).toLayout(), { ephemeral: true })
        return
      }
      const data = (await resp.json()) as { access_token?: string; refresh_token?: string; expires_in?: number }

      const accessToken = data.access_token
      const refreshToken = data.refresh_token
      const expiresIn = data.expires_in ?? 3600
      const expiresAt = Date.now() / 1000 + expiresIn

      await this.cog.bot.db.saveYoutubeToken(interaction.user.id, interaction.guild.id, accessToken, refreshToken, expiresAt)

      await interaction.response.sendMessage(embed(
        "YouTube Auth Success",
        "YouTube authentication complete! You can now schedule posts.",
        { color: SUCCESS },
      ).toLayout(), { ephemeral: true })
    } catch (exc: any) {
      await interaction.response.sendMessage(embed(
        "YouTube Auth Failed",
        "Error: " + String(exc).slice(0, 200),
        { color: DANGER },
      ).toLayout(), { ephemeral: true })
    }
  }

  async search(interaction: any, text: string): Promise<void> {
    if (!interaction.guild) return
    if (!(await this.cogEnabled(interaction.guild.id))) {
      await interaction.response.sendMessage(embed("Disabled", "YouTube is disabled in this server. Enable it in the dashboard.", { color: WARNING }).toLayout(), { ephemeral: true })
      return
    }
    try {
      const resp = await fetch("https://www.youtube.com/results?search_query=" + encodeURIComponent(text))
      const html = await resp.text()
      const videoIdMatch = html.match(/"videoId":"([A-Za-z0-9_-]{11})"/)
      if (!videoIdMatch) {
        await interaction.response.sendMessage(embed("YouTube Search Failed", "No results found.", { color: WARNING }).toLayout(), { ephemeral: true })
        return
      }
      const videoId = videoIdMatch[1]
      await interaction.response.sendMessage(textLayout("https://youtu.be/" + videoId))
    } catch (exc: any) {
      await interaction.response.sendMessage(embed(
        "YouTube Search Failed",
        "Error: " + String(exc).slice(0, 200),
        { color: DANGER },
      ).toLayout(), { ephemeral: true })
    }
  }

  async scheduled(interaction: any): Promise<void> {
    if (!interaction.guild) return
    if (!(await this.cogEnabled(interaction.guild.id))) {
      await interaction.response.sendMessage(embed("Disabled", "YouTube is disabled in this server. Enable it in the dashboard.", { color: WARNING }).toLayout(), { ephemeral: true })
      return
    }
    const rows = await this.cog.bot.db.listYoutubeSchedule(interaction.guild.id)
    if (!rows || rows.length === 0) {
      await interaction.response.sendMessage(embed("Scheduled YouTube posts", "No scheduled posts.", { color: WARNING }).toLayout(), { ephemeral: true })
      return
    }
    const lines: string[] = []
    for (const row of rows) {
      const ch = interaction.guild.channels.cache.get(String(row.channel_id))
      const chName = ch?.name ?? "ID " + row.channel_id
      lines.push("\u2022 <t:" + Math.floor(Number(row.scheduled_at)) + ":F> \u2014 " + row.video_url + " in #" + chName)
    }
    const e = embed("Scheduled YouTube posts", lines.join("\n"), { color: COLOR })
    await interaction.response.sendMessage(e.toLayout(), { ephemeral: true })
  }
}

export class YoutubeCog extends BaseCog {
  private youtube: YoutubeGroup

  constructor(bot: SocializeBot) {
    super(bot)
    this.youtube = new YoutubeGroup(this)
  }

  setup(): void {
    // Slash commands for youtube are registered via the dashboard / command handler
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new YoutubeCog(bot)
  cog.setup()
}
