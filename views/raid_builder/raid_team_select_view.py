import discord

from services.guild.raid_team_service import (
    DEFAULT_RAID_TEAM_ID,
    OPEN_RAID_TEAM_ID,
    OPEN_RAID_TEAM_NAME,
    get_raid_teams,
    get_signup_raid_team,
)
from utils.panel_helpers import safe_panel_edit, send_panel_error
from views.raid_builder.raid_builder_helpers import build_preview_embed, default_raid_leader
from views.raid_team_picker import RaidTeamPicker, raid_team_options


class ChooseRaidTeamButton(discord.ui.Button):
    def __init__(self, raid_data: dict, existing_template_name: str | None):
        super().__init__(label="Raid Team", row=0)
        self.raid_data = dict(raid_data)
        self.existing_template_name = existing_template_name

    async def callback(self, interaction: discord.Interaction):
        await safe_panel_edit(
            interaction,
            content="Choose which team is expected to sign up for this raid.",
            view=SignupRaidTeamView(
                interaction.guild_id, self.raid_data, self.existing_template_name,
            ),
        )


class SignupRaidTeamView(RaidTeamPicker):
    def __init__(self, guild_id: int, raid_data: dict, existing_template_name: str | None):
        self.raid_data = dict(raid_data)
        self.existing_template_name = existing_template_name
        selected_id = raid_data.get("raid_team_id") or DEFAULT_RAID_TEAM_ID
        options = [discord.SelectOption(
            label=OPEN_RAID_TEAM_NAME,
            value=OPEN_RAID_TEAM_ID,
            description="No expected roster",
            default=selected_id == OPEN_RAID_TEAM_ID,
        )]
        options.extend(raid_team_options(get_raid_teams(guild_id), selected_id))
        super().__init__(options, self.select_signup_team, selected_id=selected_id)

    async def select_signup_team(self, interaction: discord.Interaction, team_id: str):
        team = get_signup_raid_team(interaction.guild_id, team_id)
        if team is None:
            await send_panel_error(interaction, "That raid team is no longer available.")
            return
        self.raid_data["raid_team_id"] = team_id
        self.raid_data["leader"] = default_raid_leader(interaction.guild_id, team)
        await self._return_to_builder(interaction)

    @discord.ui.button(label="Back", row=2)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self._return_to_builder(interaction)

    async def _return_to_builder(self, interaction: discord.Interaction):
        from views.raid_builder.raid_builder_view import RaidBuilderView

        await safe_panel_edit(
            interaction,
            embed=build_preview_embed(interaction.guild, self.raid_data),
            view=RaidBuilderView(self.raid_data, self.existing_template_name),
        )
