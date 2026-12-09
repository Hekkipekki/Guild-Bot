from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from data.scheduling_store import get_absent_players, get_panel, load_scheduling, scheduling_panel_id
from data.signup_store import load_signups, save_signups
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, OPEN_RAID_TEAM_ID, get_raid_teams
from services.signup.signup_refresh_service import refresh_signup_message_by_id
from utils.localization import tr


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
    return (absence.get("reason") or tr("Scheduled absence")).strip()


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


def apply_scheduled_absences_to_signup(signup: dict, *, user_id: str | None = None) -> int:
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

    users = signup.setdefault("users", {})
    expected_players = {str(user_id) for user_id in signup.get("expected_players", [])}
    team_id = signup.get("raid_team_id")
    if team_id and not expected_players:
        expected_players = set(get_raid_teams(int(guild_id)).get(team_id, {}).get("member_ids", []))
    selected = [str(user_id)] if user_id is not None else set(scheduled_absences) | {
        key for key, entry in users.items() if entry.get("source") == "scheduling"
    }
    applied = 0
    for key in selected:
        entry = users.get(key)
        absence = scheduled_absences.get(key)
        if not absence:
            if entry is None or entry.get("source") != "scheduling":
                continue
            previous = entry.pop("before_scheduling", None)
            entry.pop("source", None)
            if previous is None and not entry.get("class"):
                users.pop(key)
            else:
                for field in ("status", "note", "timestamp"):
                    entry.pop(field, None)
                entry.update(previous or {})
            applied += 1
            continue
        if team_id and key not in expected_players and entry is None:
            continue
        if entry is not None and entry.get("source") == "scheduling":
            if entry.get("status") == "absence" and entry.get("note") == _get_scheduled_absence_note(absence):
                continue
        elif entry is not None:
            entry["before_scheduling"] = {
                field: entry[field] for field in ("status", "note", "timestamp") if field in entry
            }
        if entry is None:
            users[key] = _build_signup_absence_entry(absence)
        else:
            _apply_absence_to_signup_entry(entry, absence)
        applied += 1

    return applied


async def sync_member_scheduling(client, guild_id: int, team_id: str, user_id: int) -> int:
    signups = load_signups(guild_id)
    updated = []
    now = time.time()
    for raid_id, signup in signups.items():
        if (signup.get("raid_team_id") or DEFAULT_RAID_TEAM_ID) != team_id:
            continue
        start = signup.get("start_ts")
        if not isinstance(start, int) or start <= now:
            continue
        if apply_scheduled_absences_to_signup(signup, user_id=str(user_id)):
            updated.append((raid_id, signup.get("channel_id")))
    if updated:
        save_signups(signups, guild_id)
    for raid_id, channel_id in updated:
        if not channel_id:
            continue
        try:
            channel = client.get_channel(int(channel_id)) or await client.fetch_channel(int(channel_id))
            await refresh_signup_message_by_id(channel, int(raid_id))
        except (discord.HTTPException, TypeError, ValueError):
            continue
    return len(updated)
