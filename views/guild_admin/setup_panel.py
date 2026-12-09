import asyncio

import discord

from utils.discord_utils import delete_interaction_after
from utils.localization import LocalizedModal, LocalizedView, activate_language, tr
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.permissions import can_manage_raid_tools
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS, SHORT_CONFIRMATION_AUTO_DELETE_SECONDS
from views.raid_team_picker import RaidTeamPicker


async def require_setup_admin(interaction: discord.Interaction) -> bool:
    activate_language(interaction.guild_id)
    if can_manage_raid_tools(interaction):
        return True
    if interaction.guild is None:
        await send_panel_error(interaction, tr("This command can only be used in a server."))
    else:
        await send_panel_error(interaction, tr("Only server administrators and Guild Bot admins can configure the bot."))
    return False


class _SetupAdminInteraction:
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await require_setup_admin(interaction)


class SetupAdminView(_SetupAdminInteraction, LocalizedView):
    pass


class SetupAdminModal(_SetupAdminInteraction, LocalizedModal):
    pass


class SetupRaidTeamPicker(_SetupAdminInteraction, RaidTeamPicker):
    pass


_timers: dict[int, tuple[discord.Interaction, asyncio.Task]] = {}


def _schedule_close(message_id: int, interaction: discord.Interaction, delay: int) -> None:
    previous = _timers.get(message_id)
    if previous:
        previous[1].cancel()

    task = asyncio.create_task(delete_interaction_after(interaction, delay))
    _timers[message_id] = (interaction, task)

    def remove_timer(finished: asyncio.Task) -> None:
        current = _timers.get(message_id)
        if current and current[1] is finished:
            del _timers[message_id]

    task.add_done_callback(remove_timer)


async def start_setup_timer(interaction: discord.Interaction) -> None:
    try:
        message = await interaction.original_response()
    except discord.HTTPException:
        return
    if message.id not in _timers:
        _schedule_close(message.id, interaction, SETUP_PANEL_IDLE_SECONDS)


def extend_setup_timer(interaction: discord.Interaction) -> None:
    if interaction.message is None:
        return
    timer = _timers.get(interaction.message.id)
    if timer:
        # A modal open or an error response cannot delete the setup message.
        # Keep the token from the last successful setup message update.
        _schedule_close(interaction.message.id, timer[0], SETUP_PANEL_IDLE_SECONDS)


async def edit_setup_panel(interaction: discord.Interaction, *, content=None, embed=None, view=None):
    extend_setup_timer(interaction)
    await safe_panel_edit(interaction, content=content, embed=embed, view=view)
    if interaction.message is not None:
        delay = SETUP_PANEL_IDLE_SECONDS if view else SHORT_CONFIRMATION_AUTO_DELETE_SECONDS
        _schedule_close(interaction.message.id, interaction, delay)


async def show_setup_modal(interaction: discord.Interaction, modal: discord.ui.Modal) -> None:
    extend_setup_timer(interaction)
    await interaction.response.send_modal(modal)
