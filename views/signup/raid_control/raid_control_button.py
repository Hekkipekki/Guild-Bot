import asyncio
import traceback

import discord

from services.signup.signup_service import get_signup_user
from services.signup.signup_ui_service import show_signup_options_panel
from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import send_panel_error
from utils.permissions import can_manage_raid_tools
from utils.ui_timing import RAID_CONTROL_AUTO_DELETE_SECONDS
from views.signup.raid_control.raid_control_view import RaidControlView
from utils.localization import tr


class RaidControlButton(discord.ui.Button):
    def __init__(self, raid_id: str, row: int = 2):
        super().__init__(
            emoji="⚙️",
            style=discord.ButtonStyle.secondary,
            row=row,
            custom_id=f"raid_control:{raid_id}",
        )
        self.raid_id = str(raid_id)

    async def callback(self, interaction: discord.Interaction):
        try:
            if can_manage_raid_tools(interaction):
                await interaction.response.send_message(
                    tr("Raid control panel"), view=RaidControlView(self.raid_id), ephemeral=True,
                )
                asyncio.create_task(delete_interaction_after(interaction, RAID_CONTROL_AUTO_DELETE_SECONDS))
                return

            raid_id = int(self.raid_id)
            user_id = interaction.user.id
            if not get_signup_user(raid_id, str(user_id)):
                await send_panel_error(interaction, tr("Select your class to sign up before editing your note or spec."))
                return
            await show_signup_options_panel(interaction, raid_id, user_id, delete_after=RAID_CONTROL_AUTO_DELETE_SECONDS)
        except Exception:
            traceback.print_exc()
            await send_panel_error(interaction, tr("Could not open your raid controls."))
