"""Danger level: confirmed on / off / reset controls for the server's levelling.

"Danger level" is just the old name for this server's levelling switch
(cogs/levels_switch.py). It is NOT a danger / warning / punishment feature:

* ON  = members earn XP from chat, voice and games; level-ups are announced.
* OFF = nobody earns XP, game rewards are 0 XP, no level-up messages.
        Everyone KEEPS the XP and levels they already have.
* RESET = permanently deletes every member's XP and levels in this server.
        It does NOT turn levelling on or off.

Every user-facing string below says what will actually change, what stays
the same, and what the buttons do -- never just "Yes" / "No" or
"Turn danger level off?", which did not tell anyone what would change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from utils import DANGER, SUCCESS, WARNING, embed as make_embed

if TYPE_CHECKING:
    from main import SocializeBot

OFF_TEXT = (
    "Levelling will be paused.\n"
    "What changes: nobody earns XP from chatting, voice, or games, game rewards become 0 XP, "
    "and no level-up messages are sent. `.rank` / `.leaderboard` will say levelling is off.\n"
    "What stays the same: everyone keeps the XP and levels they already have. "
    "They come back as soon as you turn levelling back on. Voice-time totals are kept."
)
ON_TEXT = (
    "Levelling will start again.\n"
    "What changes: members earn XP from chatting, voice, and games again, and level-up messages are sent again.\n"
    "What stays the same: nothing anyone earned before is lost."
)

RESET_TEXT = (
    "This permanently deletes **{total:,} XP** across **{count} member{s}** -- every level and XP earned in this server. "
    "Everyone goes back to 0 XP / level 0.\n"
    "What stays the same: voice-time totals are kept, and level roles already given stay. "
    "This does NOT turn levelling on or off -- that setting stays exactly as it is.\n"
    "This can't be undone."
)

# Button labels say the action, so nobody has to guess what "Yes" means.
_CONFIRM_LABELS = {
    "off": ("Yes, pause levelling", "No, keep levelling on"),
    "on": ("Yes, turn levelling on", "No, keep it paused"),
    "reset": ("Yes, delete all XP", "No, keep everyone's XP"),
}


class _ConfirmButton(discord.ui.Button):
    def __init__(self, *, label: str, style: discord.ButtonStyle, confirm: bool,
                 owner: "DangerConfirmView") -> None:
        super().__init__(label=label, style=style)
        self.confirm = confirm
        # Don't rely on .view: real discord.py sets it when the button is
        # added, but test stubs / other View implementations may not.
        self.owner = owner

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.owner
        assert isinstance(view, DangerConfirmView)
        await view.resolve(interaction, self.confirm)


class DangerConfirmView(discord.ui.View):
    """Confirmation with action-labelled buttons. Only the invoker can answer."""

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
        yes_label, no_label = _CONFIRM_LABELS[action]
        self.add_item(_ConfirmButton(label=yes_label, style=yes_style, confirm=True, owner=self))
        self.add_item(_ConfirmButton(label=no_label, style=no_style, confirm=False, owner=self))

    def _disable(self) -> None:
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

    async def resolve(self, interaction: discord.Interaction, confirmed: bool) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                embed=make_embed(
                    "Not yours",
                    "Only the person who ran the command can press these buttons. "
                    "Run the command yourself if you want to change levelling.",
                ).to_embed(),
                ephemeral=True,
            )
            return
        self.done = True
        self._disable()
        if not confirmed:
            await interaction.response.edit_message(
                embed=make_embed(
                    "Cancelled",
                    "Nothing changed. Levelling is exactly as it was before.",
                ).to_embed(), view=self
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
                embed=make_embed(
                    "Timed out",
                    "Nothing changed -- the buttons expired. Run the command again to confirm.",
                ).to_embed(),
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
        description="Pause levelling (with confirmation): nobody earns XP, games give 0 XP, everyone keeps what they already earned.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvloff(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if not self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed(
                "Levelling is already paused",
                "It's already off, so nothing changes.\n\n"
                "Right now: nobody earns XP, and game rewards are 0 XP. "
                "Everyone still keeps the XP and levels they already have.\n"
                "To start levelling again, run `.dangerlvlon`.",
                color=WARNING,
            ).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Pause levelling?",
            text=(
                "“Danger level” is just this server's levelling switch.\n\n"
                f"{OFF_TEXT}\n\n"
                "Press **Yes, pause levelling** to pause it, or **No, keep levelling on** to leave it as it is."
            ),
            action="off",
            yes_style=discord.ButtonStyle.danger,
        )

    @commands.hybrid_command(
        name="dangerlvlon",
        description="Start levelling again (with confirmation): members earn XP from chat, voice and games again.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvlon(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if self._enabled(ctx.guild.id):
            await ctx.send(embed=make_embed(
                "Levelling is already on",
                "It's already on, so nothing changes.\n\n"
                "Right now: members earn XP from chatting, voice, and games, and level-up messages are sent.\n"
                "To pause levelling, run `.dangerlvloff`.",
                color=SUCCESS,
            ).to_embed(), ephemeral=True)
            return
        await self._send_confirm(
            ctx,
            title="Turn levelling back on?",
            text=(
                "“Danger level” is just this server's levelling switch.\n\n"
                f"{ON_TEXT}\n\n"
                "Press **Yes, turn levelling on** to start it again, or **No, keep it paused** to leave it paused."
            ),
            action="on",
            yes_style=discord.ButtonStyle.success,
        )

    @commands.hybrid_command(
        name="dangerlvlreset",
        description="Permanently delete all levels and XP earned by everyone in this server (with confirmation). Does not turn levelling on or off.",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def dangerlvlreset(self, ctx: commands.Context) -> None:
        assert ctx.guild
        count, total = await self.bot.db.xp_totals(ctx.guild.id)
        if count == 0:
            await ctx.send(embed=make_embed(
                "Nothing to delete",
                "No one in this server has earned any XP yet, so there is nothing to delete.",
            ).to_embed(), ephemeral=True)
            return
        text = RESET_TEXT.format(total=total, count=count, s="" if count == 1 else "s")
        await self._send_confirm(
            ctx,
            title="Delete all XP and levels?",
            text=(
                f"{text}\n\n"
                "Press **Yes, delete all XP** to delete it permanently, or **No, keep everyone's XP** to leave it as it is."
            ),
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
            embed=make_embed(
                "Levelling is now paused",
                f"{OFF_TEXT}\n\nTo start levelling again, run `.dangerlvlon`.",
                color=WARNING,
            ).to_embed(), view=view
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
            embed=make_embed(
                "Levelling is on again",
                f"{ON_TEXT}\n\nTo pause levelling, run `.dangerlvloff`.",
                color=SUCCESS,
            ).to_embed(), view=view
        )

    async def apply_reset(self, interaction: discord.Interaction, guild_id: int, view: DangerConfirmView) -> None:
        count, total = await self.bot.db.reset_guild_xp(int(guild_id))
        await interaction.response.edit_message(
            embed=make_embed(
                "All XP and levels deleted",
                f"Deleted **{total:,} XP** across **{count} member{'s' if count != 1 else ''}** -- "
                "every level and XP in this server is gone, and everyone is back to 0 XP / level 0. "
                "Voice-time totals were kept, and level roles already granted stay. "
                "Levelling itself was not turned on or off -- that setting is exactly as it was.",
                color=SUCCESS,
            ).to_embed(),
            view=view,
        )


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(DangerLevel(bot))
