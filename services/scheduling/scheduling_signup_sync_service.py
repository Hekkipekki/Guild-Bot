from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from data.scheduling_store import get_absent_players, get_panel, load_scheduling, scheduling_panel_id
from services.guild.raid_team_service import OPEN_RAID_TEAM_ID


SWEDEN_TZ = ZoneInfo("Europe/Stockholm")


def _get_signup_raid_date(signup: dict) -> str | None:
    start_ts = signup.get("start_ts")

    if not isinstance(start_ts, int):
        return None

    return datetime.fromtimestamp(start_ts, tz=SWEDEN_TZ).date().isoformat()


def get_scheduled_absences_for_date(
    guild_id: int | str,
    date_iso: str,
    raid_type: str | None = None,
    team_id: str | None = None,
) -> dict[str, dict]:
    data = load_scheduling(guild_id)
    panel = get_panel(data, scheduling_panel_id(guild_id, team_id))

    if not panel:
        return {}

    return get_absent_players(panel, date_iso, raid_type)


def _get_scheduled_absence_note(absence: dict) -> str:
    return (absence.get("reason") or "Scheduled absence").strip()


def _apply_absence_to_signup_entry(entry: dict, absence: dict) -> None:
    entry["status"] = "absence"
    entry["note"] = _get_scheduled_absence_note(absence)
    entry["timestamp"] = time.time()
    entry["source"] = "scheduling"

    if absence.get("name") and not entry.get("display_name"):
        entry["display_name"] = absence["name"]

    entry.setdefault("display_name", absence.get("name") or "")
    entry.setdefault("name", "")
    entry.setdefault("class", "")
    entry.setdefault("spec", "Unknown")
    entry.setdefault("role", "DPS")


def _build_signup_absence_entry(absence: dict) -> dict:
    entry: dict = {}
    _apply_absence_to_signup_entry(entry, absence)
    return entry


def apply_scheduled_absences_to_signup(signup: dict) -> int:
    guild_id = signup.get("guild_id")
    if guild_id in (None, "", 0) or signup.get("raid_team_id") == OPEN_RAID_TEAM_ID:
        return 0

    raid_date = _get_signup_raid_date(signup)
    if not raid_date:
        return 0

    scheduled_absences = get_scheduled_absences_for_date(
        guild_id,
        raid_date,
        signup.get("raid_type"),
        signup.get("raid_team_id"),
    )

    if not scheduled_absences:
        return 0

    users = signup.setdefault("users", {})
    expected_players = {str(user_id) for user_id in signup.get("expected_players", [])}
    linked_team = bool(signup.get("raid_team_id"))
    applied = 0

    for user_id, absence in scheduled_absences.items():
        user_id = str(user_id)
        if linked_team and user_id not in expected_players and user_id not in users:
            continue

        if user_id in users:
            _apply_absence_to_signup_entry(users[user_id], absence)
        else:
            users[user_id] = _build_signup_absence_entry(absence)

        applied += 1

    return applied
