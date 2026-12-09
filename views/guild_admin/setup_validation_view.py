from __future__ import annotations

import discord

from utils.localization import tr

from services.guild.setup_validation_service import (
    SetupValidationReport,
    ValidationState,
    repair_scheduling_panel,
    validate_guild_setup,
)
from utils.embed_theme import build_panel_embed
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.setup_panel import SetupAdminView, edit_setup_panel, extend_setup_timer


_STATE_ICON = {
    ValidationState.OK: "✅",
    ValidationState.WARNING: "⚠️",
    ValidationState.ERROR: "❌",
}


def build_setup_validation_embed(
    guild: discord.Guild,
    report: SetupValidationReport,
) -> discord.Embed:
    if report.is_healthy:
        summary = tr("All configured channels and permanent panels passed validation.")
    else:
        summary = (
            tr("Found **{0}** error(s) and **{1}** warning(s).", report.error_count, report.warning_count)
        )

    embed = build_panel_embed(
        title=tr("Setup Validation — {0}", guild.name),
        description=summary,
    )
    for item in report.items:
        embed.add_field(
            name=f"{_STATE_ICON[item.state]} {item.label}",
            value=item.detail,
            inline=False,
        )
    return embed


async def _show_report(
    interaction: discord.Interaction,
    *,
    content: str | None = None,
) -> None:
    guild = interaction.guild
    if guild is None:
        if interaction.response.is_done():
            await interaction.followup.send(
                tr("⚠ This command can only be used in a server."),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                tr("⚠ This command can only be used in a server."),
                ephemeral=True,
            )
        return

    extend_setup_timer(interaction)
    if not interaction.response.is_done():
        await interaction.response.defer()

    report = await validate_guild_setup(guild)
    await edit_setup_panel(
        interaction,
        content=content,
        embed=build_setup_validation_embed(guild, report),
        view=SetupValidationView(),
    )


class RefreshValidationButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Refresh"),
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        await _show_report(interaction, content=tr("Validation refreshed."))


class RepairSchedulingButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Repair Scheduling"),
            style=discord.ButtonStyle.primary,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                tr("⚠ This command can only be used in a server."), ephemeral=True
            )
            return

        extend_setup_timer(interaction)
        await interaction.response.defer()
        _, message = await repair_scheduling_panel(interaction.client, guild)
        await _show_report(interaction, content=message)


class BackToSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Back"),
            style=discord.ButtonStyle.secondary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                tr("⚠ This command can only be used in a server."), ephemeral=True
            )
            return

        from views.guild_admin.guild_admin_helpers import build_guild_config_embed
        from views.guild_admin.guild_admin_view import GuildSetupView

        await edit_setup_panel(
            interaction,
            content=None,
            embed=build_guild_config_embed(guild),
            view=GuildSetupView(),
        )


class SetupValidationView(SetupAdminView):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.add_item(RefreshValidationButton())
        self.add_item(RepairSchedulingButton())
        self.add_item(BackToSetupButton())


async def open_setup_validation(interaction: discord.Interaction) -> None:
    await _show_report(interaction)
