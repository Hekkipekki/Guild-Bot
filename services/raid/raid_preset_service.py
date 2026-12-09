from constants.raid_types import RAID_TYPES, raid_type_label
from services.guild.raid_team_service import OPEN_RAID_TEAM_ID
from services.guild.guild_settings_service import (
    get_default_leader,
    get_default_description,
)
from services.signup.signup_preset_service import build_signup_payload
from services.signup.signup_template_service import build_fake_users
from utils.time_helpers import next_weekday
from utils.localization import tr


def _get_defaults(guild_id: int) -> tuple[str, str]:
    leader = get_default_leader(guild_id) or tr("Raid Leader")
    description = get_default_description(guild_id) or tr("Raid signup")
    return leader, description


def build_wednesday_signup(guild_id: int, channel_id: int) -> dict:
    leader, description = _get_defaults(guild_id)
    return build_signup_payload(
        guild_id=guild_id,
        title="HC Progression - Wednesday",
        description=description,
        leader=leader,
        start_ts=next_weekday(2, 19, 30),
        channel_id=channel_id,
    )


def build_sunday_signup(guild_id: int, channel_id: int) -> dict:
    leader, description = _get_defaults(guild_id)
    return build_signup_payload(
        guild_id=guild_id,
        title="HC Progression - Sunday",
        description=description,
        leader=leader,
        start_ts=next_weekday(6, 19, 30),
        channel_id=channel_id,
    )


def build_template_signup(guild_id: int, channel_id: int, raid_type: str = "barrow_deeps") -> dict:
    leader, _ = _get_defaults(guild_id)
    _, size = RAID_TYPES[raid_type]
    signup = build_signup_payload(
        guild_id=guild_id,
        title=tr("{0} — Test Signup", raid_type_label(raid_type)),
        description=tr("Test raid with a fictional roster. You can try the signup and comp controls here."),
        leader=leader,
        start_ts=next_weekday(2, 19, 30),
        channel_id=channel_id,
        users=build_fake_users(size),
        raid_type=raid_type,
        raid_team_id=OPEN_RAID_TEAM_ID,
    )
    signup.update(reminders_disabled=True, reminders_disabled_reason="test_signup")
    return signup
