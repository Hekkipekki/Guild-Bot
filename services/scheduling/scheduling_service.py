from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import discord
from utils.localization import activate_language, tr

from constants.raid_types import RAID_TYPES
from data.scheduling_store import (
    get_panel, get_panel_absences, load_scheduling, save_scheduling, scheduling_panel_id,
)
from data.signup_store import load_signups
from logic.embed.raid_embed_limits import fit_raid_embed_fields
from services.guild.guild_settings_service import get_raid_weekdays_by_type, get_team_scheduling_channel_id
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, get_raid_teams, is_raid_team_archived


WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SWEDEN_TZ = ZoneInfo("Europe/Stockholm")


def scheduling_today() -> date:
    return datetime.now(SWEDEN_TZ).date()


def scheduling_teams_for_channel(guild_id: int, channel_id: int) -> dict:
    return {
        key: team for key, team in get_raid_teams(guild_id).items()
        if get_team_scheduling_channel_id(guild_id, key) == channel_id
    }


def can_report_for_team(guild_id: int, team_id: str, user_id: int) -> bool:
    teams = get_raid_teams(guild_id)
    team = teams.get(team_id)
    if team is None:
        return False
    members = team.get("member_ids", [])
    member_id = str(user_id)
    if team_id == DEFAULT_RAID_TEAM_ID and not members:
        return not any(member_id in other.get("member_ids", []) for other in teams.values())
    return member_id in members


def _dates_for_weekdays(weekdays: list[int], weeks: int, min_days_ahead: int) -> list[date]:
    today = scheduling_today()
    return [
        raid_date
        for offset in range(min_days_ahead, weeks * 7 + 1)
        if (raid_date := today + timedelta(days=offset)).weekday() in weekdays
    ]


def get_raid_dates_ahead(
    guild_id: int | str,
    raid_type: str,
    weeks: int = 4,
    min_days_ahead: int = 0,
    *,
    team_id: str = DEFAULT_RAID_TEAM_ID,
) -> list[date]:
    if is_raid_team_archived(guild_id, team_id):
        return []
    weekdays = get_raid_weekdays_by_type(guild_id, team_id).get(raid_type, [])
    dates = set(_dates_for_weekdays(weekdays, weeks, min_days_ahead))
    today = scheduling_today()
    for signup in load_signups(guild_id).values():
        if (signup.get("raid_team_id") or DEFAULT_RAID_TEAM_ID) != team_id or signup.get("raid_type") != raid_type:
            continue
        if not isinstance(start := signup.get("start_ts"), int):
            continue
        day = datetime.fromtimestamp(start, SWEDEN_TZ).date()
        if today + timedelta(days=min_days_ahead) <= day <= today + timedelta(weeks=weeks):
            dates.add(day)
    return sorted(dates)[:25]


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
            label=tr("W.{0} {1} {2}", raid_date.isocalendar().week, tr(WEEKDAY_LABELS[raid_date.weekday()]),
                     f"{raid_date:%d/%m}"),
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

    today_iso = scheduling_today().isoformat()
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
    reason = discord.utils.escape_markdown((entry.get("reason") or tr("No reason")).strip())
    return f"{name} · {reason}"


def _date_line(raid_date: date, absences: dict) -> str:
    heading = f"**{tr(WEEKDAY_LABELS[raid_date.weekday()])} {raid_date:%d/%m}**"
    players = absences.get(raid_date.isoformat(), {})
    if not players:
        return heading
    entries = sorted(_format_absence_entry(user_id, entry) for user_id, entry in players.items())
    return "\n".join([tr("{0} · {1} absent", heading, len(entries)), *(f"• {entry}" for entry in entries)])


def build_scheduling_embed(guild_id: int | str, panel_id: str) -> discord.Embed:
    panel = get_panel(load_scheduling(guild_id), panel_id) or {}
    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
    team = get_raid_teams(int(guild_id)).get(team_id, {})
    team_name = team.get("name", tr("Default Raid Team"))
    embed = discord.Embed(
        title=tr("Raid Scheduling · {0}", team_name),
        description=(
            tr("Click **Absent**, choose a raid, and select the dates you will miss. "
            "Click **Confirm Dates**, enter a reason, and submit.")
        ),
        color=discord.Color.purple(),
    )

    for raid_type, (name, _) in RAID_TYPES.items():
        dates = get_raid_dates_ahead(guild_id, raid_type, team_id=team_id)
        absences = get_panel_absences(panel, raid_type)
        lines = [_date_line(raid_date, absences) for raid_date in dates]
        embed.add_field(name=name, value="\n".join(lines) or tr("No raid days configured."), inline=False)

    legacy = get_panel_absences(panel, None)
    today = scheduling_today()
    legacy_dates = sorted(date.fromisoformat(value) for value in legacy if value >= today.isoformat())
    if legacy_dates:
        embed.add_field(
            name=tr("Existing absences for all raids"),
            value="\n".join(_date_line(raid_date, legacy) for raid_date in legacy_dates),
            inline=False,
        )

    fit_raid_embed_fields(embed)
    return embed


def build_scheduling_overview(guild_id: int, channel_id: int) -> discord.Embed:
    teams = scheduling_teams_for_channel(guild_id, channel_id)
    if len(teams) <= 1:
        team_id = next(iter(teams), DEFAULT_RAID_TEAM_ID)
        return build_scheduling_embed(guild_id, scheduling_panel_id(guild_id, team_id))
    data = load_scheduling(guild_id)
    embed = discord.Embed(
        title=tr("Raid Scheduling"),
        description=tr("Use **Absent** to report an absence for one of your raid teams."),
        color=discord.Color.purple(),
    )
    for team_id, team in list(teams.items())[:25]:
        panel = get_panel(data, scheduling_panel_id(guild_id, team_id)) or {}
        blocks = []
        upcoming = 0
        for raid_type, (name, _) in RAID_TYPES.items():
            dates = get_raid_dates_ahead(guild_id, raid_type, team_id=team_id)
            upcoming += len(dates)
            absences = get_panel_absences(panel, raid_type)
            lines = [_date_line(day, absences) for day in dates if absences.get(day.isoformat())]
            if lines:
                blocks.append(f"**{name}**\n" + "\n".join(lines))
        legacy = get_panel_absences(panel, None)
        legacy_dates = sorted(day for day in legacy if day >= scheduling_today().isoformat())
        if legacy_dates:
            blocks.append(tr("**All raids**\n") + "\n".join(_date_line(date.fromisoformat(day), legacy) for day in legacy_dates))
        value = "\n\n".join(blocks) or (tr("No absences reported.") if upcoming else tr("No raid dates configured."))
        embed.add_field(name=team["name"], value=value, inline=len(value) <= 280)
    fit_raid_embed_fields(embed)
    return embed


async def refresh_scheduling_message(client, guild_id: int | str, panel_id: str) -> tuple[bool, str]:
    from views.scheduling.scheduling_message_view import SchedulingMessageView

    activate_language(guild_id)
    data = load_scheduling(guild_id)
    panel = get_panel(data, panel_id)
    if not panel:
        return False, tr("Scheduling panel not found.")
    team_id = panel.get("raid_team_id", DEFAULT_RAID_TEAM_ID)
    if is_raid_team_archived(guild_id, team_id):
        return False, tr("This raid team has been removed.")

    clear_old_absences(guild_id, panel_id)
    channel_id = panel.get("channel_id")
    shared = channel_id and get_team_scheduling_channel_id(int(guild_id), DEFAULT_RAID_TEAM_ID) == int(channel_id)
    public_panel_id = scheduling_panel_id(guild_id) if shared else panel_id
    public_panel = get_panel(data, public_panel_id) or {}
    message_id = public_panel.get("message_id")
    if not channel_id or not message_id:
        return False, tr("Scheduling message missing channel or message id.")

    try:
        channel = client.get_channel(int(channel_id)) or await client.fetch_channel(int(channel_id))
        message = await channel.fetch_message(int(message_id))
        if is_raid_team_archived(guild_id, team_id):
            return False, tr("This raid team has been removed.")
        await message.edit(
            content=None,
            embed=build_scheduling_overview(int(guild_id), int(channel_id)) if shared else build_scheduling_embed(guild_id, panel_id),
            view=SchedulingMessageView(public_panel_id),
        )
    except discord.HTTPException:
        return False, tr("Could not refresh the scheduling message.")

    return True, tr("Scheduling updated.")
