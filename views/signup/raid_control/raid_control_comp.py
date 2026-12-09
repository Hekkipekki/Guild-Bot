import traceback

import discord

from services.comp.roster_comp_service import analyze_roster_comp
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.permissions import can_manage_raid_tools
from views.signup.comp.comp_bench_view import continue_comp_build
from views.signup.comp.comp_choice_view import CompChoiceView
from utils.localization import tr


async def handle_post_comp(interaction: discord.Interaction, *, raid_id: str) -> bool:
    if not can_manage_raid_tools(interaction):
        await send_panel_error(interaction, tr("You do not have access to build this comp."))
        return False

    try:
        state, payload = analyze_roster_comp(raid_id)
        if state == "error" or payload is None:
            await send_panel_error(interaction, tr("Could not build comp. The raid may no longer exist."))
            return False

        if state == "ambiguous":
            await safe_panel_edit(
                interaction, content=tr("Choose a tank, healer, and DPS mix."),
                view=CompChoiceView(payload["option_226"], payload["option_235"]),
            )
            return True

        comp_data = payload.get("comp_data")
        if not comp_data:
            await send_panel_error(interaction, tr("Could not build comp data."))
            return False

        return await continue_comp_build(interaction, comp_data)
    except Exception:
        traceback.print_exc()
        await send_panel_error(interaction, tr("Could not post this comp."))
        return False