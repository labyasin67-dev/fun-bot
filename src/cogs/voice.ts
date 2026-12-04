import { Events, Guild } from "discord.js"
import { BaseCog } from "../base-cog"
import { SocializeBot } from "../types"
import { embed, COLOR, SUCCESS } from "../utils"

export class Voice extends BaseCog {
  setup(): void {
    this.bot.on(Events.VoiceStateUpdate, async (oldState: any, newState: any) => {
      const jtcId = await this.bot.db.getFeatureChannel(newState.guild.id, "jtc")
      if (!jtcId) return
      if (newState.channelId === jtcId && newState.member && !newState.member.user.bot) {
        try {
          const voiceChannel = await newState.guild.channels.create({ name: `${newState.member.displayName}'s Channel`, type: 2, parent: newState.channel?.parent?.id }) as any
          await newState.member.voice.setChannel(voiceChannel)
          await this.bot.db.addTempVoice(voiceChannel.id, newState.guild.id, newState.member.id, null)
        } catch {}
      }
      if (oldState.channelId && oldState.channel?.type === 2) {
        try {
          const temp = await this.bot.db.getTempVoice(oldState.channelId)
          if (temp && oldState.channel.members.size === 0) {
            await oldState.channel.delete()
            await this.bot.db.deleteTempVoice(oldState.channelId)
          }
        } catch {}
      }
    })
  }
}

export async function setup(bot: SocializeBot): Promise<void> {
  const cog = new Voice(bot)
  await cog.setup()
}
