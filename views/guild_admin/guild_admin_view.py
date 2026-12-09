import discord

from utils.emoji_helpers import parse_button_emoji
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.guild_admin_manage_views import (
    RaidAdminManageChoiceView,
    open_scheduling_setup,
)
from views.guild_admin.setup_validation_view import open_setup_validation
from views.guild_admin.raid_team_views import open_raid_teams
from views.guild_admin.profession_setup_view import open_profession_setup, require_server_admin
from views.guild_admin.setup_panel import edit_setup_panel


class RaidAdminsSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Admins",
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        await edit_setup_panel(
            interaction,
            content="Manage who can create and manage raid signups.",
            embed=None,
            view=RaidAdminManageChoiceView(),
        )


class RaidTeamSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Raid Teams",
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_raid_teams(interaction)


class SchedulingSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Scheduling Channel",
            style=discord.ButtonStyle.secondary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_scheduling_setup(interaction)


class ValidateSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Validate Setup",
            style=discord.ButtonStyle.primary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_setup_validation(interaction)


class ProfessionsSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Professions", style=discord.ButtonStyle.secondary, row=0)

    async def callback(self, interaction: discord.Interaction):
        if await require_server_admin(interaction):
            await open_profession_setup(interaction)


class CloseSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Close",
            emoji=parse_button_emoji("cancel_raid"),
            style=discord.ButtonStyle.secondary,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        await edit_setup_panel(
            interaction,
            content="Setup closed.",
            embed=None,
            view=None,
        )


class GuildSetupView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)

        self.add_item(RaidAdminsSetupButton())
        self.add_item(RaidTeamSetupButton())
        self.add_item(ProfessionsSetupButton())
        self.add_item(SchedulingSetupButton())
        self.add_item(ValidateSetupButton())
        self.add_item(CloseSetupButton())
