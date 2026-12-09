import discord

from services.guild.raid_team_service import OPEN_RAID_TEAM_ID, get_raid_teams
from utils.panel_helpers import send_panel_error
from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import RaidDraft
from views.raid_builder.raid_builder_steps import RaidStep, add_step_navigation, finish_raid_step
from views.raid_team_picker import RaidTeamPicker, raid_team_options
from utils.localization import tr


class SignupRaidTeamView(RaidTeamPicker):
    def __init__(self, draft: RaidDraft, *, editing: bool):
        self.draft = draft
        self.editing = editing
        selected_id = draft.data.get("raid_team_id")
        options = [discord.SelectOption(
            label=tr("No Raid Team (Open Signup)"), value=OPEN_RAID_TEAM_ID,
            description=tr("Anyone can sign up. No player reminders."),
            default=selected_id == OPEN_RAID_TEAM_ID,
        )]
        options.extend(raid_team_options(get_raid_teams(draft.guild_id), selected_id))
        super().__init__(
            options, self.select_signup_team, selected_id=selected_id,
            timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS,
        )
        add_step_navigation(self, draft, RaidStep.TEAM, editing=editing, row=2)

    async def select_signup_team(self, interaction: discord.Interaction, team_id: str):
        if not self.draft.select_team(team_id):
            await send_panel_error(interaction, tr("That raid team is no longer available."))
            return
        await finish_raid_step(interaction, self.draft, RaidStep.TEAM, editing=self.editing)
