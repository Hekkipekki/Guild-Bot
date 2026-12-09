from __future__ import annotations

import asyncio

import discord

from utils.localization import LocalizedModal, LocalizedView, tr

from constants.raid_types import RAID_TYPES
from data.scheduling_store import get_panel, get_panel_absences, load_scheduling, scheduling_panel_id
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID
from services.scheduling.scheduling_absence_service import remove_user_absences
from services.scheduling.scheduling_service import (
    add_absence,
    build_absence_options,
    can_report_for_team,
    get_raid_dates_ahead,
    refresh_scheduling_message,
    scheduling_teams_for_channel,
    scheduling_today,
)
from services.scheduling.scheduling_signup_sync_service import sync_member_scheduling
from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import send_panel_error
from utils.permissions import can_manage_raid_tools


LEGACY_CHOICE = "legacy"
SCHEDULING_IDLE_SECONDS = 120


def _schedule_close(interaction, delay=SCHEDULING_IDLE_SECONDS):
    asyncio.create_task(delete_interaction_after(interaction, delay))


def _raid_name(raid_type: str | None) -> str:
    return RAID_TYPES[raid_type][0] if raid_type is not None else tr("Existing absences for all raids")


def _is_current_panel(interaction: discord.Interaction, panel_id: str) -> bool:
    if interaction.guild_id is None or interaction.message is None:
        return False
    panel = get_panel(load_scheduling(interaction.guild_id), panel_id) or {}
    return str(panel.get("message_id")) == str(interaction.message.id)


class SchedulingReasonModal(LocalizedModal, title="Absence reason"):
    reason = discord.ui.TextInput(
        label="Reason",
        placeholder="Vacation / Work / Family / Other",
        required=True,
        max_length=50,
    )

    def __init__(self, panel_id: str, raid_type: str, dates: list[str]):
        super().__init__()
        self.panel_id = panel_id
        self.raid_type = raid_type
        self.dates = dates

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await send_panel_error(interaction, tr("Guild not found."))
            return
        panel = get_panel(load_scheduling(interaction.guild_id), self.panel_id) or {}
        team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
        if not can_report_for_team(interaction.guild_id, team_id, interaction.user.id):
            await send_panel_error(interaction, tr("You can report absences for your own raid teams."))
            return

        await interaction.response.defer()
        ok = add_absence(
            interaction.guild_id,
            self.panel_id,
            raid_type=self.raid_type,
            user_id=interaction.user.id,
            display_name=interaction.user.display_name,
            dates=self.dates,
            reason=self.reason.value,
        )
        if not ok:
            await send_panel_error(interaction, tr("Could not save absence. Reopen the raid's dates and try again."))
            return

        updated = await sync_member_scheduling(interaction.client, interaction.guild_id, team_id, interaction.user.id)
        refreshed, message = await refresh_scheduling_message(
            interaction.client, interaction.guild_id, self.panel_id,
        )
        content = tr("Absence saved for **{0}**.", _raid_name(self.raid_type))
        if updated:
            content += tr(" Updated {0} posted signup(s).", updated)
        if not refreshed:
            content = f"{content}\n{message}"
        await interaction.edit_original_response(content=content, view=None)
        _schedule_close(interaction, 10)


class AbsenceDateSelect(discord.ui.Select):
    def __init__(self, options: list[discord.SelectOption]):
        super().__init__(
            placeholder=tr("Select the dates you will miss"),
            min_values=0,
            max_values=len(options),
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        view.selected_dates = list(self.values)
        for option in self.options:
            option.default = option.value in view.selected_dates
        view.confirm_dates.disabled = not view.selected_dates
        selected = ", ".join(option.label for option in self.options if option.default)
        view.prompt = (
            tr("**{0}**\nSelected dates: {1}\nClick **Confirm Dates** to enter a reason, then submit the form.", _raid_name(view.raid_type), selected or tr('None'))
        )
        await interaction.response.edit_message(content=view.prompt, view=view)


class ConfirmAbsenceDatesButton(discord.ui.Button):
    def __init__(self, *, disabled: bool):
        super().__init__(label=tr("Confirm Dates"), style=discord.ButtonStyle.success, row=1, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        if view.raid_type is None or not view.selected_dates:
            await send_panel_error(interaction, tr("Select at least one date first."))
            return

        await interaction.response.send_modal(
            SchedulingReasonModal(view.panel_id, view.raid_type, list(view.selected_dates)),
        )


class AbsenceRaidView(LocalizedView):
    def __init__(self, panel_id: str, guild_id: int, user_id: int, *, teams: dict | None = None):
        super().__init__(timeout=120)
        self.panel_id = panel_id
        self.guild_id = guild_id
        self.user_id = user_id
        self.teams = teams
        if not teams:
            self.remove_item(self.back_to_teams)

        panel = get_panel(load_scheduling(guild_id), panel_id) or {}
        old_absences = get_panel_absences(panel, None)
        options = [
            discord.SelectOption(label=name, value=raid_type)
            for raid_type, (name, _) in RAID_TYPES.items()
        ]
        team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
        for option in options:
            if not get_raid_dates_ahead(guild_id, option.value, team_id=team_id):
                option.description = tr("No upcoming dates")
        today_iso = scheduling_today().isoformat()
        if any(
            isinstance(players, dict) and str(user_id) in players
            for day, players in old_absences.items()
            if day >= today_iso
        ):
            options.append(discord.SelectOption(label=_raid_name(None), value=LEGACY_CHOICE))

        self.raid_picker = discord.ui.Select(placeholder=tr("Choose a raid"), options=options)
        self.raid_picker.callback = self.choose_raid
        self.add_item(self.raid_picker)

    async def choose_raid(self, interaction: discord.Interaction):
        selected = self.raid_picker.values[0]
        raid_type = None if selected == LEGACY_CHOICE else selected
        view = AbsenceView(self.panel_id, self.guild_id, self.user_id, raid_type, teams=self.teams)
        await interaction.response.edit_message(content=view.prompt, view=view)

    @discord.ui.button(label="Back to Teams", row=1)
    async def back_to_teams(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.edit_message(content=tr("Choose the raid team you will miss."),
                                                view=AbsenceTeamView(self.guild_id, self.teams))


class AbsenceView(LocalizedView):
    def __init__(self, panel_id: str, guild_id: int, user_id: int, raid_type: str | None, *, teams: dict | None = None):
        super().__init__(timeout=120)
        self.panel_id = panel_id
        self.guild_id = guild_id
        self.user_id = user_id
        self.raid_type = raid_type
        self.teams = teams
        self.selected_dates: list[str] = []
        self.prompt = f"**{_raid_name(raid_type)}**"

        if raid_type is not None:
            options = build_absence_options(guild_id, panel_id, user_id, raid_type)
            if options:
                self.selected_dates = [option.value for option in options if option.default]
                self.confirm_dates = ConfirmAbsenceDatesButton(disabled=not self.selected_dates)
                self.prompt += tr("\nSelect the dates you'll miss, then click **Confirm Dates**.")
                self.add_item(AbsenceDateSelect(options))
                self.add_item(self.confirm_dates)
            else:
                self.prompt += tr("\nNo dates are available for this raid.")

    @discord.ui.button(label="Remove future absences", style=discord.ButtonStyle.danger, row=1)
    async def remove(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.edit_message(
            content=tr("Remove your future absences for **{0}**?", _raid_name(self.raid_type)),
            view=ConfirmRemoveAbsencesView(self),
        )

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.edit_message(
            content=tr("Choose the raid you will miss."),
            view=AbsenceRaidView(self.panel_id, self.guild_id, self.user_id, teams=self.teams),
        )


class ConfirmRemoveAbsencesView(LocalizedView):
    def __init__(self, previous: AbsenceView):
        super().__init__(timeout=120)
        self.previous = previous

    @discord.ui.button(label="Confirm removal", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button):
        previous = self.previous
        if interaction.user.id != previous.user_id:
            await send_panel_error(interaction, tr("Only the person who opened this panel can remove absences."))
            return
        panel = get_panel(load_scheduling(previous.guild_id), previous.panel_id) or {}
        team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
        if not can_report_for_team(previous.guild_id, team_id, interaction.user.id):
            await send_panel_error(interaction, tr("You can report absences for your own raid teams."))
            return

        removed = remove_user_absences(
            previous.guild_id,
            previous.panel_id,
            user_id=interaction.user.id,
            raid_type=previous.raid_type,
        )

        await interaction.response.defer()
        await sync_member_scheduling(interaction.client, previous.guild_id, team_id, interaction.user.id)
        refreshed, message = await refresh_scheduling_message(
            interaction.client, previous.guild_id, previous.panel_id,
        )
        content = tr("Removed {0} future absence(s) for **{1}**.", removed, _raid_name(previous.raid_type))
        if not refreshed:
            content = f"{content}\n{message}"
        await interaction.edit_original_response(content=content, view=None)
        _schedule_close(interaction, 10)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.edit_message(content=self.previous.prompt, view=self.previous)


class AbsenceTeamView(LocalizedView):
    def __init__(self, guild_id: int, teams: dict):
        super().__init__(timeout=SCHEDULING_IDLE_SECONDS)
        self.guild_id = guild_id
        self.teams = teams
        for index in range(0, len(teams), 25):
            options = [discord.SelectOption(label=team["name"], value=team_id)
                       for team_id, team in list(teams.items())[index:index + 25]]
            picker = discord.ui.Select(placeholder=tr("Choose your raid team"), options=options)
            picker.callback = self._callback_for(picker)
            self.add_item(picker)
            if len(self.children) == 5:
                break

    def _callback_for(self, picker):
        async def choose_team(interaction):
            team_id = picker.values[0]
            if team_id not in self.teams or not can_report_for_team(self.guild_id, team_id, interaction.user.id):
                await send_panel_error(interaction, tr("You can report absences for your own raid teams."))
                return
            panel_id = scheduling_panel_id(self.guild_id, team_id)
            view = AbsenceRaidView(panel_id, self.guild_id, interaction.user.id, teams=self.teams)
            await interaction.response.edit_message(
                content=tr("**{0}**\nChoose the raid you will miss.", self.teams[team_id]['name']), view=view,
            )
        return choose_team


class AbsentButton(discord.ui.Button):
    def __init__(self, panel_id: str):
        super().__init__(
            label=tr("Absent"),
            style=discord.ButtonStyle.secondary,
            custom_id=f"scheduling_absent:{panel_id}",
        )
        self.panel_id = panel_id

    async def callback(self, interaction: discord.Interaction):
        if not _is_current_panel(interaction, self.panel_id):
            await send_panel_error(interaction, tr("Use your team's current Scheduling panel."))
            return

        guild_id, user_id = interaction.guild_id, interaction.user.id
        data = load_scheduling(guild_id)
        panel = get_panel(data, self.panel_id) or {}
        team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
        teams = scheduling_teams_for_channel(guild_id, int(panel["channel_id"]))
        if team_id != DEFAULT_RAID_TEAM_ID:
            teams = {key: team for key, team in teams.items() if key == team_id}
        teams = {key: team for key, team in teams.items() if can_report_for_team(guild_id, key, user_id)}
        if not teams:
            await send_panel_error(interaction, tr("You are not on a raid team that uses this Scheduling panel."))
            return
        if len(teams) == 1:
            team_id, team = next(iter(teams.items()))
            content = tr("**{0}**\nChoose the raid you will miss.", team['name'])
            view = AbsenceRaidView(scheduling_panel_id(guild_id, team_id), guild_id, user_id)
        else:
            content = tr("Choose the raid team you will miss.")
            view = AbsenceTeamView(guild_id, teams)
        await interaction.response.send_message(content, view=view, ephemeral=True)
        _schedule_close(interaction)


class SchedulingControlButton(discord.ui.Button):
    def __init__(self, panel_id: str):
        super().__init__(
            label=tr("Control"),
            style=discord.ButtonStyle.secondary,
            custom_id=f"scheduling_control:{panel_id}",
        )
        self.panel_id = str(panel_id)

    async def callback(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await send_panel_error(
                interaction,
                tr("You do not have access to scheduling control."),
            )
            return

        if not _is_current_panel(interaction, self.panel_id):
            await send_panel_error(interaction, tr("Use your team's current Scheduling panel."))
            return

        await interaction.response.send_message(
            tr("Scheduling control panel."),
            view=SchedulingControlView(self.panel_id),
            ephemeral=True,
        )
        _schedule_close(interaction)


class SchedulingRefreshButton(discord.ui.Button):
    def __init__(self, panel_id: str):
        super().__init__(
            label=tr("Refresh"),
            style=discord.ButtonStyle.secondary,
            row=0,
        )
        self.panel_id = str(panel_id)

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await send_panel_error(interaction, tr("Guild not found."))
            return

        await interaction.response.defer()
        ok, message = await refresh_scheduling_message(
            interaction.client,
            interaction.guild.id,
            self.panel_id,
        )

        await interaction.edit_original_response(
            content=f"{message}" if ok else tr("Warning: {0}", message),
            view=None,
        )
        _schedule_close(interaction, 10)


class SchedulingControlView(LocalizedView):
    def __init__(self, panel_id: str):
        super().__init__(timeout=120)

        self.add_item(SchedulingRefreshButton(panel_id))


class SchedulingMessageView(LocalizedView):
    def __init__(self, panel_id: str):
        super().__init__(timeout=None)
        self.panel_id = str(panel_id)

        self.add_item(AbsentButton(self.panel_id))
        self.add_item(SchedulingControlButton(self.panel_id))
