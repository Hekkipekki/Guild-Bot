from constants.raid_types import RAID_TYPES
from data.guild_settings_store import (
    get_guild_settings,
    update_guild_settings,
    ensure_guild_settings,
)
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID


VALID_SIGNUP_THEMES = {
    "classic": "Classic",
    "compact": "Compact",
    "split_by_class": "Split by Class",
}

def _get_list_setting(guild_id: int, key: str) -> list[str]:
    settings = ensure_guild_settings(guild_id)
    return [str(x) for x in settings.get(key, [])]


def _add_list_value(guild_id: int, key: str, value: int | str) -> bool:
    current = _get_list_setting(guild_id, key)
    value_str = str(value)

    if value_str in current:
        return False

    current.append(value_str)
    update_guild_settings(guild_id, {key: current})
    return True


def _remove_list_value(guild_id: int, key: str, value: int | str) -> bool:
    current = _get_list_setting(guild_id, key)
    value_str = str(value)

    if value_str not in current:
        return False

    current.remove(value_str)
    update_guild_settings(guild_id, {key: current})
    return True


def get_guild_name(guild_id: int) -> str:
    settings = ensure_guild_settings(guild_id)
    return str(settings.get("guild_name", "") or "")


def set_guild_name(guild_id: int, guild_name: str) -> None:
    update_guild_settings(guild_id, {}, guild_name=guild_name.strip())


def sync_guild_identity(guild_id: int, guild_name: str) -> None:
    ensure_guild_settings(guild_id, guild_name=guild_name.strip())


def get_raid_control_users(guild_id: int) -> list[str]:
    return _get_list_setting(guild_id, "raid_control_user_ids")


def add_raid_control_user(guild_id: int, user_id: int) -> bool:
    return _add_list_value(guild_id, "raid_control_user_ids", user_id)


def remove_raid_control_user(guild_id: int, user_id: int) -> bool:
    return _remove_list_value(guild_id, "raid_control_user_ids", user_id)


def get_expected_players(guild_id: int) -> list[str]:
    return _get_list_setting(guild_id, "expected_players")


def add_expected_player(guild_id: int, user_id: int) -> bool:
    return _add_list_value(guild_id, "expected_players", user_id)


def remove_expected_player(guild_id: int, user_id: int) -> bool:
    return _remove_list_value(guild_id, "expected_players", user_id)


def get_default_leader(guild_id: int) -> str:
    settings = ensure_guild_settings(guild_id)
    return str(settings.get("default_leader", "") or "")


def set_default_leader(guild_id: int, leader: str) -> None:
    update_guild_settings(guild_id, {"default_leader": leader.strip()})


def get_default_description(guild_id: int) -> str:
    settings = ensure_guild_settings(guild_id)
    return str(settings.get("default_description", "") or "")


def set_default_description(guild_id: int, description: str) -> None:
    update_guild_settings(guild_id, {"default_description": description.strip()})


def get_signup_theme(guild_id: int) -> str:
    settings = ensure_guild_settings(guild_id)
    theme = str(settings.get("signup_theme", "classic") or "classic")

    if theme not in VALID_SIGNUP_THEMES:
        return "classic"

    return theme


def _normalize_weekdays(values: object) -> list[int]:
    if not isinstance(values, list):
        return []

    result: list[int] = []
    for value in values:
        try:
            weekday = int(value)
        except (TypeError, ValueError):
            continue
        if 0 <= weekday <= 6 and weekday not in result:
            result.append(weekday)

    return sorted(result)


def _raid_weekdays_by_type(settings: dict) -> dict[str, list[int]]:
    saved = settings.get("raid_weekdays_by_type")
    if not isinstance(saved, dict):
        saved = {}
    return {raid_type: _normalize_weekdays(saved.get(raid_type)) for raid_type in RAID_TYPES}


def _team_schedule(settings: dict, team_id: str) -> dict:
    schedules = settings.get("team_schedules") or {}
    return schedules.get(team_id, {})


def get_raid_weekdays_by_type(
    guild_id: int | str, team_id: str = DEFAULT_RAID_TEAM_ID,
) -> dict[str, list[int]]:
    settings = get_guild_settings(guild_id)
    if team_id == DEFAULT_RAID_TEAM_ID:
        return _raid_weekdays_by_type(settings)
    return _raid_weekdays_by_type(_team_schedule(settings, team_id))


def _update_team_schedule(guild_id: int, team_id: str, **updates) -> None:
    settings = get_guild_settings(guild_id)
    schedules = dict(settings.get("team_schedules") or {})
    schedules[team_id] = {**_team_schedule(settings, team_id), **updates}
    update_guild_settings(guild_id, {"team_schedules": schedules})


def set_raid_weekdays(
    guild_id: int, raid_type: str, weekdays: list[int], team_id: str = DEFAULT_RAID_TEAM_ID,
) -> bool:
    if raid_type not in RAID_TYPES:
        return False
    by_type = get_raid_weekdays_by_type(guild_id, team_id)
    by_type[raid_type] = _normalize_weekdays(weekdays)
    if team_id == DEFAULT_RAID_TEAM_ID:
        update_guild_settings(guild_id, {"raid_weekdays_by_type": by_type})
    else:
        _update_team_schedule(guild_id, team_id, raid_weekdays_by_type=by_type)
    return True


def get_guild_defaults(guild_id: int) -> dict:
    settings = ensure_guild_settings(guild_id)

    return {
        "guild_name": str(settings.get("guild_name", "") or ""),
        "raid_control_user_ids": [str(x) for x in settings.get("raid_control_user_ids", [])],
        "expected_players": [str(x) for x in settings.get("expected_players", [])],
        "default_leader": str(settings.get("default_leader", "") or ""),
        "default_description": str(settings.get("default_description", "") or ""),
        "scheduling_channel_id": settings.get("scheduling_channel_id"),
        "raid_weekdays_by_type": _raid_weekdays_by_type(settings),
    }


def get_scheduling_channel_id(guild_id: int) -> int | None:
    settings = ensure_guild_settings(guild_id)
    value = settings.get("scheduling_channel_id")

    if value in (None, "", 0):
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def set_scheduling_channel_id(guild_id: int, channel_id: int | None) -> None:
    update_guild_settings(guild_id, {"scheduling_channel_id": channel_id})


def get_team_scheduling_channel_override(guild_id: int, team_id: str) -> int | None:
    override = _team_schedule(get_guild_settings(guild_id), team_id).get("channel_id")
    try:
        return int(override) if override else None
    except (TypeError, ValueError):
        return None


def get_team_scheduling_channel_id(guild_id: int, team_id: str) -> int | None:
    return get_team_scheduling_channel_override(guild_id, team_id) or get_scheduling_channel_id(guild_id)


def set_team_scheduling_channel_id(guild_id: int, team_id: str, channel_id: int | None) -> None:
    _update_team_schedule(guild_id, team_id, channel_id=channel_id)


def get_scheduling_message_id(guild_id: int) -> int | None:
    settings = ensure_guild_settings(guild_id)
    value = settings.get("scheduling_message_id")

    if value in (None, "", 0):
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def set_scheduling_message_id(guild_id: int, message_id: int | None) -> None:
    update_guild_settings(guild_id, {"scheduling_message_id": message_id})
