"""Self-role panels and moderator role commands."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from utils import COLOR, DANGER, SUCCESS, embed as make_embed, text_layout
from cogs.components_v2 import action_row, disable_all_buttons, merge_card_and_view, merge_cards, merge_content_and_card, merge_content_into_layout

if TYPE_CHECKING:
    from main import SocializeBot


class SelfRoleButton(discord.ui.DynamicItem[discord.ui.Button], template=r"selfrole:(?P<role_id>[0-9]+)"):
    def __init__(self, role_id: int, label: str = "Role", emoji: str | None = None, style: str | None = None, button_label: str | None = None) -> None:
        self.role_id = role_id
        self.style = style
        style_map = {
            "primary": discord.ButtonStyle.primary,
            "secondary": discord.ButtonStyle.secondary,
            "success": discord.ButtonStyle.success,
            "danger": discord.ButtonStyle.danger,
        }
        btn_style = style_map.get(style, discord.ButtonStyle.secondary) if style else discord.ButtonStyle.secondary
        kwargs: dict = {
            "style": btn_style,
            "label": button_label or f"@{label[:79]}",
            "custom_id": f"selfrole:{role_id}",
        }
        if emoji:
            kwargs["emoji"] = emoji
        super().__init__(discord.ui.Button(**kwargs))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: object) -> SelfRoleButton:
        return cls(int(match["role_id"]))  # type: ignore[index]

    async def callback(self, interaction: discord.Interaction) -> None:
        await toggle_self_role(interaction, self.role_id)


async def toggle_self_role(interaction: discord.Interaction, role_id: int) -> None:
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(view=text_layout("This only works in a server."), ephemeral=True)
        return
    role = interaction.guild.get_role(role_id)
    if role is None:
        await interaction.response.send_message(view=text_layout("That role no longer exists. Ask a mod to update the panel."), ephemeral=True)
        return
    me = interaction.guild.me
    if me is None or role >= me.top_role or role.is_default() or role.managed:
        await interaction.response.send_message(view=text_layout("I can't assign that role. It may be above me or managed."), ephemeral=True)
        return
    member = interaction.user
    await interaction.response.defer(ephemeral=True)
    try:
        if role in member.roles:
            await member.remove_roles(role, reason="Self-role panel")
            msg = f"Removed {role.mention}."
        else:
            rows = await interaction.client.db.self_roles(interaction.guild.id)
            exclusive = any(bool(r["exclusive"]) for r in rows)
            if exclusive:
                for r in rows:
                    existing = interaction.guild.get_role(int(r["role_id"]))
                    if existing and existing in member.roles and existing.id != role_id:
                        await member.remove_roles(existing, reason="Self-role panel (single role)")
            await member.add_roles(role, reason="Self-role panel")
            msg = f"Gave you {role.mention}."
    except discord.Forbidden:
        msg = "I don't have permission to change that role."
    except discord.HTTPException:
        msg = "I couldn't update your roles just then. Try again."
    await interaction.followup.send(view=text_layout(msg), ephemeral=True)


def build_self_role_view(rows, description: str | None = None) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=None)
    if description:
        view.add_item(discord.ui.TextDisplay(description))
    for i, row in enumerate(rows[:25]):
        role_id = int(row["role_id"])
        label = row["label"]
        style = row["style"] if "style" in row.keys() else None
        emoji = row["emoji"]
        try:
            btn = SelfRoleButton(role_id, label, emoji, style, button_label="Equip")
        except (discord.HTTPException, TypeError, ValueError):
            btn = SelfRoleButton(role_id, label, None, style, button_label="Equip")
        text = discord.ui.TextDisplay(f"@{label[:79]}")
        view.add_item(action_row(text, btn))
    return view


def can_manage_role(actor: discord.Member, bot_member: discord.Member, role: discord.Role) -> str | None:
    if role.is_default() or role.managed:
        return "I can't change a managed or @everyone role."
    if role >= bot_member.top_role:
        return "That role is higher than or equal to my highest role."
    if actor != actor.guild.owner and role >= actor.top_role:
        return "That role is higher than or equal to your highest role."
    return None


class Roles(commands.Cog):
    """Self-role panels and moderator role tools."""

    def __init__(self, bot: SocializeBot) -> None:
        self.bot = bot
        bot.add_dynamic_items(SelfRoleButton)

    @commands.hybrid_group(name="selfrole", description="Manage the self-role button panel.", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    async def selfrole(self, ctx: commands.Context) -> None:
        await ctx.send(view=(make_embed(
                "Self-roles",
                "• `.selfrole add @role [label] [emoji]` — add a role to the panel\n"
                "• `.selfrole remove @role` — take it off the panel\n"
                "• `.selfrole list` — show configured roles\n"
                "• `.selfrole panel` — post the button panel in this channel",
            )).to_layout())

    @selfrole.command(name="add", description="Add a role to the self-role panel.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    @app_commands.describe(role="Role members can pick.", label="Button label. Defaults to the role name.", emoji="Optional emoji for the button.")
    async def selfrole_add(self, ctx: commands.Context, role: discord.Role, label: str | None = None, emoji: str | None = None) -> None:
        assert ctx.guild and isinstance(ctx.author, discord.Member) and ctx.guild.me
        err = can_manage_role(ctx.author, ctx.guild.me, role)
        if err:
            await ctx.send(view=(make_embed("Can't use that role", err, color=DANGER)).to_layout(), ephemeral=True)
            return
        existing = await self.bot.db.self_roles(ctx.guild.id)
        if any(int(r["role_id"]) == role.id for r in existing) is False and len(existing) >= 25:
            await ctx.send(view=(make_embed("Panel is full", "You can have at most 25 self-roles.", color=DANGER)).to_layout(), ephemeral=True)
            return
        await self.bot.db.add_self_role(ctx.guild.id, role.id, (label or role.name)[:80], emoji)
        try:
            me = ctx.guild.me
            if me is not None and me.top_role is not None:
                await role.edit(position=1, reason="Place self-role near the bottom so custom roles show on top")
        except discord.HTTPException:
            pass
        await ctx.send(view=(make_embed("Self-role added", f"{role.mention} is on the panel. Run `.selfrole panel` to post or refresh it.", color=SUCCESS)).to_layout())

    @selfrole.command(name="remove", description="Remove a role from the self-role panel.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    async def selfrole_remove(self, ctx: commands.Context, role: discord.Role) -> None:
        assert ctx.guild
        ok = await self.bot.db.remove_self_role(ctx.guild.id, role.id)
        if not ok:
            await ctx.send(view=(make_embed("Not on the panel", f"{role.mention} isn't a self-role.", color=DANGER)).to_layout(), ephemeral=True)
            return
        await ctx.send(view=(make_embed("Self-role removed", f"{role.mention} is no longer on the panel. Post a new panel with `.selfrole panel`.", color=SUCCESS)).to_layout())

    @selfrole.command(name="list", description="List the roles on the self-role panel.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    async def selfrole_list(self, ctx: commands.Context) -> None:
        assert ctx.guild
        rows = await self.bot.db.self_roles(ctx.guild.id)
        if not rows:
            await ctx.send(view=(make_embed("No self-roles", "Add some with `.selfrole add @role`.")).to_layout())
            return
        lines = []
        for row in rows:
            role = ctx.guild.get_role(int(row["role_id"]))
            mention = role.mention if role else f"`{row['role_id']}` (deleted)"
            emoji = f"{row['emoji']} " if row["emoji"] else ""
            lines.append(f"{emoji}{mention} — {row['label']}")
        await ctx.send(view=(make_embed("Self-roles", "\n".join(lines))).to_layout())

    @selfrole.command(name="panel", description="Post the self-role button panel in this channel.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    async def selfrole_panel(self, ctx: commands.Context) -> None:
        assert ctx.guild
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send(view=(make_embed("Can't post here", "Use a text channel.", color=DANGER)).to_layout(), ephemeral=True)
            return
        try:
            await self.post_panel(ctx.channel)
        except ValueError as err:
            await ctx.send(view=(make_embed("No self-roles", str(err), color=DANGER)).to_layout(), ephemeral=True)

    async def post_panel(self, channel: discord.TextChannel, message: str | None = None, title: str | None = None, description: str | None = None) -> discord.Message:
        rows = await self.bot.db.self_roles(channel.guild.id)
        if not rows:
            raise ValueError("Add some first with `.selfrole add @role`.")
        view = build_self_role_view(rows, description=description or "Click a button to add or remove a role.")
        if message:
            await channel.send(message)
        return await channel.send(view=view)


async def setup(bot: SocializeBot) -> None:
    await bot.add_cog(Roles(bot))
