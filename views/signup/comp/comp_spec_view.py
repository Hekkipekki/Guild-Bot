from typing import TYPE_CHECKING

import discord

from utils.localization import LocalizedView, tr

from logic.player_specializations import spec_choices
from services.comp.comp_control_service import apply_comp_player_spec, get_comp_control_players
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.permissions import can_manage_raid_tools
from views.spec_select import selected_spec_and_role, spec_options

if TYPE_CHECKING:
    from views.signup.comp.comp_control_view import CompControlView


async def open_comp_spec(interaction: discord.Interaction, control: "CompControlView"):
    player = next((
        player for player in get_comp_control_players(control.raid_id)
        if player["user_id"] == control.selected_user_id
    ), None)
    if not player:
        await send_panel_error(interaction, tr("This player is no longer available."))
        return

    options = spec_options(spec_choices(player.get("class")))
    if not options:
        await send_panel_error(interaction, tr("There are no valid spec choices for this player."))
        return

    current = f"{player.get('spec')}|{player.get('role')}"
    for option in options:
        option.default = option.value == current
    name = discord.utils.escape_markdown(player["name"])
    await safe_panel_edit(
        interaction, content=tr("Choose a spec and role for **{0}** for this raid.", name),
        view=CompSpecView(control, options),
    )


class CompSpecView(LocalizedView):
    def __init__(self, control: "CompControlView", options: list[discord.SelectOption]):
        super().__init__(timeout=120)
        self.control = control
        select = discord.ui.Select(placeholder=tr("Select a spec and role"), options=options, row=0)
        select.callback = self.change_spec
        self.select = select
        self.add_item(select)

    async def change_spec(self, interaction: discord.Interaction):
        if not can_manage_raid_tools(interaction):
            await send_panel_error(interaction, tr("You do not have access to comp control."))
            return

        spec, role = selected_spec_and_role(self.select.values[0])
        await interaction.response.defer()
        ok, message = await apply_comp_player_spec(
            channel=interaction.channel, guild_id=interaction.guild_id, raid_id=self.control.raid_id,
            user_id=self.control.selected_user_id, spec=spec, role=role,
        )
        if not ok:
            await send_panel_error(interaction, message)
            return
        await self.control.refresh_panel(interaction, content=message)

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await self.control.refresh_panel(interaction)