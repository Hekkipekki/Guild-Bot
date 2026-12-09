import discord

from utils.localization import tr

from constants.raid_types import RAID_TYPES

from services.guild.guild_settings_service import (
    add_raid_control_user,
    remove_raid_control_user,
    get_raid_weekdays_by_type,
    get_scheduling_channel_id,
    get_team_scheduling_channel_id,
    get_team_scheduling_channel_override,
    set_raid_weekdays,
    set_scheduling_channel_id,
    set_team_scheduling_channel_id,
)
from services.guild.raid_team_service import get_raid_teams

from utils.emoji_helpers import parse_button_emoji
from utils.panel_helpers import send_panel_error
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.setup_panel import SetupAdminView, SetupRaidTeamPicker, edit_setup_panel, extend_setup_timer
from views.guild_admin.guild_admin_helpers import build_guild_config_embed
from views.raid_team_picker import raid_team_options


async def _return_to_setup_overview(
    interaction: discord.Interaction,
    *,
    content: str | None = None,
) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            tr("⚠ This command can only be used in a server."),
            ephemeral=True,
        )
        return

    from views.guild_admin.guild_admin_view import GuildSetupView

    await edit_setup_panel(
        interaction,
        content=content,
        embed=build_guild_config_embed(guild),
        view=GuildSetupView(),
    )


class BackToSetupButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(
            label=tr("Back"),
            emoji=parse_button_emoji("leave"),
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await _return_to_setup_overview(interaction)


class PendingUserSelect(discord.ui.UserSelect):
    def __init__(self, *, mode: str):
        self.mode = mode
        placeholder = tr("Select users to add as admins") if mode == "add" else tr("Select admins to remove")
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=25,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        if not isinstance(view, ConfirmUserSelectionView):
            return

        view.selected_user_ids = [member.id for member in self.values]
        mentions = ", ".join(member.mention for member in self.values)
        await edit_setup_panel(
            interaction,
            content=(
                tr("Selected: {0}\n\nClick **Confirm** to save these changes, or **Back** to cancel.", mentions)
            ),
            view=view,
        )


class ConfirmUserSelectionButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label=tr("Confirm"),
            style=discord.ButtonStyle.success,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        view = self.view
        if guild is None or not isinstance(view, ConfirmUserSelectionView):
            await interaction.response.send_message(
                tr("⚠ This command can only be used in a server."), ephemeral=True
            )
            return

        if not view.selected_user_ids:
            await interaction.response.send_message(
                tr("Select at least one user before confirming."), ephemeral=True
            )
            return

        changed = 0
        for user_id in view.selected_user_ids:
            changed += int(
                add_raid_control_user(guild.id, user_id)
                if view.mode == "add"
                else remove_raid_control_user(guild.id, user_id)
            )

        await _return_to_setup_overview(
            interaction,
            content=tr("✅ Updated admins. Changed {0} user(s).", changed),
        )


class ConfirmUserSelectionView(SetupAdminView):
    def __init__(self, *, mode: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.mode = mode
        self.selected_user_ids: list[int] = []
        self.add_item(PendingUserSelect(mode=mode))
        self.add_item(ConfirmUserSelectionButton())
        self.add_item(BackToSetupButton(row=1))


class RaidAdminManageChoiceView(SetupAdminView):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)

    @discord.ui.button(label="Add Admin", style=discord.ButtonStyle.secondary, row=0)
    async def add_admin(self, interaction: discord.Interaction, button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content=tr("Select users, then click Confirm."),
            embed=None,
            view=ConfirmUserSelectionView(mode=tr("add")),
        )

    @discord.ui.button(label="Remove Admin", style=discord.ButtonStyle.secondary, row=0)
    async def remove_admin(self, interaction: discord.Interaction, button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content=tr("Select users, then click Confirm."),
            embed=None,
            view=ConfirmUserSelectionView(mode=tr("remove")),
        )

    @discord.ui.button(
        label="Back",
        emoji=parse_button_emoji("leave"),
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _return_to_setup_overview(interaction)


WEEKDAY_OPTIONS = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
]


class SchedulingChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, team_id: str | None, *, row: int = 0, from_team_roster: bool = False):
        super().__init__(
            placeholder=tr("Select a team Scheduling channel") if team_id else tr("Select the shared Scheduling channel"),
            channel_types=[discord.ChannelType.text],
            row=row,
        )
        self.team_id = team_id
        self.from_team_roster = from_team_roster

    async def callback(self, interaction: discord.Interaction):
        await update_schedule_channel(
            interaction, self.team_id, self.values[0].id, from_team_roster=self.from_team_roster,
        )


class SchedulingTeamPicker(SetupRaidTeamPicker):
    def __init__(self, guild_id: int, selected_id: str | None):
        super().__init__(
            raid_team_options(get_raid_teams(guild_id), selected_id),
            show_scheduling_settings,
            selected_id=selected_id,
            timeout=SETUP_PANEL_IDLE_SECONDS,
        )
        self.add_item(SchedulingChannelSelect(None, row=2))
        self.add_item(BackToSetupButton(row=3))

    async def edit_page(self, interaction: discord.Interaction):
        await edit_setup_panel(interaction, content=discord.utils.MISSING, view=self)


async def open_scheduling_setup(
    interaction: discord.Interaction, *, message: str = "", selected_id: str | None = None,
):
    guild_id = interaction.guild_id
    channel_id = get_scheduling_channel_id(guild_id)
    channel = f"<#{channel_id}>" if channel_id else tr("No channel configured")
    content = tr("Select a raid team to configure its schedule.\nShared Scheduling channel: {0}", channel)
    if message:
        content = f"{content}\n\n{message}"
    await edit_setup_panel(
        interaction, content=content, view=SchedulingTeamPicker(guild_id, selected_id),
    )


class RaidWeekdaysTypeSelect(discord.ui.Select):
    def __init__(self, team_id: str, team_name: str, *, from_team_roster: bool):
        super().__init__(
            placeholder=tr("Choose a raid to set its weekdays"),
            options=[
                discord.SelectOption(label=name, value=raid_type)
                for raid_type, (name, _) in RAID_TYPES.items()
            ],
            row=1,
        )
        self.team_id = team_id
        self.team_name = team_name
        self.from_team_roster = from_team_roster

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(tr("This command can only be used in a server."), ephemeral=True)
            return

        raid_type = self.values[0]
        name, _ = RAID_TYPES[raid_type]
        await edit_setup_panel(
            interaction,
            content=(
                tr("Choose the weekdays for **{0}** in **{1}**. Clear the selection to disable this raid's schedule.", name, self.team_name)
            ),
            view=RaidWeekdaysManageView(
                interaction.guild_id, raid_type, self.team_id, self.team_name,
                from_team_roster=self.from_team_roster,
            ),
        )


class RaidWeekdaysSelect(discord.ui.Select):
    def __init__(self, current: list[int]):
        super().__init__(
            placeholder=tr("Select raid weekdays"),
            min_values=0,
            max_values=7,
            options=[
                discord.SelectOption(label=tr(label), value=str(day), default=day in current)
                for day, label in WEEKDAY_OPTIONS
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        view.selected_weekdays = [int(value) for value in self.values]
        await edit_setup_panel(
            interaction,
            content=tr("{0}\nClick **Confirm** to save.", view.weekdays_summary()),
            view=view,
        )


class RaidWeekdaysManageView(SetupAdminView):
    def __init__(
        self, guild_id: int, raid_type: str, team_id: str, team_name: str, *, from_team_roster: bool,
    ):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.raid_type = raid_type
        self.team_id = team_id
        self.team_name = team_name
        self.from_team_roster = from_team_roster
        self.selected_weekdays = get_raid_weekdays_by_type(guild_id, team_id)[raid_type]
        self.add_item(RaidWeekdaysSelect(self.selected_weekdays))

    def weekdays_summary(self) -> str:
        labels = ", ".join(tr(label) for day, label in WEEKDAY_OPTIONS if day in self.selected_weekdays)
        name, _ = RAID_TYPES[self.raid_type]
        return f"**{self.team_name} · {name}** — {labels or tr('No days configured')}"

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(tr("This command can only be used in a server."), ephemeral=True)
            return

        if not set_raid_weekdays(guild.id, self.raid_type, self.selected_weekdays, self.team_id):
            await interaction.response.send_message(tr("Unknown raid."), ephemeral=True)
            return

        from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_team

        extend_setup_timer(interaction)
        await interaction.response.defer()
        _, message = await ensure_scheduling_panel_for_team(interaction.client, guild, self.team_id)
        await show_scheduling_settings(
            interaction, self.team_id, message=f"{self.weekdays_summary()}\n{message}",
            from_team_roster=self.from_team_roster,
        )

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_scheduling_settings(interaction, self.team_id, from_team_roster=self.from_team_roster)


class SchedulingChannelManageView(SetupAdminView):
    def __init__(self, team_id: str, team_name: str, *, from_team_roster: bool):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id
        self.from_team_roster = from_team_roster
        self.add_item(SchedulingChannelSelect(team_id, from_team_roster=from_team_roster))
        self.add_item(RaidWeekdaysTypeSelect(team_id, team_name, from_team_roster=from_team_roster))

    @discord.ui.button(label="Use Shared Channel", row=2)
    async def use_shared_channel(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await update_schedule_channel(interaction, self.team_id, None, from_team_roster=self.from_team_roster)

    @discord.ui.button(label="Back", row=2)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not self.from_team_roster:
            await open_scheduling_setup(interaction, selected_id=self.team_id)
            return

        from views.guild_admin.raid_team_views import open_raid_team
        await open_raid_team(interaction, self.team_id)


async def show_scheduling_settings(
    interaction: discord.Interaction, team_id: str, *, message: str = "", from_team_roster: bool = False,
):
    guild_id = interaction.guild_id
    team = get_raid_teams(guild_id).get(team_id)
    if team is None:
        await send_panel_error(interaction, tr("This raid team could not be found."))
        return

    team_name = discord.utils.escape_markdown(team["name"])
    channel = get_team_scheduling_channel_id(guild_id, team_id)
    channel_label = f"<#{channel}>" if channel else tr("No channel configured")
    if channel and get_team_scheduling_channel_override(guild_id, team_id) is None:
        channel_label += " (shared)"
    content = tr("**{0} Scheduling**\n{1}\nChoose a raid to set its weekdays.", team_name, channel_label)

    if message:
        content = f"{content}\n\n{message}"
    await edit_setup_panel(
        interaction, content=content,
        view=SchedulingChannelManageView(team_id, team_name, from_team_roster=from_team_roster),
    )


async def update_schedule_channel(
    interaction: discord.Interaction, team_id: str | None, channel_id: int | None, *,
    from_team_roster: bool = False,
):
    from services.scheduling.scheduling_panel_service import (
        ensure_scheduling_panel_for_guild,
        ensure_scheduling_panel_for_team,
    )

    guild = interaction.guild
    if guild is None:
        await send_panel_error(interaction, tr("This command can only be used in a server."))
        return
    extend_setup_timer(interaction)
    await interaction.response.defer()
    if team_id is None:
        set_scheduling_channel_id(guild.id, channel_id)
        _, message = await ensure_scheduling_panel_for_guild(interaction.client, guild)
        await open_scheduling_setup(interaction, message=message)
    else:
        set_team_scheduling_channel_id(guild.id, team_id, channel_id)
        _, message = await ensure_scheduling_panel_for_team(interaction.client, guild, team_id)
        await show_scheduling_settings(
            interaction, team_id, message=message, from_team_roster=from_team_roster,
        )
