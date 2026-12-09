import asyncio

import discord

from data.guild_settings_store import update_guild_settings
from utils.localization import LANGUAGE_NAMES, LocalizedView, activate_language, guild_language, tr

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


class LanguageButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label=tr("Language"), style=discord.ButtonStyle.secondary, row=0)

    async def callback(self, interaction: discord.Interaction):
        if await require_server_admin(interaction):
            await edit_setup_panel(
                interaction,
                content=tr("Choose the language for this server's bot menus and messages."),
                view=LanguageView(guild_language(interaction.guild_id)),
            )


class LanguageView(LocalizedView):
    def __init__(self, current_language: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        selector = discord.ui.Select(
            placeholder=tr("Select a language"),
            options=[discord.SelectOption(label=name, value=code, default=code == current_language)
                     for code, name in LANGUAGE_NAMES.items()],
        )
        selector.callback = self.select
        self.selector = selector
        self.add_item(selector)

    async def select(self, interaction: discord.Interaction):
        if not await require_server_admin(interaction):
            return
        from views.guild_admin.guild_admin_helpers import build_guild_config_embed
        from services.bot.localized_panel_service import refresh_localized_panels

        language = self.selector.values[0]
        changed = guild_language(interaction.guild_id) != language
        if changed:
            update_guild_settings(interaction.guild_id, {"language": language})
        activate_language(interaction.guild_id)
        await edit_setup_panel(
            interaction, content=tr("Language set to {0}.", LANGUAGE_NAMES[language]),
            embed=build_guild_config_embed(interaction.guild), view=GuildSetupView(),
        )
        if changed:
            asyncio.create_task(refresh_localized_panels(interaction.client, interaction.guild))

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        from views.guild_admin.guild_admin_helpers import build_guild_config_embed

        await edit_setup_panel(interaction, embed=build_guild_config_embed(interaction.guild), view=GuildSetupView())


class RaidAdminsSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Admins"),
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        await edit_setup_panel(
            interaction,
            content=tr("Manage who can create and manage raid signups."),
            embed=None,
            view=RaidAdminManageChoiceView(),
        )


class RaidTeamSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Raid Teams"),
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_raid_teams(interaction)


class SchedulingSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Scheduling Channel"),
            style=discord.ButtonStyle.secondary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_scheduling_setup(interaction)


class ValidateSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Validate Setup"),
            style=discord.ButtonStyle.primary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        await open_setup_validation(interaction)


class ProfessionsSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label=tr("Professions"), style=discord.ButtonStyle.secondary, row=0)

    async def callback(self, interaction: discord.Interaction):
        if await require_server_admin(interaction):
            await open_profession_setup(interaction)


class CloseSetupButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Close"),
            emoji=parse_button_emoji("cancel_raid"),
            style=discord.ButtonStyle.secondary,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        await edit_setup_panel(
            interaction,
            content=tr("Setup closed."),
            embed=None,
            view=None,
        )


class GuildSetupView(LocalizedView):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)

        self.add_item(RaidAdminsSetupButton())
        self.add_item(RaidTeamSetupButton())
        self.add_item(ProfessionsSetupButton())
        self.add_item(LanguageButton())
        self.add_item(SchedulingSetupButton())
        self.add_item(ValidateSetupButton())
        self.add_item(CloseSetupButton())
