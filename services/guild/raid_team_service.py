from uuid import uuid4

from data.guild_settings_store import get_guild_settings, update_guild_settings
from utils.localization import tr


DEFAULT_RAID_TEAM_ID = "default"
OPEN_RAID_TEAM_ID = "open"
OPEN_RAID_TEAM_NAME = "Open signup"
MAX_TEAM_NAME_LENGTH = 70
MAX_TEAM_DESCRIPTION_LENGTH = 300


def _teams_from_settings(settings: dict) -> dict:
    saved_teams = settings.get("raid_teams") or {}
    default_team = saved_teams.get(DEFAULT_RAID_TEAM_ID, {})
    # Keep one source of truth for the default roster, including old settings.
    default_members = list(dict.fromkeys(str(user_id) for user_id in settings["expected_players"]))
    return {
        DEFAULT_RAID_TEAM_ID: {
            "name": default_team.get("name", tr("Default Raid Team")),
            "member_ids": default_members,
            "leader_id": default_team.get("leader_id"),
            "description": default_team.get("description", ""),
        },
        **{
            team_id: team for team_id, team in saved_teams.items()
            if team_id != DEFAULT_RAID_TEAM_ID and not team.get("archived")
        },
    }


def get_raid_teams(guild_id: int) -> dict:
    return _teams_from_settings(get_guild_settings(guild_id))


def is_raid_team_archived(guild_id: int | str, team_id: str | None) -> bool:
    if team_id in (None, DEFAULT_RAID_TEAM_ID, OPEN_RAID_TEAM_ID):
        return False
    teams = get_guild_settings(guild_id).get("raid_teams") or {}
    return bool(teams.get(team_id, {}).get("archived"))


def archive_raid_team(guild_id: int, team_id: str) -> str:
    if team_id in (DEFAULT_RAID_TEAM_ID, OPEN_RAID_TEAM_ID):
        raise ValueError(tr("The default raid team and Open Signup cannot be removed."))
    settings = get_guild_settings(guild_id)
    teams = dict(settings.get("raid_teams") or {})
    team = teams.get(team_id)
    if not team or team.get("archived"):
        raise ValueError(tr("This raid team is no longer available."))

    teams[team_id] = {**team, "archived": True}
    update_guild_settings(guild_id, {"raid_teams": teams})
    return team["name"]


def get_signup_raid_team(guild_id: int, team_id: str) -> dict | None:
    if team_id == OPEN_RAID_TEAM_ID:
        return {"name": tr(OPEN_RAID_TEAM_NAME), "member_ids": []}
    return get_raid_teams(guild_id).get(team_id)


def raid_team_leader_mention(team: dict | None) -> str | None:
    leader_id = team.get("leader_id") if team else None
    return f"<@{leader_id}>" if leader_id else None


def set_raid_team_leader(guild_id: int, team_id: str, user_id: int | None) -> None:
    settings = get_guild_settings(guild_id)
    if team_id not in _teams_from_settings(settings):
        raise ValueError(tr("This raid team could not be found."))

    saved_teams = dict(settings.get("raid_teams") or {})
    team = dict(saved_teams.get(team_id, {}))
    if user_id is None:
        team.pop("leader_id", None)
    else:
        team["leader_id"] = str(user_id)
    saved_teams[team_id] = team
    update_guild_settings(guild_id, {"raid_teams": saved_teams})


def set_raid_team_description(guild_id: int, team_id: str, description: str) -> None:
    description = description.strip()
    if len(description) > MAX_TEAM_DESCRIPTION_LENGTH:
        raise ValueError(tr("Enter a description of at most {0} characters.", MAX_TEAM_DESCRIPTION_LENGTH))

    settings = get_guild_settings(guild_id)
    if team_id not in _teams_from_settings(settings):
        raise ValueError(tr("This raid team could not be found."))

    saved_teams = dict(settings.get("raid_teams") or {})
    saved_teams[team_id] = {**saved_teams.get(team_id, {}), "description": description}
    update_guild_settings(guild_id, {"raid_teams": saved_teams})


def save_raid_team_name(guild_id: int, name: str, team_id: str | None = None) -> str:
    name = " ".join(name.split())
    if not name or len(name) > MAX_TEAM_NAME_LENGTH:
        raise ValueError(tr("Enter a team name between 1 and {0} characters.", MAX_TEAM_NAME_LENGTH))

    settings = get_guild_settings(guild_id)
    teams = _teams_from_settings(settings)
    if team_id is not None and team_id not in teams:
        raise ValueError(tr("This raid team could not be found."))
    reserved = {OPEN_RAID_TEAM_NAME.casefold(), tr(OPEN_RAID_TEAM_NAME, language="sv").casefold()}
    if name.casefold() in reserved or any(
        team["name"].casefold() == name.casefold() and existing_id != team_id
        for existing_id, team in teams.items()
    ):
        raise ValueError(tr("That team name is already in use."))

    team_id = team_id or uuid4().hex
    saved_teams = dict(settings.get("raid_teams") or {})
    team = dict(saved_teams.get(team_id, {}))
    team.setdefault("member_ids", [])
    team["name"] = name
    if team_id == DEFAULT_RAID_TEAM_ID:
        team.pop("member_ids")
    saved_teams[team_id] = team
    update_guild_settings(guild_id, {"raid_teams": saved_teams})
    return team_id


def update_raid_team_members(
    guild_id: int, team_id: str, member_ids: list[int], *, remove: bool,
) -> int:
    settings = get_guild_settings(guild_id)
    team = _teams_from_settings(settings).get(team_id)
    if team is None:
        raise ValueError(tr("This raid team could not be found."))

    current = team["member_ids"]
    selected = list(dict.fromkeys(str(user_id) for user_id in member_ids))
    if remove:
        removed = set(selected)
        updated = [user_id for user_id in current if user_id not in removed]
    else:
        updated = list(dict.fromkeys([*current, *selected]))

    if updated != current:
        if team_id == DEFAULT_RAID_TEAM_ID:
            update_guild_settings(guild_id, {"expected_players": updated})
        else:
            saved_teams = dict(settings.get("raid_teams") or {})
            saved_teams[team_id] = {**team, "member_ids": updated}
            update_guild_settings(guild_id, {"raid_teams": saved_teams})
    return abs(len(current) - len(updated))
