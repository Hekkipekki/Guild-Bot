from datetime import date, datetime, time
from enum import IntEnum

import discord

from utils.localization import LocalizedView, local_date, tr

from constants.raid_types import RAID_TYPES, display_raid_title, raid_type_label
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import RaidDraft, SWEDEN_TZ, recurring_text


class RaidStep(IntEnum):
    RAID = 1
    TEAM = 2
    CHANNEL = 3
    DATE = 4
    TIME = 5
    RECURRING = 6


STEP_LABELS = {
    RaidStep.RAID: "Select a raid",
    RaidStep.TEAM: "Select a raid team",
    RaidStep.CHANNEL: "Select the channel to post in",
    RaidStep.DATE: "Pick a raid date",
    RaidStep.TIME: "Select a start time",
    RaidStep.RECURRING: "Choose whether the raid repeats",
}
TIME_OPTIONS = ("18:00", "18:30", "19:00", "19:30", "20:00", "20:30", "21:00")


def build_raid_step(draft: RaidDraft, step: RaidStep, *, editing: bool = False):
    label = tr(STEP_LABELS[step])
    heading = label if editing else tr("Step {0} of {1} · {2}", step.value, len(RaidStep), label)
    content = f"### {heading}"
    if step == RaidStep.TEAM:
        from views.raid_builder.raid_team_select_view import SignupRaidTeamView

        view = SignupRaidTeamView(draft, editing=editing)
    elif step == RaidStep.DATE:
        from views.raid_builder.raid_date_picker import RaidDatePickerView

        view = RaidDatePickerView(draft, editing=editing)
        content += tr("\n{0} · Stockholm time", view.date_range)
    else:
        view = RaidStepView(draft, step, editing=editing)
        if step == RaidStep.TIME:
            content += tr("\n{0} · Stockholm time", local_date(date.fromisoformat(draft.data["date"]), "%A, %d %B %Y"))
        elif step == RaidStep.RECURRING:
            content += tr("\nCurrent setting: **{0}**", recurring_text(draft.data))
    return content, view


async def show_raid_step(
    interaction: discord.Interaction, draft: RaidDraft, step: RaidStep, *, editing: bool = False,
):
    content, view = build_raid_step(draft, step, editing=editing)
    await safe_panel_edit(interaction, content=content, embed=None, view=view)


async def finish_raid_step(
    interaction: discord.Interaction, draft: RaidDraft, step: RaidStep, *, editing: bool,
):
    if editing or step == RaidStep.RECURRING:
        from views.raid_builder.raid_builder_view import show_raid_overview

        await show_raid_overview(interaction, draft)
    else:
        await show_raid_step(interaction, draft, RaidStep(step + 1))


def add_step_navigation(
    view: discord.ui.View, draft: RaidDraft, step: RaidStep, *, editing: bool, row: int,
):
    async def back(interaction: discord.Interaction):
        if editing:
            from views.raid_builder.raid_builder_view import show_raid_overview

            await show_raid_overview(interaction, draft)
        else:
            await show_raid_step(interaction, draft, RaidStep(step - 1))

    if step != RaidStep.RAID or editing:
        button = discord.ui.Button(label=tr("Back"), row=row)
        button.callback = back
        view.add_item(button)

    if not editing:
        from views.raid_builder.raid_builder_buttons import cancel_raid_builder

        button = discord.ui.Button(label=tr("Cancel"), row=row)
        button.callback = cancel_raid_builder
        view.add_item(button)


def raid_channel_can_post(channel: discord.abc.GuildChannel | None, bot: discord.Member | None) -> bool:
    if not isinstance(channel, discord.TextChannel) or bot is None:
        return False
    permissions = channel.permissions_for(bot)
    return permissions.view_channel and permissions.send_messages and permissions.embed_links


class RaidChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, draft: RaidDraft, *, editing: bool):
        self.draft = draft
        self.editing = editing
        channel_id = draft.data.get("channel_id")
        super().__init__(
            placeholder=tr("Select a text channel…"),
            channel_types=[discord.ChannelType.text],
            default_values=[discord.SelectDefaultValue(
                id=int(channel_id), type=discord.SelectDefaultValueType.channel,
            )] if channel_id else [],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        channel_id = self.values[0].id
        guild = interaction.guild
        channel = guild.get_channel(channel_id)
        if channel is None:
            await interaction.response.defer()
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.HTTPException:
                await send_panel_error(interaction, tr("This channel could not be found."))
                return
        if not raid_channel_can_post(channel, guild.me):
            await send_panel_error(interaction, tr("I need permission to view this channel, send messages, and embed links."))
            return
        self.draft.data["channel_id"] = channel_id
        await finish_raid_step(interaction, self.draft, RaidStep.CHANNEL, editing=self.editing)


class RaidStepView(LocalizedView):
    def __init__(self, draft: RaidDraft, step: RaidStep, *, editing: bool):
        super().__init__(timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.draft = draft
        self.step = step
        self.editing = editing
        if step == RaidStep.CHANNEL:
            self.add_item(RaidChannelSelect(draft, editing=editing))
        elif step == RaidStep.RECURRING:
            for label, value in (
                (tr("One-time Raid"), "once"),
                ("Weekly", "7"),
                (tr("Every Two Weeks"), "14"),
                (tr("Custom Interval"), "manual"),
            ):
                button = discord.ui.Button(
                    label=label, row=0,
                    style=discord.ButtonStyle.primary if value == "once" else discord.ButtonStyle.secondary,
                )
                button.callback = self.recurring_callback(value)
                self.add_item(button)
        else:
            select = discord.ui.Select(placeholder=STEP_LABELS[step], options=self.build_options(), row=0)
            select.callback = self.select_option
            self.select = select
            self.add_item(select)

        if step == RaidStep.RAID and not editing:
            template = discord.ui.Button(label=tr("Use Template"), row=1)
            template.callback = self.open_templates
            self.add_item(template)
        elif step == RaidStep.TIME:
            manual = discord.ui.Button(label=tr("Enter Time Manually"), row=1)
            manual.callback = self.enter_time
            self.add_item(manual)
        add_step_navigation(self, draft, step, editing=editing, row=1)

    def build_options(self) -> list[discord.SelectOption]:
        if self.step == RaidStep.RAID:
            return [
                discord.SelectOption(
                    label=display_raid_title(raid_type_label(raid_type), raid_type), value=raid_type,
                    default=self.draft.data.get("raid_type") == raid_type,
                )
                for raid_type in RAID_TYPES
            ]
        current = self.draft.data.get("time")
        times = sorted({*TIME_OPTIONS, current} if current else TIME_OPTIONS)
        return [discord.SelectOption(label=value, value=value, default=value == current) for value in times]

    async def select_option(self, interaction: discord.Interaction):
        await save_step_value(interaction, self.draft, self.step, self.select.values[0], editing=self.editing)

    def recurring_callback(self, value: str):
        async def choose(interaction: discord.Interaction):
            if value == "manual":
                from views.raid_builder.raid_builder_modals import show_manual_step

                await show_manual_step(interaction, self.draft, self.step, editing=self.editing)
            else:
                await save_step_value(interaction, self.draft, self.step, value, editing=self.editing)

        return choose

    async def open_templates(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_view import RaidTemplateView

        await safe_panel_edit(
            interaction, content=tr("Select a saved raid template."), view=RaidTemplateView(self.draft),
        )

    async def enter_time(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_modals import show_manual_step

        await show_manual_step(interaction, self.draft, RaidStep.TIME, editing=self.editing)


async def save_step_value(
    interaction: discord.Interaction, draft: RaidDraft, step: RaidStep, value: str, *, editing: bool,
):
    try:
        apply_step_value(draft, step, value)
    except ValueError as error:
        await send_panel_error(interaction, str(error))
        return
    await finish_raid_step(interaction, draft, step, editing=editing)


def apply_step_value(draft: RaidDraft, step: RaidStep, value: str) -> None:
    if step == RaidStep.RAID:
        draft.select_raid(value)
    elif step == RaidStep.DATE:
        try:
            raid_date = date.fromisoformat(value)
        except ValueError:
            raise ValueError(tr("Enter a date in YYYY-MM-DD format.")) from None
        if value != raid_date.isoformat() or raid_date < datetime.now(SWEDEN_TZ).date():
            raise ValueError(tr("Choose today or a future date in YYYY-MM-DD format."))
        draft.data["date"] = value
    elif step == RaidStep.TIME:
        message = tr("Enter a time in HH:MM format, for example 19:30.")
        try:
            raid_time = time.fromisoformat(value)
        except ValueError:
            raise ValueError(message) from None
        if value != raid_time.strftime("%H:%M"):
            raise ValueError(message)
        raid_date = date.fromisoformat(draft.data["date"])
        if datetime.combine(raid_date, raid_time, SWEDEN_TZ) <= datetime.now(SWEDEN_TZ):
            raise ValueError(tr("Choose a start time in the future."))
        draft.data["time"] = value
    elif step == RaidStep.RECURRING:
        if value == "once":
            draft.data.update(is_recurring=False, recurring_interval_days=None)
        elif value.isascii() and value.isdecimal() and 1 <= int(value) <= 999:
            draft.data.update(is_recurring=True, recurring_interval_days=int(value))
        else:
            raise ValueError(tr("Enter a repeat interval from 1 to 999 days."))
