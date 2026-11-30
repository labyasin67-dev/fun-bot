"""Danger level: confirmed on / off / reset controls for the server's levelling.

The danger level shares one switch with `levelsystem` (cogs/levels_switch.py):
ON means members earn XP from chat, voice and games; OFF stops all of it and
makes game rewards 0 XP. Reset wipes every member's XP/levels in the server.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from utils import DANGER, SUCCESS, WARNING, embed as make_embed

if TYPE_CHECKING:
    from main import SocializeBot

OFF_TEXT = (
    "No XP will be added from chat, voice, or games \u2014 game rewards will be 0 XP. "
    "No level-up messages will be sent. Existing levels and XP are kept and return if you turn it back on."
)
ON_TEXT = "Members will earn XP from chat, voice, and games again, and level-up messages will be sent."

RESET_TEXT = (
    "This will delete **{total:,} XP** across **{count} member{s}** \u2014 every level and XP earned in this server. "
    "Voice-time totals are kept, and level roles already granted stay. This can\u2019t be undone."
)


class _ConfirmButton(discord.ui.Button):
    def __init__(self, *, label: str, style: discord.ButtonStyle, confirm: bool) -> None:
        super().__init__(label=label, style=style)
        self.confirm = confirm

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, DangerConfirmView)
        await view.resolve(interaction, self.confirm)


class DangerConfirmView(discord.ui.View):
    """Yes/No confirmation. Only the person who ran the command can answer."""

    def __init__(self, *, author_id: int, action: str, cog: "DangerLevel", guild_id: int,
                 yes_style: discord.ButtonStyle) -> None:
        super().__init__(timeout=120)
        self.author_id = author_id
        self.action = action  # "off" | "on" | "reset"
        self.cog = cog
        self.guild_id = guild_id
        self.message: discord.Message | None = None
        self.done = False
        no_style = discord.ButtonStyle.success if yes_style == discord.ButtonStyle.danger else discord.ButtonStyle.danger
        self.add_item(_ConfirmButton(label="Yes", style=yes_style, confirm=True))
        self.add_item(_ConfirmButton(label="No", style=no_style, confirm=False))

    def _disable(self) -> None:
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

    async def resolve(self, interaction: discord.Interaction, confirmed: bool) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                embed=make_embed("Not yours", "Only the person who ran the command can confirm this.").to_embed(),
                ephemeral=True,
            )
            return
        self.done = True
        self._disable()
        if not confirmed:
            await interaction.response.edit_message(
                embed=make_embed("Cancelled", "Nothing changed.").to_embed(), view=self
            )
            self.stop()
            return
        if self.action == "off":
            await self.cog.apply_off(interaction, self.guild_id, self)
        elif self.action == "on":
            await self.cog.apply_on(interaction, self.guild_id, self)
        else:
            await self.cog.apply_reset(interaction, self.guild_id, self)
        self.stop()

    async def on_timeout(self) -> None:
        if self.done or self.message is None:
            return
        self._disable()
        try:
            await self.message.edit(
                embed=make_embed("Timed out", "Nothing changed \u2014 run the command again to confirm.").to_embed(),
                view=self,
            )
        except discord.HTTPException:
            pass


class DangerLevel(commands.Cog):
    """Confirmed danger-level controls: .dangerlvloff / .dangerlvlon / .dangerlvlreset."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot

    def _switch(self):
        return self.bot.get_cog("LevelsSwitch")

    def _enabled(self, guild_id: int) -> bool:
        switch = self._switch()
        if switch is not None:
            return switch.is_enabled(int(guild_id))
        return int(guild_id) not in getattr(self.bot, "levels_off_guilds", set())

    async def _send_confirm(self, ctx: commands.Context, *, title: str, text: str, action: str,
                            yes_style: discord.ButtonStyle) -> None:
        assert ctx.guild
        view = DangerConfirmView(
            author_id=ctx.author.id, action=action, cog=self,
            guild_id=ctx.guild.id, yes_style=yes_style,
        )
        msg = await ctx.send(embed=make_embed(title, text).to_embed(), view=view, ephemeral=True)
        view.message = msg

    @commands.hybrid_command(
        name="dangerlvloff",
        description="Turn the danger level off (with confirmation): no XP is added and games reward 0 XP.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvloff(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if not self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed("Danger level is already off", OFF_TEXT, color=WARNING).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Turn danger level off?",
            text=f"{OFF_TEXT}\n\nAre you sure?",
            action="off",
            yes_style=discord.ButtonStyle.danger,
        )

    @commands.hybrid_command(
        name="dangerlvlon",
        description="Turn the danger level back on (with confirmation).",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvlon(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed("Danger level is already on", ON_TEXT, color=SUCCESS).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Turn danger level on?",
            text=f"{ON_TEXT}\n\nAre you sure?",
            action="on",
            yes_style=discord.ButtonStyle.success,
        )

    @commands.hybrid_command(
        name="dangerlvlreset",
        description="Delete all levels and XP earned by every user on this server (with confirmation).",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvlreset(self, ctx: commands.Context) -> None:
        assert ctx.guild
        count, total = await self.bot.db.xp_totals(ctx.guild.id)
        if count == 0:
            await ctx.send(embed=make_embed("Nothing to delete", "No one in this server has earned any XP yet.").to_embed(), ephemeral=True)
            return
        text = RESET_TEXT.format(total=total, count=count, s="" if count == 1 else "s")
        await self._send_confirm(
            ctx,
            title="Delete ALL levels and XP?",
            text=f"{text}\n\nAre you sure?",
            action="reset",
            yes_style=discord.ButtonStyle.danger,
        )

    async def apply_off(self, interaction: discord.Interaction, guild_id: int, view: DangerConfirmView) -> None:
        switch = self._switch()
        if switch is None:
            await interaction.response.edit_message(
                embed=make_embed("Still starting", "The levels module is still starting. Try again in a moment.", color=WARNING).to_embed(),
                view=view,
            )
            return
        await switch.set_enabled(int(guild_id), False)
        await interaction.response.edit_message(
            embed=make_embed("Danger level is off", OFF_TEXT, color=WARNING).to_embed(), view=view
        )

    async def apply_on(self, interaction: discord.Interaction, guild_id: int, view: DangerConfirmView) -> None:
        switch = self._switch()
        if switch is None:
            await interaction.response.edit_message(
                embed=make_embed("Still starting", "The levels module is still starting. Try again in a moment.", color=WARNING).to_embed(),
                view=view,
            )
            return
        await switch.set_enabled(int(guild_id), True)
        await interaction.response.edit_message(
            embed=make_embed("Danger level is on", ON_TEXT, color=SUCCESS).to_embed(), view=view
        )

    async def apply_reset(self, interaction: discord.Interaction, guild_id: int, view: DangerConfirmView) -> None:
        count, total = await self.bot.db.reset_guild_xp(int(guild_id))
        await interaction.response.edit_message(
            embed=make_embed(
                "Levels reset",
                f"Deleted **{total:,} XP** across **{count} member{'s' if count != 1 else ''}** \u2014 "
                "every level and XP in this server is gone. Voice-time totals were kept, and level roles "
                "already granted stay. The danger level itself was not changed.",
                color=SUCCESS,
            ).to_embed(),
            view=view,
        )


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(DangerLevel(bot))
