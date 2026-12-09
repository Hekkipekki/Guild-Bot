from __future__ import annotations

import asyncio
import traceback

import discord

from utils.localization import LocalizedView, tr

from utils.discord_utils import delete_interaction_after
from utils.permissions import can_manage_raid_tools
from utils.ui_timing import (
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
    RAID_CONTROL_AUTO_DELETE_SECONDS,
)

from utils.panel_helpers import send_panel_error


class CompControlButton(discord.ui.Button):
    def __init__(self, raid_id: str):
        super().__init__(
            emoji="⚙️",
            style=discord.ButtonStyle.secondary,
            custom_id=f"comp_control:{raid_id}",
            row=0,
        )

        self.raid_id = str(raid_id)

    async def callback(self, interaction: discord.Interaction):
        try:
            if not can_manage_raid_tools(interaction):
                await send_panel_error(
                    interaction,
                    tr("⛔ You do not have access to comp control."),
                    delete_after=ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
                return

            from views.signup.comp.comp_control_view import CompControlView

            await interaction.response.send_message(
                tr("Comp control panel"),
                view=CompControlView(self.raid_id),
                ephemeral=True,
            )

            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    RAID_CONTROL_AUTO_DELETE_SECONDS,
                )
            )

        except Exception as e:
            print("\n[CompControlButton] Failed to open comp control")
            print(f"Raid ID: {self.raid_id}")
            print(f"Exception: {type(e).__name__}: {e}")
            traceback.print_exc()

            await send_panel_error(
                interaction,
                tr("⚠ Comp Control failed: `{0}: {1}`", type(e).__name__, e),
                delete_after=ERROR_MESSAGE_AUTO_DELETE_SECONDS,
            )


class CompMessageView(LocalizedView):
    def __init__(self, raid_id: str, *, link: str | None = None):
        super().__init__(timeout=None)

        self.raid_id = str(raid_id)

        if link:
            self.add_item(discord.ui.Button(label="Comp", url=link, row=0))
        self.add_item(
            CompControlButton(self.raid_id)
        )
