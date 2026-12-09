import discord

from utils.localization import LocalizedView, tr
from logic.player_specializations import spec_choices
from services.character.character_service import update_character_spec
from services.signup.signup_service import update_user_spec
from services.signup.signup_ui_service import (
    refresh_and_show_signup_options_from_channel,
)
from utils.panel_helpers import send_panel_error
from .helpers import get_signup_entry
from views.spec_select import selected_spec_and_role, spec_options


class EditSpecSelect(discord.ui.Select):
    def __init__(self, guild_id: int, raid_id: int, user_id: int, selected_class: str):
        self.guild_id = guild_id
        self.raid_id = raid_id
        self.user_id = user_id
        self.selected_class = selected_class

        options = spec_options(spec_choices(selected_class))

        super().__init__(
            placeholder=tr("Select spec for {0}", selected_class),
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction):
        entry = get_signup_entry(self.raid_id, str(self.user_id))
        if not entry:
            await send_panel_error(interaction, tr("Signup not found."))
            return

        selected_spec, role = selected_spec_and_role(self.values[0])

        ok = update_user_spec(
            raid_id=self.raid_id,
            user_id=str(self.user_id),
            selected_class=self.selected_class,
            selected_spec=selected_spec,
            role=role,
        )

        if not ok:
            await send_panel_error(interaction, tr("Could not update spec. The signup may no longer exist."))
            return

        update_character_spec(
            self.guild_id,
            self.user_id,
            self.selected_class,
            selected_spec,
            role,
        )

        shown = await refresh_and_show_signup_options_from_channel(
            interaction,
            self.raid_id,
            self.user_id,
        )

        if not shown and not interaction.response.is_done():
            await send_panel_error(interaction, tr("Spec updated, but failed to reopen signup options."))


class EditSpecView(LocalizedView):
    def __init__(self, guild_id: int, raid_id: int, user_id: int, selected_class: str):
        super().__init__(timeout=60)
        self.add_item(EditSpecSelect(guild_id, raid_id, user_id, selected_class))
