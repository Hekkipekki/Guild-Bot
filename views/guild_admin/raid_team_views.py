import discord

from utils.localization import LocalizedModal, LocalizedView, tr

from logic.embed.raid_embed_limits import fit_raid_embed_fields
from services.guild.raid_team_service import (
    DEFAULT_RAID_TEAM_ID,
    MAX_TEAM_DESCRIPTION_LENGTH,
    MAX_TEAM_NAME_LENGTH,
    archive_raid_team,
    get_raid_teams,
    raid_team_leader_mention,
    save_raid_team_name,
    set_raid_team_description,
    set_raid_team_leader,
    update_raid_team_members,
)
from services.scheduling.scheduling_panel_service import deactivate_team_scheduling_panel
from utils.embed_theme import build_panel_embed
from utils.panel_helpers import send_panel_error
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.guild_admin_manage_views import BackToSetupButton, show_scheduling_settings
from views.guild_admin.setup_panel import edit_setup_panel, extend_setup_timer, show_setup_modal
from views.raid_team_picker import RaidTeamPicker, raid_team_options


async def open_raid_teams(interaction: discord.Interaction, *, message: str | None = None):
    await edit_setup_panel(
        interaction,
        content=message or tr("Select a team to manage its roster, or create a new team."),
        view=RaidTeamsView(interaction.guild_id),
    )


async def open_raid_team(interaction: discord.Interaction, team_id: str):
    team = get_raid_teams(interaction.guild_id).get(team_id)
    if team is None:
        await send_panel_error(interaction, tr("This raid team could not be found."))
        return

    embed = build_panel_embed(title=team["name"], description=tr("Raid team roster"))
    embed.add_field(
        name=tr("Default Raid Leader"),
        value=raid_team_leader_mention(team) or tr("Uses the server default."),
        inline=False,
    )
    embed.add_field(
        name=tr("Default Raid Description"),
        value=team.get("description") or tr("Uses the server default."),
        inline=False,
    )
    members = team["member_ids"]
    embed.add_field(
        name=tr("Members ({0})", len(members)),
        value="\n".join(f"<@{user_id}>" for user_id in members) or tr("No members yet."),
    )
    fit_raid_embed_fields(embed)
    await edit_setup_panel(
        interaction, embed=embed, view=RaidTeamDetailView(team_id, team["name"]),
    )


class RaidTeamsView(RaidTeamPicker):
    def __init__(self, guild_id: int):
        teams = get_raid_teams(guild_id)
        super().__init__(
            raid_team_options(teams), open_raid_team,
            timeout=SETUP_PANEL_IDLE_SECONDS,
        )
        self.remove_team.disabled = not any(team_id != DEFAULT_RAID_TEAM_ID for team_id in teams)
        self.add_item(BackToSetupButton(row=2))

    async def edit_page(self, interaction: discord.Interaction):
        await edit_setup_panel(
            interaction, content=discord.utils.MISSING, embed=discord.utils.MISSING, view=self,
        )

    @discord.ui.button(label="Create Team", style=discord.ButtonStyle.success, row=2)
    async def create_team(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_setup_modal(interaction, RaidTeamNameModal())

    @discord.ui.button(label="Remove Raid Team", style=discord.ButtonStyle.danger, row=2)
    async def remove_team(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_team_removal(interaction)


async def open_raid_team_removal(interaction: discord.Interaction):
    teams = get_raid_teams(interaction.guild_id)
    teams.pop(DEFAULT_RAID_TEAM_ID, None)
    if not teams:
        await open_raid_teams(interaction, message=tr("There are no custom raid teams to remove."))
        return

    await edit_setup_panel(
        interaction, content=tr("Select the raid team you want to remove."), view=RaidTeamRemovalPicker(teams),
    )


class RaidTeamRemovalPicker(RaidTeamPicker):
    def __init__(self, teams: dict):
        super().__init__(raid_team_options(teams), self.confirm_selection, timeout=SETUP_PANEL_IDLE_SECONDS)

    async def edit_page(self, interaction: discord.Interaction):
        await edit_setup_panel(interaction, content=tr("Select the raid team you want to remove."), view=self)

    async def confirm_selection(self, interaction: discord.Interaction, team_id: str):
        team = get_raid_teams(interaction.guild_id).get(team_id)
        if team is None:
            await open_raid_team_removal(interaction)
            return

        name = discord.utils.escape_markdown(team["name"])
        await edit_setup_panel(
            interaction,
            content=(
                tr("Remove **{0}**? Its scheduling panel and future recurring posts will stop. Existing signups will be kept.", name)
            ),
            view=ConfirmRaidTeamRemovalView(team_id),
        )

    @discord.ui.button(label="Back", row=2)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_teams(interaction)


class ConfirmRaidTeamRemovalView(LocalizedView):
    def __init__(self, team_id: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id

    @discord.ui.button(label="Confirm Removal", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button):
        guild = interaction.guild
        if guild is None or not interaction.permissions.administrator:
            await send_panel_error(interaction, tr("You must be a server administrator to remove a raid team."))
            return

        extend_setup_timer(interaction)
        await interaction.response.defer()
        try:
            name = archive_raid_team(guild.id, self.team_id)
        except ValueError as error:
            await open_raid_teams(interaction, message=str(error))
            return

        await deactivate_team_scheduling_panel(guild, self.team_id)
        await open_raid_teams(interaction, message=tr("Removed **{0}**.", discord.utils.escape_markdown(name)))

    @discord.ui.button(label="Back", style=discord.ButtonStyle.secondary)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_team_removal(interaction)


class RaidTeamNameModal(LocalizedModal):
    def __init__(self, *, team_id: str | None = None, name: str = ""):
        super().__init__(
            title=tr("Rename Raid Team") if team_id else tr("Create Raid Team"),
            timeout=SETUP_PANEL_IDLE_SECONDS,
        )
        self.team_id = team_id
        self.team_name = discord.ui.TextInput(
            label=tr("Team name"), default=name or None, max_length=MAX_TEAM_NAME_LENGTH,
        )
        self.add_item(self.team_name)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            team_id = save_raid_team_name(interaction.guild_id, self.team_name.value, self.team_id)
        except ValueError as error:
            await send_panel_error(interaction, str(error))
            return
        await open_raid_team(interaction, team_id)


class RaidTeamDetailView(LocalizedView):
    def __init__(self, team_id: str, name: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id
        self.name = name

    async def _edit_members(self, interaction: discord.Interaction, *, remove: bool):
        await edit_setup_panel(
            interaction,
            content=tr("Select Discord members, then click Confirm."),
            view=RaidTeamMembersView(self.team_id, remove=remove),
        )

    @discord.ui.button(label="Add Members", row=0)
    async def add_members(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self._edit_members(interaction, remove=False)

    @discord.ui.button(label="Remove Members", row=0)
    async def remove_members(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self._edit_members(interaction, remove=True)

    @discord.ui.button(label="Rename Team", row=0)
    async def rename_team(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_setup_modal(
            interaction, RaidTeamNameModal(team_id=self.team_id, name=self.name),
        )

    @discord.ui.button(label="Default Raid Leader", row=0)
    async def default_leader(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await edit_setup_panel(
            interaction,
            content=tr("Select the Discord member to use as this team's default raid leader."),
            view=RaidTeamLeaderView(self.team_id),
        )

    @discord.ui.button(label="Back to Teams", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_teams(interaction)

    @discord.ui.button(label="Scheduling", row=1)
    async def scheduling(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_scheduling_settings(interaction, self.team_id, from_team_roster=True)

    @discord.ui.button(label="Default Description", row=1)
    async def default_description(self, interaction: discord.Interaction, _button: discord.ui.Button):
        team = get_raid_teams(interaction.guild_id).get(self.team_id)
        if team is None:
            await send_panel_error(interaction, tr("This raid team could not be found."))
            return
        await show_setup_modal(interaction, RaidTeamDescriptionModal(self.team_id, team.get("description", "")))


class RaidTeamDescriptionModal(LocalizedModal, title="Default Raid Description"):
    def __init__(self, team_id: str, description: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id
        self.description = discord.ui.TextInput(
            label=tr("Description"),
            style=discord.TextStyle.paragraph,
            default=description or None,
            placeholder=tr("Leave blank to use the server default"),
            max_length=MAX_TEAM_DESCRIPTION_LENGTH,
            required=False,
        )
        self.add_item(self.description)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            set_raid_team_description(interaction.guild_id, self.team_id, self.description.value)
        except ValueError as error:
            await send_panel_error(interaction, str(error))
            return
        await open_raid_team(interaction, self.team_id)


class RaidTeamLeaderView(LocalizedView):
    def __init__(self, team_id: str):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id

    async def _save(self, interaction: discord.Interaction, user_id: int | None):
        try:
            set_raid_team_leader(interaction.guild_id, self.team_id, user_id)
        except ValueError as error:
            await send_panel_error(interaction, str(error))
            return
        await open_raid_team(interaction, self.team_id)

    @discord.ui.select(cls=discord.ui.UserSelect, placeholder="Select one raid leader", row=0)
    async def select_leader(self, interaction: discord.Interaction, users: discord.ui.UserSelect):
        member = users.values[0]
        if member.bot:
            await send_panel_error(interaction, tr("Select a Discord member who can lead the raid."))
            return
        await self._save(interaction, member.id)

    @discord.ui.button(label="Clear Default Leader", row=1)
    async def clear_leader(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self._save(interaction, None)

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_team(interaction, self.team_id)


class RaidTeamMembersView(LocalizedView):
    def __init__(self, team_id: str, *, remove: bool):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.team_id = team_id
        self.remove = remove
        self.member_ids: list[int] = []

    @discord.ui.select(
        cls=discord.ui.UserSelect, placeholder="Select Discord members…", max_values=25, row=0,
    )
    async def select_members(self, interaction: discord.Interaction, users: discord.ui.UserSelect):
        self.member_ids = [member.id for member in users.values if self.remove or not member.bot]
        action = tr("remove") if self.remove else tr("add")
        await edit_setup_panel(
            interaction,
            content=tr("Selected {0} member(s) to {1}. Click Confirm.", len(self.member_ids), action),
            view=self,
        )

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if not self.member_ids:
            await send_panel_error(interaction, tr("Select at least one Discord member."))
            return
        try:
            update_raid_team_members(
                interaction.guild_id, self.team_id, self.member_ids, remove=self.remove,
            )
        except ValueError as error:
            await send_panel_error(interaction, str(error))
            return
        await open_raid_team(interaction, self.team_id)

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await open_raid_team(interaction, self.team_id)
