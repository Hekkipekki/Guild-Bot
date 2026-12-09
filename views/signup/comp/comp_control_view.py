from __future__ import annotations

import asyncio

import discord

from utils.localization import LocalizedView, activate_language, tr
from constants.statuses import STATUS_LABELS

from services.comp.comp_control_service import (
    ACTION_LABELS,
    apply_comp_player_action,
    cancel_posted_comp,
    get_comp_control_players,
)

from utils.discord_utils import delete_interaction_after
from utils.emoji_helpers import parse_button_emoji
from utils.permissions import can_manage_raid_tools
from utils.panel_helpers import send_panel_error, safe_panel_edit
from utils.ui_timing import (
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
    RAID_CONTROL_AUTO_DELETE_SECONDS,
)


CHANGE_SPEC_ACTION = "change_spec"


async def _send_comp_control_error(
    interaction: discord.Interaction,
    message: str,
) -> None:
    await send_panel_error(
        interaction,
        message,
        delete_after=ERROR_MESSAGE_AUTO_DELETE_SECONDS,
    )


def _player_label(player: dict) -> str:
    return (
        (player.get("name") or "").strip()
        or (player.get("display_name") or "").strip()
        or str(player.get("user_id"))
    )


def _player_description(player: dict) -> str:
    wow_class = player.get("class") or tr("Unknown")
    spec = player.get("spec") or tr("Unknown")
    status = tr(STATUS_LABELS.get(player.get("status"), "Unknown"))

    return f"{wow_class} • {spec} • {status}"[:100]


def build_comp_player_options(
    players: list[dict],
    *,
    selected_user_id: str | None = None,
) -> list[discord.SelectOption]:
    options: list[discord.SelectOption] = []

    for player in players:
        user_id = str(player.get("user_id"))

        options.append(
            discord.SelectOption(
                label=_player_label(player)[:100],
                value=user_id,
                description=_player_description(player),
                default=user_id == str(selected_user_id),
            )
        )

    if not options:
        options.append(
            discord.SelectOption(
                label=tr("No players found"),
                value="__none__",
                description=tr("This comp has no players to manage."),
            )
        )

    return options


def build_comp_action_options(
    *,
    selected_action: str | None = None,
) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=tr(label),
            value=value,
            default=value == str(selected_action),
        )
        for value, label in {**ACTION_LABELS, CHANGE_SPEC_ACTION: tr("Change Spec / Role")}.items()
    ]


class CompPlayerSelect(discord.ui.Select):
    def __init__(
        self,
        players: list[dict],
        *,
        selected_user_id: str | None = None,
    ):
        super().__init__(
            placeholder=tr("Select player..."),
            min_values=1,
            max_values=1,
            options=build_comp_player_options(
                players,
                selected_user_id=selected_user_id,
            ),
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "__none__":
            await interaction.response.defer()
            return

        self.view.selected_user_id = self.values[0]

        await self.view.refresh_panel(interaction)


class CompActionSelect(discord.ui.Select):
    def __init__(self, *, selected_action: str | None = None):
        super().__init__(
            placeholder=tr("Select comp action..."),
            min_values=1,
            max_values=1,
            options=build_comp_action_options(
                selected_action=selected_action,
            ),
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.selected_action = self.values[0]

        await self.view.refresh_panel(interaction)


class ApplyCompActionButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Apply"),
            emoji=parse_button_emoji("sign"),
            style=discord.ButtonStyle.success,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await _send_comp_control_error(
                interaction,
                tr("You do not have access to comp control."),
            )
            return

        view = self.view

        if not view.selected_user_id or not view.selected_action:
            await _send_comp_control_error(
                interaction,
                tr("Select a player and action first."),
            )
            return

        if view.selected_action == CHANGE_SPEC_ACTION:
            from views.signup.comp.comp_spec_view import open_comp_spec

            await open_comp_spec(interaction, view)
            return

        ok, message = await apply_comp_player_action(
            channel=interaction.channel,
            raid_id=view.raid_id,
            user_id=view.selected_user_id,
            action=view.selected_action,
        )

        if not ok:
            await _send_comp_control_error(
                interaction,
                f"⚠ {message}",
            )
            return

        await safe_panel_edit(
            interaction,
            content=f"✅ {message}",
            view=CompControlView(view.raid_id),
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class OpenRaidSettingsButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Raid Settings"),
            emoji=parse_button_emoji("config"),
            style=discord.ButtonStyle.secondary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await _send_comp_control_error(
                interaction,
                tr("You do not have access to raid settings."),
            )
            return

        from views.signup.settings.raid_settings_view import RaidSettingsView

        await safe_panel_edit(
            interaction,
            content=tr("Raid settings"),
            view=RaidSettingsView(self.view.raid_id),
        )


class CloseCompControlButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Close"),
            emoji=parse_button_emoji("leave"),
            style=discord.ButtonStyle.secondary,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction):
        await safe_panel_edit(
            interaction,
            content=tr("Comp control closed."),
            view=None,
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class CancelCompButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Cancel Comp"),
            emoji=parse_button_emoji("cancel_raid"),
            style=discord.ButtonStyle.danger,
            row=3,
        )

    async def callback(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await _send_comp_control_error(
                interaction,
                tr("You do not have access to comp control."),
            )
            return

        view = self.view

        ok, message = await cancel_posted_comp(
            channel=interaction.channel,
            raid_id=view.raid_id,
        )

        if not ok:
            await _send_comp_control_error(
                interaction,
                f"⚠ {message}",
            )
            return

        await safe_panel_edit(
            interaction,
            content=f"✅ {message}",
            view=None,
        )

        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class CompPlayerPageButton(discord.ui.Button):
    def __init__(self, *, label: str, offset: int, disabled: bool):
        super().__init__(label=label, row=4, disabled=disabled)
        self.offset = offset

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        view.player_offset = self.offset
        view.selected_user_id = None
        await view.refresh_panel(interaction)


class OpenRaidForgeEditorButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label=tr("Edit groups in RaidForge"), style=discord.ButtonStyle.primary, row=3)

    async def callback(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await _send_comp_control_error(interaction, tr("You do not have access to comp control."))
            return

        from services.comp.raidforge_sync import get_admin_edit_link

        url = get_admin_edit_link(interaction.guild_id, self.view.raid_id)
        if not url:
            await _send_comp_control_error(interaction, tr("No RaidForge roster is available for this comp."))
            return
        await interaction.response.send_message(
            tr("[Open the private RaidForge editor]({0})", url)
            + "\n" + tr("Move the existing players, then click Sync to Discord. This private link expires after 30 minutes."),
            ephemeral=True,
            suppress_embeds=True,
        )
        asyncio.create_task(delete_interaction_after(interaction, RAID_CONTROL_AUTO_DELETE_SECONDS))


class CompControlView(LocalizedView):
    def __init__(
        self,
        raid_id: str,
        *,
        selected_user_id: str | None = None,
        selected_action: str | None = None,
        player_offset: int = 0,
    ):
        super().__init__(timeout=120)

        self.raid_id = str(raid_id)
        self.selected_user_id = selected_user_id
        self.selected_action = selected_action

        players = get_comp_control_players(self.raid_id)
        last_page_offset = max(0, (len(players) - 1) // 25 * 25)
        self.player_offset = min(player_offset, last_page_offset)
        next_page_offset = self.player_offset + 25
        self.add_item(
            CompPlayerSelect(
                players[self.player_offset:next_page_offset],
                selected_user_id=self.selected_user_id,
            )
        )

        self.add_item(
            CompActionSelect(
                selected_action=self.selected_action,
            )
        )

        self.add_item(ApplyCompActionButton())
        self.add_item(OpenRaidSettingsButton())
        self.add_item(CloseCompControlButton())
        self.add_item(CancelCompButton())
        self.add_item(OpenRaidForgeEditorButton())
        if last_page_offset:
            self.add_item(CompPlayerPageButton(
                label=tr("Previous Players"),
                offset=max(0, self.player_offset - 25),
                disabled=self.player_offset == 0,
            ))
            self.add_item(CompPlayerPageButton(
                label=tr("Next Players"),
                offset=next_page_offset,
                disabled=self.player_offset == last_page_offset,
            ))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        if can_manage_raid_tools(interaction):
            return True
        await _send_comp_control_error(interaction, tr("You do not have access to comp control."))
        return False

    async def refresh_panel(
        self,
        interaction: discord.Interaction,
        *,
        content: str = "Comp control panel",
    ):
        await safe_panel_edit(
            interaction,
            content=content,
            view=CompControlView(
                self.raid_id,
                selected_user_id=self.selected_user_id,
                selected_action=self.selected_action,
                player_offset=self.player_offset,
            ),
        )
