from __future__ import annotations

import logging

import discord

from data.scheduling_store import get_panel, load_scheduling, save_scheduling, scheduling_panel_id
from services.guild.guild_settings_service import (
    get_raid_weekdays_by_type,
    get_scheduling_message_id,
    get_team_scheduling_channel_id,
    get_team_scheduling_channel_override,
    set_scheduling_message_id,
)
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, get_raid_teams, is_raid_team_archived
from services.panels.permanent_panel_service import PermanentPanelDefinition, ensure_permanent_panel
from services.scheduling.scheduling_service import (
    build_scheduling_embed,
    build_scheduling_overview,
    clear_old_absences,
    create_scheduling_panel,
    scheduling_teams_for_channel,
    set_panel_message_id,
)
from views.scheduling.scheduling_message_view import SchedulingMessageView
from utils.localization import activate_language, tr


logger = logging.getLogger(__name__)


async def _retire_scheduling_message(guild: discord.Guild, panel: dict) -> None:
    channel_id = panel.get("channel_id")
    message_id = panel.get("message_id")
    if not channel_id or not message_id:
        return

    try:
        channel_id = int(channel_id)
        channel = guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)
        message = await channel.fetch_message(int(message_id))
        await message.edit(content=tr("This scheduling panel has moved or been deactivated."), embed=None, view=None)
    except discord.NotFound:
        return
    except discord.HTTPException:
        logger.warning("Could not retire scheduling message %s in guild %s", message_id, guild.id)


async def deactivate_team_scheduling_panel(guild: discord.Guild, team_id: str) -> None:
    data = load_scheduling(guild.id)
    panel = get_panel(data, scheduling_panel_id(guild.id, team_id))
    if panel:
        previous = dict(panel)
        panel.update(channel_id=None, message_id=None)
        save_scheduling(guild.id, data)
        await _retire_scheduling_message(guild, previous)
    if get_team_scheduling_channel_id(guild.id, DEFAULT_RAID_TEAM_ID):
        await ensure_permanent_panel(None, guild, SCHEDULING_PANEL)


def _scheduling_definition(team_id: str, team_name: str = "") -> PermanentPanelDefinition:
    is_default = team_id == DEFAULT_RAID_TEAM_ID

    def get_message_ids(guild_id: int):
        panel = get_panel(load_scheduling(guild_id), scheduling_panel_id(guild_id, team_id)) or {}
        saved = panel.get("message_id")
        if is_default:
            return saved, get_scheduling_message_id(guild_id)
        return (saved,)

    def set_message_id(guild_id: int, message_id: int | None):
        if is_raid_team_archived(guild_id, team_id):
            return
        set_panel_message_id(guild_id, scheduling_panel_id(guild_id, team_id), message_id)
        if is_default:
            set_scheduling_message_id(guild_id, message_id)

    async def prepare(guild: discord.Guild, channel: discord.abc.Messageable):
        panel_id = scheduling_panel_id(guild.id, team_id)
        previous = get_panel(load_scheduling(guild.id), panel_id)
        if previous and str(previous.get("channel_id")) != str(channel.id):
            await _retire_scheduling_message(guild, previous)
            set_message_id(guild.id, None)

        if is_raid_team_archived(guild.id, team_id):
            raise ValueError(tr("This raid team has been removed."))
        create_scheduling_panel(guild.id, channel.id, team_id)
        clear_old_absences(guild.id, panel_id)
        if is_default:
            for other_id in scheduling_teams_for_channel(guild.id, channel.id):
                if other_id == DEFAULT_RAID_TEAM_ID:
                    continue
                other_panel_id = scheduling_panel_id(guild.id, other_id)
                previous = get_panel(load_scheduling(guild.id), other_panel_id)
                if previous and previous.get("message_id"):
                    create_scheduling_panel(guild.id, channel.id, other_id)
                    set_panel_message_id(guild.id, other_panel_id, None)
                    await _retire_scheduling_message(guild, previous)
                else:
                    create_scheduling_panel(guild.id, channel.id, other_id)
                clear_old_absences(guild.id, other_panel_id)

    def build_payload(guild: discord.Guild) -> dict:
        panel_id = scheduling_panel_id(guild.id, team_id)
        return {
            "content": None,
            "embed": (build_scheduling_overview(guild.id, get_team_scheduling_channel_id(guild.id, team_id))
                      if is_default else build_scheduling_embed(guild.id, panel_id)),
            "view": SchedulingMessageView(panel_id),
        }

    return PermanentPanelDefinition(
        key="scheduling" if is_default else f"scheduling_{team_id}",
        label=tr("Scheduling") if is_default else tr("{0} Scheduling", team_name),
        get_channel_id=lambda guild_id: get_team_scheduling_channel_id(guild_id, team_id),
        get_message_ids=get_message_ids,
        set_message_id=set_message_id,
        build_payload=build_payload,
        prepare=prepare,
    )


SCHEDULING_PANEL = _scheduling_definition(DEFAULT_RAID_TEAM_ID)


def get_team_scheduling_panels(guild_id: int) -> list[PermanentPanelDefinition]:
    data = load_scheduling(guild_id)
    return [
        _scheduling_definition(team_id, team["name"])
        for team_id, team in get_raid_teams(guild_id).items()
        if team_id != DEFAULT_RAID_TEAM_ID
        and get_team_scheduling_channel_id(guild_id, team_id) != get_team_scheduling_channel_id(guild_id, DEFAULT_RAID_TEAM_ID)
        and (
            any(get_raid_weekdays_by_type(guild_id, team_id).values())
            or get_team_scheduling_channel_override(guild_id, team_id)
            or get_panel(data, scheduling_panel_id(guild_id, team_id))
        )
    ]


async def ensure_scheduling_panel_for_team(
    bot: discord.Client, guild: discord.Guild, team_id: str,
) -> tuple[bool, str]:
    activate_language(guild.id)
    team = get_raid_teams(guild.id).get(team_id)
    if team is None:
        return False, tr("This raid team could not be found.")

    definition = _scheduling_definition(team_id, team["name"])
    channel_id = definition.get_channel_id(guild.id)
    if channel_id and channel_id == SCHEDULING_PANEL.get_channel_id(guild.id):
        return await ensure_permanent_panel(bot, guild, SCHEDULING_PANEL)
    if definition.get_channel_id(guild.id) is None:
        data = load_scheduling(guild.id)
        panel = get_panel(data, scheduling_panel_id(guild.id, team_id))
        if panel and panel.get("message_id"):
            await _retire_scheduling_message(guild, panel)
            # Reload after I/O so an intervening absence edit is preserved.
            data = load_scheduling(guild.id)
            panel = get_panel(data, scheduling_panel_id(guild.id, team_id))
            if panel:
                panel.update(channel_id=None, message_id=None)
                save_scheduling(guild.id, data)
            if team_id == DEFAULT_RAID_TEAM_ID:
                set_scheduling_message_id(guild.id, None)
        return False, tr("No scheduling channel configured for this team.")

    return await ensure_permanent_panel(bot, guild, definition)


async def ensure_scheduling_panel_for_guild(
    bot: discord.Client, guild: discord.Guild,
) -> tuple[bool, str]:
    activate_language(guild.id)
    panels = [SCHEDULING_PANEL, *get_team_scheduling_panels(guild.id)]
    configured = [panel for panel in panels if panel.get_channel_id(guild.id)]
    if not configured:
        return False, tr("No Scheduling channel configured.")

    results = [await ensure_permanent_panel(bot, guild, panel) for panel in configured]
    return all(ok for ok, _ in results), "\n".join(message for _, message in results)[:1500]
