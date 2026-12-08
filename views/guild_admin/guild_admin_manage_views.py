import discord

from constants.raid_types import RAID_TYPES

from services.guild.guild_settings_service import (
    add_raid_control_user,
    remove_raid_control_user,
    get_raid_weekdays_by_type,
    set_raid_weekdays,
    set_scheduling_channel_id,
)

from utils.emoji_helpers import parse_button_emoji
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.setup_panel import edit_setup_panel, extend_setup_timer
from views.guild_admin.guild_admin_helpers import build_guild_config_embed


async def _return_to_setup_overview(
    interaction: discord.Interaction,
    *,
    content: str | None = None,
) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "⚠ This command can only be used in a server.",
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
            label="Back",
            emoji=parse_button_emoji("leave"),
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await _return_to_setup_overview(interaction)


class PendingUserSelect(discord.ui.UserSelect):
    def __init__(self, *, mode: str):
        self.mode = mode
        placeholder = "Select users to add as admins" if mode == "add" else "Select admins to remove"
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
                f"Selected: {mentions}\n\n"
                "Click **Confirm** to save these changes, or **Back** to cancel."
            ),
            view=view,
        )


class ConfirmUserSelectionButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Confirm",
            style=discord.ButtonStyle.success,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        view = self.view
        if guild is None or not isinstance(view, ConfirmUserSelectionView):
            await interaction.response.send_message(
                "⚠ This command can only be used in a server.", ephemeral=True
            )
            return

        if not view.selected_user_ids:
            await interaction.response.send_message(
                "Select at least one user before confirming.", ephemeral=True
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
            content=f"✅ Updated admins. Changed {changed} user(s).",
        )


class ConfirmUserSelectionView(discord.ui.View):
    def __init__(self, *, mode: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.mode = mode
        self.selected_user_ids: list[int] = []
        self.add_item(PendingUserSelect(mode=mode))
        self.add_item(ConfirmUserSelectionButton())
        self.add_item(BackToSetupButton(row=1))


class RaidAdminManageChoiceView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)

    @discord.ui.button(label="Add Admin", style=discord.ButtonStyle.secondary, row=0)
    async def add_admin(self, interaction: discord.Interaction, button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content="Select users, then click Confirm.",
            embed=None,
            view=ConfirmUserSelectionView(mode="add"),
        )

    @discord.ui.button(label="Remove Admin", style=discord.ButtonStyle.secondary, row=0)
    async def remove_admin(self, interaction: discord.Interaction, button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content="Select users, then click Confirm.",
            embed=None,
            view=ConfirmUserSelectionView(mode="remove"),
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
    def __init__(self):
        super().__init__(
            placeholder="Select the Scheduling channel",
            channel_types=[discord.ChannelType.text],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return

        from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_guild

        channel = self.values[0]
        set_scheduling_channel_id(guild.id, channel.id)
        extend_setup_timer(interaction)
        await interaction.response.defer()
        _, message = await ensure_scheduling_panel_for_guild(interaction.client, guild)
        await edit_setup_panel(
            interaction,
            content=f"Scheduling channel: {channel.mention}\n{message}\nChoose a raid to set its weekdays.",
            view=SchedulingChannelManageView(),
        )


class RaidWeekdaysTypeSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(
            placeholder="Choose a raid to set its weekdays",
            options=[
                discord.SelectOption(label=name, value=raid_type)
                for raid_type, (name, _) in RAID_TYPES.items()
            ],
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return

        raid_type = self.values[0]
        name, _ = RAID_TYPES[raid_type]
        await edit_setup_panel(
            interaction,
            content=f"Choose the weekdays for **{name}**. Clear the selection to disable its schedule.",
            view=RaidWeekdaysManageView(interaction.guild_id, raid_type),
        )


class RaidWeekdaysSelect(discord.ui.Select):
    def __init__(self, current: list[int]):
        super().__init__(
            placeholder="Select raid weekdays",
            min_values=0,
            max_values=7,
            options=[
                discord.SelectOption(label=label, value=str(day), default=day in current)
                for day, label in WEEKDAY_OPTIONS
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        view = self.view
        view.selected_weekdays = [int(value) for value in self.values]
        await edit_setup_panel(
            interaction,
            content=f"{view.weekdays_summary()}\nClick **Confirm** to save.",
            view=view,
        )


class RaidWeekdaysManageView(discord.ui.View):
    def __init__(self, guild_id: int, raid_type: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.raid_type = raid_type
        self.selected_weekdays = get_raid_weekdays_by_type(guild_id)[raid_type]
        self.add_item(RaidWeekdaysSelect(self.selected_weekdays))

    def weekdays_summary(self) -> str:
        labels = ", ".join(label for day, label in WEEKDAY_OPTIONS if day in self.selected_weekdays)
        name, _ = RAID_TYPES[self.raid_type]
        return f"**{name}** · {labels or 'No days configured'}"

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return

        if not set_raid_weekdays(guild.id, self.raid_type, self.selected_weekdays):
            await interaction.response.send_message("Unknown raid.", ephemeral=True)
            return

        from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_guild

        extend_setup_timer(interaction)
        await interaction.response.defer()
        _, message = await ensure_scheduling_panel_for_guild(interaction.client, guild)
        await edit_setup_panel(
            interaction,
            content=f"{self.weekdays_summary()}\n{message}",
            view=SchedulingChannelManageView(),
        )

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content="Choose the Scheduling channel and configure weekdays for each raid.",
            view=SchedulingChannelManageView(),
        )


class SchedulingChannelManageView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.add_item(SchedulingChannelSelect())
        self.add_item(RaidWeekdaysTypeSelect())
        self.add_item(BackToSetupButton(row=2))
