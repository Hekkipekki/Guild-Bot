from services.guild.guild_settings_service import (
    get_expected_players,
    get_signup_theme,
)
from services.guild.raid_team_service import get_signup_raid_team
from utils.localization import tr


def build_signup_payload(
    *,
    guild_id: int,
    title: str,
    description: str,
    leader: str,
    start_ts: int,
    channel_id: int,
    users: dict | None = None,
    raid_type: str | None = None,
    raid_team_id: str | None = None,
) -> dict:
    if raid_team_id is None:
        expected_players = get_expected_players(guild_id)
        team_metadata = {}
    else:
        team = get_signup_raid_team(guild_id, raid_team_id)
        if team is None:
            raise ValueError(tr("That raid team is no longer available. Select another team."))
        expected_players = list(team["member_ids"])
        team_metadata = {"raid_team_id": raid_team_id, "raid_team_name": team["name"]}

    signup = {
        "title": title.strip(),
        "description": description.strip(),
        "leader": leader.strip(),
        "start_ts": start_ts,
        "channel_id": channel_id,
        "guild_id": guild_id,
        "signup_theme": get_signup_theme(guild_id),
        "users": dict(users) if users else {},
        "expected_players": expected_players,
        **team_metadata,
        "missing_signup_reminders_sent": {
            "2880": False,
            "1440": False,
        },
        "signed_player_reminders_sent": {
            "60": False,
        },
        "missing_reminder_message_id": None,
        "signed_reminder_message_id": None,
    }
    if raid_type is not None:
        signup["raid_type"] = raid_type
    return signup
