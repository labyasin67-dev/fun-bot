"""Levelling \u2014 XP and levels: confirmed pause / resume / reset controls.

The levelling system shares one switch with `levelsystem` (cogs/levels_switch.py):
ON means members earn XP from chat, voice and games; PAUSED stops all of it and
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
    "Levelling will be paused. Nobody will earn XP from chatting, voice chat, or games. "
    "Games will give 0 XP. Everyone KEEPS the XP and levels they already have. Nothing is deleted."
)
ON_TEXT = (
    "Resume levelling? Members will earn XP from chatting, voice chat, and games again, "
    "and level up as normal."
)

RESET_TEXT = (
    "Delete everyone's XP and levels? This will delete ALL XP for EVERY member \u2014 "
    "everyone goes back to 0. This can't be undone. Voice-time totals are kept, and level "
    "roles already given are not removed. Levelling stays on, so members will start earning "
    "XP again from now on.\n\nThat's **{total:,} XP** across **{count} member{s}**."
)

# Button labels / styles per action (user-facing wording only; logic is unchanged).
_ACTION_BUTTONS = {
    "off": {
        "yes_label": "Yes, pause levelling",
        "no_label": "No, keep levelling on",
        "yes_style": discord.ButtonStyle.success,
        "no_style": discord.ButtonStyle.danger,
    },
    "on": {
        "yes_label": "Yes, resume levelling",
        "no_label": "No, keep it paused",
        "yes_style": discord.ButtonStyle.success,
        "no_style": discord.ButtonStyle.danger,
    },
    "reset": {
        "yes_label": "Yes, delete everything",
        "no_label": "No, keep everything",
        "yes_style": discord.ButtonStyle.danger,
        "no_style": discord.ButtonStyle.success,
    },
}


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
                 yes_style: discord.ButtonStyle | None = None,
                 yes_label: str | None = None, no_label: str | None = None,
                 no_style: discord.ButtonStyle | None = None) -> None:
        super().__init__(timeout=120)
        self.author_id = author_id
        self.action = action  # "off" | "on" | "reset"
        self.cog = cog
        self.guild_id = guild_id
        self.message: discord.Message | None = None
        self.done = False
        defaults = _ACTION_BUTTONS.get(action, _ACTION_BUTTONS["off"])
        if yes_style is None:
            yes_style = defaults["yes_style"]
        if yes_label is None:
            yes_label = defaults["yes_label"]
        if no_label is None:
            no_label = defaults["no_label"]
        if no_style is None:
            no_style = defaults["no_style"]
        self.add_item(_ConfirmButton(label=yes_label, style=yes_style, confirm=True))
        self.add_item(_ConfirmButton(label=no_label, style=no_style, confirm=False))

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
    """Confirmed levelling controls: .dangerlvloff / .dangerlvlon / .dangerlvlreset."""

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
                            yes_style: discord.ButtonStyle | None = None,
                            yes_label: str | None = None, no_label: str | None = None,
                            no_style: discord.ButtonStyle | None = None) -> None:
        assert ctx.guild
        view = DangerConfirmView(
            author_id=ctx.author.id, action=action, cog=self,
            guild_id=ctx.guild.id, yes_style=yes_style,
            yes_label=yes_label, no_label=no_label, no_style=no_style,
        )
        msg = await ctx.send(embed=make_embed(title, text).to_embed(), view=view, ephemeral=True)
        view.message = msg

    @commands.hybrid_command(
        name="dangerlvloff",
        description="Pause levelling (with confirmation): nobody earns XP, games give 0 XP, existing XP and levels are kept.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvloff(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if not self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed("Levelling is already paused", OFF_TEXT, color=WARNING).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Pause levelling?",
            text=f"{OFF_TEXT}\n\nAre you sure?",
            action="off",
            yes_style=discord.ButtonStyle.success,
            yes_label="Yes, pause levelling",
            no_label="No, keep levelling on",
            no_style=discord.ButtonStyle.danger,
        )

    @commands.hybrid_command(
        name="dangerlvlon",
        description="Resume levelling (with confirmation): members earn XP from chatting, voice chat, and games again.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvlon(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed("Levelling is already on", ON_TEXT, color=SUCCESS).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Resume levelling?",
            text=f"{ON_TEXT}\n\nAre you sure?",
            action="on",
            yes_style=discord.ButtonStyle.success,
            yes_label="Yes, resume levelling",
            no_label="No, keep it paused",
            no_style=discord.ButtonStyle.danger,
        )

    @commands.hybrid_command(
        name="dangerlvlreset",
        description="Delete everyone's XP and levels (with confirmation): everyone goes back to 0. This can't be undone.",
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
            title="Delete everyone's XP and levels?",
            text=f"{text}\n\nAre you sure?",
            action="reset",
            yes_style=discord.ButtonStyle.danger,
            yes_label="Yes, delete everything",
            no_label="No, keep everything",
            no_style=discord.ButtonStyle.success,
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
            embed=make_embed("Levelling paused", "Levelling paused \u2014 nobody earns XP right now. Everyone keeps the XP and levels they already have.", color=WARNING).to_embed(), view=view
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
            embed=make_embed("Levelling is back on", "Levelling is back on \u2014 members will earn XP from chatting, voice chat, and games again.", color=SUCCESS).to_embed(), view=view
        )

    async def apply_reset(self, interaction: discord.Interaction, guild_id: int, view: DangerConfirmView) -> None:
        count, total = await self.bot.db.reset_guild_xp(int(guild_id))
        await interaction.response.edit_message(
            embed=make_embed(
                "Deleted everyone's XP and levels",
                f"Deleted {total:,} XP across {count} member{'s' if count != 1 else ''} \u2014 "
                "everyone is back to 0. Voice-time totals were kept, and level roles "
                "already given were not removed. Levelling stays on.",
                color=SUCCESS,
            ).to_embed(),
            view=view,
        )


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(DangerLevel(bot))
