import asyncio
import discord

from utils.localization import LocalizedView, tr
import config

from services.character.character_service import get_user_characters
from services.signup.signup_service import set_user_spec
from services.signup.signup_ui_service import (
    refresh_and_show_signup_options_from_channel,
)
from utils.ui_timing import (
    CHARACTER_MENU_AUTO_DELETE_SECONDS,
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
)
from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import safe_panel_edit
from views.signup.main.shared import parse_spec_emoji
from views.signup.character.character_add_view import AddCharacterClassView
from views.signup.character.character_manage_view import ManageCharactersView
from views.spec_select import spec_label


class CharacterSelect(discord.ui.Select):
    def __init__(
        self,
        guild_id: int,
        user_id: int,
        parent_message_id: int,
        filter_class: str | None = None,
    ):
        self.guild_id = guild_id
        self.parent_message_id = parent_message_id
        self.user_id = user_id
        self.filter_class = filter_class

        characters = [
            char for char in get_user_characters(guild_id, user_id)
            if char.get("class") in config.CLASSES
        ]

        if filter_class:
            characters = [c for c in characters if c["class"] == filter_class]

        self.filtered_characters = characters
        options = []

        for i, char in enumerate(characters):
            emoji = parse_spec_emoji(char["spec"])
            spec = spec_label(char["spec"], char.get("role") or "")

            options.append(
                discord.SelectOption(
                    label=char["name"],
                    description=f"{char['class']} • {spec}",
                    value=str(i),
                    emoji=emoji,
                )
            )

        options.append(
            discord.SelectOption(
                label=tr("Add Character"),
                value="add",
                emoji="➕",
            )
        )

        options.append(
            discord.SelectOption(
                label=tr("Manage Characters"),
                value="manage",
                emoji="⚙️",
            )
        )

        placeholder = tr("Select your saved character")
        if filter_class:
            placeholder = tr("Select your {0} character", filter_class)

        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        value = self.values[0]

        # ADD CHARACTER
        if value == "add":
            await safe_panel_edit(
                interaction,
                content=tr("Choose a class to save as a character:"),
                view=AddCharacterClassView(
                    self.guild_id,
                    interaction.user.id,
                    self.parent_message_id,
                    preselected_class=self.filter_class,
                ),
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction, CHARACTER_MENU_AUTO_DELETE_SECONDS
                )
            )
            return

        # MANAGE CHARACTERS
        if value == "manage":
            await safe_panel_edit(
                interaction,
                content=tr("Manage your saved characters:"),
                view=ManageCharactersView(
                    self.guild_id,
                    interaction.user.id,
                    self.parent_message_id,
                    filter_class=self.filter_class,
                ),
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction, CHARACTER_MENU_AUTO_DELETE_SECONDS
                )
            )
            return

        # SELECT CHARACTER
        try:
            index = int(value)
        except ValueError:
            await safe_panel_edit(
                interaction,
                content=tr("⚠ Invalid selection."),
                view=CharacterView(
                    self.guild_id,
                    interaction.user.id,
                    self.parent_message_id,
                    filter_class=self.filter_class,
                ),
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction, ERROR_MESSAGE_AUTO_DELETE_SECONDS
                )
            )
            return

        if not (0 <= index < len(self.filtered_characters)):
            await safe_panel_edit(
                interaction,
                content=tr("⚠ Character not found."),
                view=CharacterView(
                    self.guild_id,
                    interaction.user.id,
                    self.parent_message_id,
                    filter_class=self.filter_class,
                ),
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction, ERROR_MESSAGE_AUTO_DELETE_SECONDS
                )
            )
            return

        char = self.filtered_characters[index]

        ok = set_user_spec(
            raid_id=self.parent_message_id,
            user_id=str(interaction.user.id),
            selected_class=char["class"],
            selected_spec=char["spec"],
            role=char["role"],
            character_name=char["name"],
            auto_sign=True,
        )

        if not ok:
            await safe_panel_edit(
                interaction,
                content=tr("⚠ Raid signup no longer exists."),
                view=None,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction, ERROR_MESSAGE_AUTO_DELETE_SECONDS
                )
            )
            return

        await refresh_and_show_signup_options_from_channel(
            interaction,
            self.parent_message_id,
            interaction.user.id,
        )


class CharacterView(LocalizedView):
    def __init__(
        self,
        guild_id: int,
        user_id: int,
        parent_message_id: int,
        filter_class: str | None = None,
    ):
        super().__init__(timeout=60)

        self.add_item(
            CharacterSelect(
                guild_id,
                user_id,
                parent_message_id,
                filter_class=filter_class,
            )
        )