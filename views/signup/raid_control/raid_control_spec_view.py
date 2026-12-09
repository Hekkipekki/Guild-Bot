import discord

from utils.localization import LocalizedView, tr

from services.comp.comp_control_service import apply_comp_player_spec
from services.raid.raid_control_service import change_player_spec, get_signup_data, get_valid_specs_for_player
from services.signup.signup_refresh_service import refresh_signup_message_by_id
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.permissions import can_manage_raid_tools
from views.spec_select import selected_spec_and_role, spec_label, spec_options


class RaidControlSpecSelectView(LocalizedView):
    def __init__(self, raid_id: str, user_id: str, *, player_offset: int = 0):
        super().__init__(timeout=120)
        self.raid_id = raid_id
        self.user_id = user_id
        self.player_offset = player_offset
        choices = spec_options(get_valid_specs_for_player(raid_id, user_id))
        self.select = discord.ui.Select(
            placeholder=tr("Select a spec and role"),
            options=choices or [discord.SelectOption(label=tr("No available specs"), value="none")],
            disabled=not choices,
            row=0,
        )
        self.select.callback = self.change_spec
        self.add_item(self.select)

    async def change_spec(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await send_panel_error(interaction, tr("You do not have access to raid control."))
            return

        spec, role = selected_spec_and_role(self.select.values[0])
        signup = get_signup_data(self.raid_id) or {}
        await interaction.response.defer()
        if signup.get("comp_message_id"):
            ok, message = await apply_comp_player_spec(
                channel=interaction.channel, guild_id=interaction.guild_id, raid_id=self.raid_id,
                user_id=self.user_id, spec=spec, role=role,
            )
        else:
            ok = change_player_spec(self.raid_id, self.user_id, spec, role)
            message = tr("Could not change this player's spec.")
            if ok:
                message = tr("Updated to **{0}** for this raid.", spec_label(spec, role))
                if not await refresh_signup_message_by_id(interaction.channel, int(self.raid_id)):
                    message += " The signup message could not be refreshed."

        if not ok:
            await send_panel_error(interaction, message)
            return
        await self.return_to_controls(interaction, message)

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.return_to_controls(interaction, tr("Raid control panel"))

    async def return_to_controls(self, interaction: discord.Interaction, content: str):
        from views.signup.raid_control.raid_control_view import RaidControlView

        await safe_panel_edit(
            interaction, content=content, view=RaidControlView(self.raid_id, player_offset=self.player_offset),
        )