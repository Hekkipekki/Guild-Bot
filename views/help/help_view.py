import asyncio

import discord

from utils.localization import LocalizedView, tr

from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import (
    safe_panel_edit,
    close_panel,
)
from utils.embed_theme import build_panel_embed
from utils.ui_timing import SLASH_PANEL_AUTO_DELETE_SECONDS


def _base_embed(title: str, description: str) -> discord.Embed:
    return build_panel_embed(
        title=title,
        description=description,
    )


def build_help_home_embed() -> discord.Embed:
    sections = (
        (tr("Setup Help"), tr("Configure the bot for your server.")),
        (tr("Raid Help"), tr("Create and manage raids.")),
        (tr("Player Help"), tr("Sign up and manage your character.")),
        (tr("Professions Help"), tr("Find a crafter or list the recipes you can make.")),
    )
    return _base_embed(
        tr("Guild Bot Help"),
        "\n\n".join(f"**{tr(title)}**\n{tr(description)}" for title, description in sections),
    )


def build_setup_help_embed() -> discord.Embed:
    return _base_embed(
        tr("Setup Help"),
        "\n\n".join((
            tr("Server administrators and members listed under **Admins** can use `/setup`."),
            tr("Choose the bot's language, raid admins, raid teams, scheduling channel, and professions channel."),
            tr("Raid admins use `/raid` to create a raid."),
        )),
    )


def build_raid_help_embed() -> discord.Embed:
    return _base_embed(
        tr("Raid Help"),
        "\n\n".join((
            tr("Use `/raid` to open the raid builder. Choose the raid, team, channel, date and time."),
            tr("Save a template for repeat use, or make the raid recurring so the bot posts the next signup."),
            tr("The bot reminds unanswered team members 48 and 24 hours before the raid until a comp is posted."),
            tr("Signed players on a raid team get a reminder 1 hour before the raid, including when a comp is posted."),
            tr("Use the gear button below a signup to edit the raid, build a comp, or manage signups."),
        )),
    )


def build_player_help_embed() -> discord.Embed:
    return _base_embed(
        tr("Player Help"),
        "\n\n".join((
            tr("Choose your class to sign up. Select a spec if you are adding a new character."),
            tr("Use the signup buttons to change your status. Late, Tentative, and Absence require a note."),
            tr("To report a future absence, open Scheduling, choose the raid and dates, and enter a reason."),
            tr("Open your signup options to change your character name, spec, or note."),
        )),
    )


def build_professions_help_embed() -> discord.Embed:
    return _base_embed(
        tr("Professions Help"),
        "\n\n".join((
            tr("Open Find or List Recipes below the Professions Overview. Browse a category or search the whole profession."),
            tr("Select the recipes you can make, or paste a list using Add by Name. Save Changes updates your listings."),
            tr("Click a recipe in the overview to open Wowhead, or click a crafter's name to contact them."),
            tr("Server admins and authorized raid admins can use **Admin** to add recipes for another member."),
            tr("Server administrators and Guild Bot admins can choose the professions channel in `/setup`."),
        )),
    )


class HelpSectionButton(discord.ui.Button):
    def __init__(self, label: str, section: str, row: int = 0):
        super().__init__(
            label=label,
            style=discord.ButtonStyle.secondary,
            row=row,
        )

        self.section = section

    async def callback(self, interaction: discord.Interaction):
        if self.section == "setup":
            embed = build_setup_help_embed()
        elif self.section == "raid":
            embed = build_raid_help_embed()
        elif self.section == "professions":
            embed = build_professions_help_embed()
        else:
            embed = build_player_help_embed()

        await safe_panel_edit(
            interaction,
            embed=embed,
            view=HelpView(current_section=self.section),
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                SLASH_PANEL_AUTO_DELETE_SECONDS,
            )
        )


class BackToHelpHomeButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(
            label=tr("Back"),
            style=discord.ButtonStyle.primary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await safe_panel_edit(
            interaction,
            embed=build_help_home_embed(),
            view=HelpView(),
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                SLASH_PANEL_AUTO_DELETE_SECONDS,
            )
        )


class CloseHelpButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(
            label=tr("Close"),
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await close_panel(
            interaction,
            message=tr("Help panel closed."),
        )


class HelpView(LocalizedView):
    def __init__(self, current_section: str | None = None):
        super().__init__(timeout=120)

        self.add_item(HelpSectionButton(tr("Setup Help"), "setup", row=0))
        self.add_item(HelpSectionButton(tr("Raid Help"), "raid", row=0))
        self.add_item(HelpSectionButton(tr("Player Help"), "player", row=0))
        self.add_item(HelpSectionButton(tr("Professions Help"), "professions", row=0))

        if current_section is not None:
            self.add_item(BackToHelpHomeButton(row=1))

        self.add_item(CloseHelpButton(row=1))
