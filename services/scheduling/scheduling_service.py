from __future__ import annotations

from datetime import date, timedelta

import discord

from constants.raid_types import RAID_TYPES
from data.scheduling_store import (
    get_panel, get_panel_absences, load_scheduling, save_scheduling, scheduling_panel_id,
)
from logic.embed.raid_embed_limits import fit_raid_embed_fields
from services.guild.guild_settings_service import get_raid_weekdays_by_type
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, get_raid_teams, is_raid_team_archived


WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _dates_for_weekdays(weekdays: list[int], weeks: int, min_days_ahead: int) -> list[date]:
    today = date.today()
    return [
        raid_date
        for offset in range(min_days_ahead, weeks * 7 + 1)
        if (raid_date := today + timedelta(days=offset)).weekday() in weekdays
    ]


def get_raid_dates_ahead(
    guild_id: int | str,
    raid_type: str,
    weeks: int = 4,
    min_days_ahead: int = 7,
    *,
    team_id: str = DEFAULT_RAID_TEAM_ID,
) -> list[date]:
    if is_raid_team_archived(guild_id, team_id):
        return []
    weekdays = get_raid_weekdays_by_type(guild_id, team_id).get(raid_type, [])
    return _dates_for_weekdays(weekdays, weeks, min_days_ahead)


def build_absence_options(
    guild_id: int | str,
    panel_id: str,
    user_id: int | str,
    raid_type: str,
) -> list[discord.SelectOption]:
    panel = get_panel(load_scheduling(guild_id), panel_id) or {}
    absences = get_panel_absences(panel, raid_type)
    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)

    return [
        discord.SelectOption(
            label=f"W.{raid_date.isocalendar().week} {WEEKDAY_LABELS[raid_date.weekday()]} {raid_date:%d/%m}",
            value=raid_date.isoformat(),
            default=str(user_id) in absences.get(raid_date.isoformat(), {}),
        )
        for raid_date in get_raid_dates_ahead(guild_id, raid_type, team_id=team_id)
    ]


def create_scheduling_panel(
    guild_id: int | str, channel_id: int | str, team_id: str = DEFAULT_RAID_TEAM_ID,
) -> str:
    data = load_scheduling(guild_id)
    panel_id = scheduling_panel_id(guild_id, team_id)
    panel = data.setdefault("panels", {}).setdefault(panel_id, {})
    if panel.get("channel_id") != str(channel_id):
        panel["message_id"] = None
    panel.update(guild_id=str(guild_id), channel_id=str(channel_id), raid_team_id=team_id)
    panel.setdefault("message_id", None)
    panel.setdefault("absences", {})
    panel.setdefault("raid_absences", {})
    save_scheduling(guild_id, data)
    return panel_id


def set_panel_message_id(guild_id: int | str, panel_id: str, message_id: int | str | None) -> None:
    data = load_scheduling(guild_id)
    panel = get_panel(data, panel_id)
    if not panel:
        return
    panel["message_id"] = str(message_id) if message_id is not None else None
    save_scheduling(guild_id, data)


def add_absence(
    guild_id: int | str,
    panel_id: str,
    *,
    raid_type: str,
    user_id: int | str,
    display_name: str,
    dates: list[str],
    reason: str = "",
) -> bool:
    data = load_scheduling(guild_id)
    panel = get_panel(data, panel_id)
    if not panel or raid_type not in RAID_TYPES:
        return False

    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
    visible_dates = {
        day.isoformat() for day in get_raid_dates_ahead(guild_id, raid_type, team_id=team_id)
    }
    if not dates or not set(dates) <= visible_dates:
        return False

    absences = panel.setdefault("raid_absences", {}).setdefault(raid_type, {})
    user_id = str(user_id)
    for date_iso in visible_dates.intersection(absences):
        absences[date_iso].pop(user_id, None)
        if not absences[date_iso]:
            del absences[date_iso]

    for date_iso in dates:
        absences.setdefault(date_iso, {})[user_id] = {
            "user_id": user_id,
            "name": display_name,
            "reason": reason.strip(),
        }

    save_scheduling(guild_id, data)
    return True


def clear_old_absences(guild_id: int | str, panel_id: str) -> int:
    data = load_scheduling(guild_id)
    panel = get_panel(data, panel_id)
    if not panel:
        return 0

    today_iso = date.today().isoformat()
    removed = 0
    buckets = [get_panel_absences(panel, None), *panel.get("raid_absences", {}).values()]
    for absences in buckets:
        for date_iso in list(absences):
            if date_iso < today_iso:
                del absences[date_iso]
                removed += 1

    if removed:
        save_scheduling(guild_id, data)
    return removed


def _format_absence_entry(user_id: str, entry: dict) -> str:
    name = discord.utils.escape_markdown(entry.get("name") or user_id)
    reason = discord.utils.escape_markdown((entry.get("reason") or "No reason").strip())
    return f"{name} · {reason}"


def _date_line(raid_date: date, absences: dict) -> str:
    heading = f"**{WEEKDAY_LABELS[raid_date.weekday()]} {raid_date:%d/%m}**"
    players = absences.get(raid_date.isoformat(), {})
    if not players:
        return heading
    entries = sorted(_format_absence_entry(user_id, entry) for user_id, entry in players.items())
    return "\n".join([f"{heading} · {len(entries)} absent", *(f"• {entry}" for entry in entries)])


def build_scheduling_embed(guild_id: int | str, panel_id: str) -> discord.Embed:
    panel = get_panel(load_scheduling(guild_id), panel_id) or {}
    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
    by_type = get_raid_weekdays_by_type(guild_id, team_id)
    team = get_raid_teams(int(guild_id)).get(team_id, {})
    team_name = team.get("name", "Default Raid Team")
    embed = discord.Embed(
        title=f"Raid Scheduling · {team_name}",
        description=(
            "Click **Absent**, choose a raid, and select the dates you will miss. "
            "Click **Confirm Dates**, enter a reason, and submit."
        ),
        color=discord.Color.purple(),
    )

    for raid_type, (name, _) in RAID_TYPES.items():
        dates = _dates_for_weekdays(by_type[raid_type], weeks=4, min_days_ahead=7)
        absences = get_panel_absences(panel, raid_type)
        lines = [_date_line(raid_date, absences) for raid_date in dates]
        embed.add_field(name=name, value="\n".join(lines) or "No raid days configured.", inline=False)

    legacy = get_panel_absences(panel, None)
    today = date.today()
    legacy_dates = sorted(date.fromisoformat(value) for value in legacy if value >= today.isoformat())
    if legacy_dates:
        embed.add_field(
            name="Existing absences for all raids",
            value="\n".join(_date_line(raid_date, legacy) for raid_date in legacy_dates),
            inline=False,
        )

    fit_raid_embed_fields(embed)
    return embed


async def refresh_scheduling_message(client, guild_id: int | str, panel_id: str) -> tuple[bool, str]:
    from views.scheduling.scheduling_message_view import SchedulingMessageView

    data = load_scheduling(guild_id)
    panel = get_panel(data, panel_id)
    if not panel:
        return False, "Scheduling panel not found."
    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
    if is_raid_team_archived(guild_id, team_id):
        return False, "This raid team has been removed."

    clear_old_absences(guild_id, panel_id)
    channel_id = panel.get("channel_id")
    message_id = panel.get("message_id")
    if not channel_id or not message_id:
        return False, "Scheduling message missing channel or message id."

    try:
        channel = client.get_channel(int(channel_id)) or await client.fetch_channel(int(channel_id))
        message = await channel.fetch_message(int(message_id))
        if is_raid_team_archived(guild_id, team_id):
            return False, "This raid team has been removed."
        await message.edit(
            content=None,
            embed=build_scheduling_embed(guild_id, panel_id),
            view=SchedulingMessageView(panel_id),
        )
    except discord.HTTPException:
        return False, "Could not refresh the scheduling message."

    return True, "Scheduling updated."
