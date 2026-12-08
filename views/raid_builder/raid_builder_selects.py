import asyncio
import discord

from constants.raid_types import RAID_TYPES, raid_type_label
from services.raid.raid_template_service import (
    list_templates,
    delete_template,
    build_raid_data_from_template,
)

from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import safe_panel_edit

from utils.ui_timing import (
    RAID_CONTROL_AUTO_DELETE_SECONDS,
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
)

from views.raid_builder.raid_builder_helpers import (
    build_preview_embed,
)


class RaidTypeSelect(discord.ui.Select):
    def __init__(self, raid_data: dict, existing_template_name: str | None):
        self.raid_data = dict(raid_data)
        self.existing_template_name = existing_template_name
        super().__init__(
            placeholder="Select a WoW Forever raid...",
            options=[
                discord.SelectOption(
                    label=raid_type_label(raid_type),
                    value=raid_type,
                    default=raid_type == raid_data.get("raid_type"),
                )
                for raid_type in RAID_TYPES
            ],
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_view import RaidBuilderView

        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This command can only be used in a server.",
                ephemeral=True,
            )
            return

        raid_type = self.values[0]
        previous_raid = RAID_TYPES.get(self.raid_data.get("raid_type"))
        default_titles = {"New Raid Signup"}
        if previous_raid is not None:
            default_titles.add(previous_raid[0])

        if self.raid_data.get("title") in default_titles:
            self.raid_data["title"] = RAID_TYPES[raid_type][0]
        self.raid_data["raid_type"] = raid_type

        await safe_panel_edit(
            interaction,
            embed=build_preview_embed(guild, self.raid_data),
            view=RaidBuilderView(self.raid_data, self.existing_template_name),
        )
        asyncio.create_task(
            delete_interaction_after(interaction, RAID_CONTROL_AUTO_DELETE_SECONDS)
        )


class RaidChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, raid_data: dict):
        self.raid_data = dict(raid_data)

        super().__init__(
            placeholder="Select channel to post the raid in...",
            min_values=1,
            max_values=1,
            channel_types=[discord.ChannelType.text],
            row=3,
        )

    async def callback(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_view import RaidBuilderView

        guild = interaction.guild

        if guild is None:
            await interaction.response.send_message(
                "⚠ This command can only be used in a server.",
                ephemeral=True,
            )
            return

        channel = self.values[0]

        self.raid_data["channel_id"] = channel.id

        await safe_panel_edit(
            interaction,
            embed=build_preview_embed(guild, self.raid_data),
            view=RaidBuilderView(self.raid_data),
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class RaidTemplateSelect(discord.ui.Select):
    def __init__(self, guild_id: int, channel_id: int):
        self.guild_id = guild_id
        self.channel_id = channel_id

        self.templates = list_templates(guild_id)

        options = []

        for template in self.templates[:25]:
            options.append(
                discord.SelectOption(
                    label=template.get("name", "Unnamed Template")[:100],
                    description=template.get("title", "Raid Template")[:100],
                    value=template.get("name", ""),
                )
            )

        if not options:
            options.append(
                discord.SelectOption(
                    label="No saved templates",
                    description="Save a template first in the raid builder.",
                    value="__none__",
                )
            )

        super().__init__(
            placeholder="Select a saved template...",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        from views.raid_builder.raid_date_picker import (
            RaidDatePickerView,
            build_raid_date_picker_content,
        )

        selected_name = self.values[0]

        if selected_name == "__none__":
            await interaction.response.send_message(
                "⚠ No templates are saved for this server yet.",
                ephemeral=True,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )

            return

        raid_data = build_raid_data_from_template(
            self.guild_id,
            self.channel_id,
            selected_name,
            "",
        )

        if not raid_data:
            await interaction.response.send_message(
                "⚠ Could not load that template.",
                ephemeral=True,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )

            return

        await safe_panel_edit(
            interaction,
            content=build_raid_date_picker_content(),
            embed=None,
            view=RaidDatePickerView(raid_data),
        )


class DeleteTemplateSelect(discord.ui.Select):
    def __init__(self, guild_id: int, channel_id: int):
        self.guild_id = guild_id
        self.channel_id = channel_id

        self.templates = list_templates(guild_id)

        options = []

        for template in self.templates[:25]:
            options.append(
                discord.SelectOption(
                    label=template.get("name", "Unnamed Template")[:100],
                    description=template.get("title", "Raid Template")[:100],
                    value=template.get("name", ""),
                )
            )

        if not options:
            options.append(
                discord.SelectOption(
                    label="No saved templates",
                    description="Nothing to delete.",
                    value="__none__",
                )
            )

        super().__init__(
            placeholder="Select a template to delete...",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_view import (
            RaidTemplateView,
        )

        selected_name = self.values[0]

        if selected_name == "__none__":
            await interaction.response.send_message(
                "⚠ No templates are saved for this server yet.",
                ephemeral=True,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )

            return

        ok = delete_template(
            self.guild_id,
            selected_name,
        )

        if not ok:
            await interaction.response.send_message(
                "⚠ Could not delete that template.",
                ephemeral=True,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )

            return

        await safe_panel_edit(
            interaction,
            content=f"✅ Deleted template **{selected_name}**.",
            embed=None,
            view=RaidTemplateView(
                self.guild_id,
                self.channel_id,
            ),
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )
