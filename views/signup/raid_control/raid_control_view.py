from __future__ import annotations

import discord

from utils.localization import LocalizedView, activate_language, tr

from services.raid.raid_control_service import get_players
from utils.permissions import can_manage_raid_tools

from utils.panel_helpers import (
    send_panel_error,
    safe_panel_edit,
)

from services.signup.signup_refresh_service import (
    refresh_signup_message_by_id,
)

from views.signup.raid_control.raid_control_components import (
    CHANGE_SPEC_ACTION,
    RaidControlPlayerSelect,
    RaidControlActionSelect,
    RaidControlPlayerPageButton,
)

from views.signup.raid_control.raid_control_navigation import (
    CloseRaidControlButton,
)

from views.signup.raid_control.raid_control_actions import (
    apply_raid_control_action,
)

from views.signup.raid_control.raid_control_buttons import (
    OpenRaidSettingsButton,
    PostCompButton,
    CancelRaidButton,
)

from views.signup.raid_control.raid_control_notes import (
    OpenNotesButton,
)


class RaidControlView(LocalizedView):
    def __init__(self, raid_id: str, *, player_offset: int = 0, selected_action: str | None = None):
        super().__init__(timeout=120)

        self.raid_id = str(raid_id)

        self.selected_user_id: str | None = None
        self.selected_action = selected_action
        players = get_players(self.raid_id)
        last_page = max(0, (len(players) - 1) // 25 * 25)
        self.player_offset = min(player_offset, last_page)
        page_end = self.player_offset + 25

        self.add_item(
            RaidControlPlayerSelect(players[self.player_offset:page_end])
        )

        self.add_item(
            RaidControlActionSelect(selected_action=selected_action)
        )

        self.add_item(
            OpenRaidSettingsButton(self.raid_id)
        )

        self.add_item(
            OpenNotesButton(self.raid_id)
        )

        self.add_item(
            PostCompButton(self.raid_id)
        )

        self.add_item(
            CancelRaidButton(self.raid_id)
        )

        self.add_item(
            CloseRaidControlButton()
        )

        if last_page:
            self.add_item(RaidControlPlayerPageButton(
                label=tr("Previous Players"), offset=max(0, self.player_offset - 25), disabled=self.player_offset == 0,
            ))
            self.add_item(RaidControlPlayerPageButton(
                label=tr("Next Players"), offset=page_end, disabled=self.player_offset == last_page,
            ))

    async def show_player_page(self, interaction: discord.Interaction, offset: int):
        await safe_panel_edit(
            interaction, content=tr("Raid control panel"),
            view=RaidControlView(self.raid_id, player_offset=offset, selected_action=self.selected_action),
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        if can_manage_raid_tools(interaction):
            return True
        await send_panel_error(interaction, tr("You do not have access to raid control."))
        return False

    async def try_apply_action(
        self,
        interaction: discord.Interaction,
    ):
        if not can_manage_raid_tools(interaction):
            await send_panel_error(
                interaction,
                tr("You do not have access to raid control."),
            )
            return

        if not self.selected_user_id:
            return

        if not self.selected_action:
            return

        if self.selected_action == CHANGE_SPEC_ACTION:
            from views.signup.raid_control.raid_control_spec_view import RaidControlSpecSelectView

            await safe_panel_edit(
                interaction, content=tr("Choose a spec and role for this player for this raid."),
                view=RaidControlSpecSelectView(self.raid_id, self.selected_user_id, player_offset=self.player_offset),
            )
            return

        await interaction.response.defer()

        ok = await apply_raid_control_action(
            raid_id=self.raid_id,
            user_id=self.selected_user_id,
            action=self.selected_action,
        )

        if not ok:
            await send_panel_error(
                interaction,
                tr("Could not apply raid control action."),
            )
            return

        refreshed = await refresh_signup_message_by_id(
            interaction.channel,
            int(self.raid_id),
        )

        if not refreshed:
            await send_panel_error(
                interaction,
                tr("Raid updated, but failed to refresh signup message."),
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid control updated."),
            view=RaidControlView(self.raid_id, player_offset=self.player_offset),
        )
