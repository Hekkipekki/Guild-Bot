from __future__ import annotations

from typing import Any
from data.guild_data import ensure_guild_files, get_guild_file, read_json, write_json
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, OPEN_RAID_TEAM_ID

DATA_FILE_NAME = "scheduling.json"


def scheduling_panel_id(guild_id: int | str, team_id: str | None = None) -> str:
    if not team_id or team_id in (DEFAULT_RAID_TEAM_ID, OPEN_RAID_TEAM_ID):
        return str(guild_id)
    return f"{guild_id}:{team_id}"


def _path(guild_id: int | str):
    ensure_guild_files(guild_id)
    return get_guild_file(guild_id, DATA_FILE_NAME)


def load_scheduling(guild_id: int | str) -> dict[str, Any]:
    data = read_json(_path(guild_id), {})
    return data if isinstance(data, dict) else {}


def save_scheduling(guild_id: int | str, data: dict[str, Any]) -> None:
    write_json(_path(guild_id), data, indent=2)


def get_panel(data: dict[str, Any], panel_id: str) -> dict[str, Any] | None:
    return data.get("panels", {}).get(str(panel_id))


def get_panel_absences(panel: dict, raid_type: str | None) -> dict:
    if raid_type is None:
        absences = panel.get("absences")
    else:
        by_type = panel.get("raid_absences")
        absences = by_type.get(raid_type) if isinstance(by_type, dict) else None
    return absences if isinstance(absences, dict) else {}


def get_absent_players(panel: dict, date_iso: str, raid_type: str | None) -> dict:
    legacy = get_panel_absences(panel, None).get(date_iso)
    if not isinstance(legacy, dict):
        legacy = {}
    if raid_type is None:
        return legacy
    scoped = get_panel_absences(panel, raid_type).get(date_iso)
    return {**legacy, **scoped} if isinstance(scoped, dict) else legacy
