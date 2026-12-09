import asyncio
import discord

from utils.localization import LocalizedModal, tr

from services.guild.guild_settings_service import set_default_description
from utils.discord_utils import delete_interaction_after
from utils.ui_timing import (
    RAID_CONTROL_AUTO_DELETE_SECONDS,
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
)
from views.guild_admin.guild_admin_helpers import build_guild_config_embed
from utils.panel_helpers import safe_panel_edit


class EditDefaultDescriptionModal(LocalizedModal, title="Edit Raid Description Template"):
    new_description = discord.ui.TextInput(
        label="Raid Description Template",
        placeholder="Example: Be online 10 minutes early, flasks and food required.",
        style=discord.TextStyle.paragraph,
        max_length=300,
        required=False,
    )

    def __init__(self, guild_id: int):
        super().__init__()
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction):
        set_default_description(self.guild_id, str(self.new_description).strip())

        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                tr("⚠ This command can only be used in a server."),
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(interaction, ERROR_MESSAGE_AUTO_DELETE_SECONDS)
            )
            return

        from views.guild_admin.guild_admin_view import GuildSetupView

        await safe_panel_edit(
            content=None,
            embed=build_guild_config_embed(guild),
            view=GuildSetupView(),
        )
        asyncio.create_task(
            delete_interaction_after(interaction, RAID_CONTROL_AUTO_DELETE_SECONDS)
        )