from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from constants.raid_types import RAID_TYPES, display_raid_title, raid_type_label
from services.comp.comp_description import automatic_signup_description

from services.guild.guild_settings_service import (
    get_default_leader,
    get_default_description,
)
from services.guild.raid_team_service import (
    DEFAULT_RAID_TEAM_ID,
    OPEN_RAID_TEAM_ID,
    get_signup_raid_team,
    raid_team_leader_mention,
)
from services.scheduling.scheduling_signup_sync_service import (
    apply_scheduled_absences_to_signup,
)
from services.signup.signup_preset_service import build_signup_payload
from utils.localization import tr


SWEDEN_TZ = ZoneInfo("Europe/Stockholm")
MAX_TITLE_LENGTH = 100


def default_raid_leader(guild_id: int, team: dict | None) -> str:
    return raid_team_leader_mention(team) or get_default_leader(guild_id) or tr("Raid Leader")


def raid_title_suffix(raid_type: str | None, title: str) -> str:
    base = raid_type_label(raid_type)
    title = title.strip()
    if title in ("", "New Raid Signup", base, RAID_TYPES.get(raid_type, (None,))[0]):
        return ""
    return title.removeprefix(f"{base} — ")


def raid_title(raid_data: dict) -> str:
    raid_type = raid_data.get("raid_type")
    base = raid_type_label(raid_type)
    if base is None:
        return tr("New Raid Signup")
    suffix = raid_title_suffix(raid_type, raid_data.get("title") or "")
    return (f"{base} — {suffix}" if suffix else base)[:MAX_TITLE_LENGTH].rstrip()


@dataclass
class RaidDraft:
    guild_id: int
    origin_channel_id: int
    data: dict = field(default_factory=dict)
    template_name: str | None = None
    applied_team_id: str | None = field(default=None, init=False)
    posting: bool = field(default=False, init=False)
    posted: bool = field(default=False, init=False)

    def select_raid(self, raid_type: str) -> None:
        previous = self.data.get("raid_type")
        if previous in RAID_TYPES and previous != raid_type:
            self.data.pop("title", None)
        self.data["raid_type"] = raid_type
        self.data["title"] = raid_title(self.data)

    def select_team(self, team_id: str) -> bool:
        team = get_signup_raid_team(self.guild_id, team_id)
        if team is None:
            return False
        if self.applied_team_id != team_id:
            same_template_team = self.template_name and (
                self.data.get("raid_team_id") or DEFAULT_RAID_TEAM_ID
            ) == team_id and self.applied_team_id is None
            if not (same_template_team and self.data.get("description") not in (None, "", "Raid signup")):
                description = team.get("description") or get_default_description(self.guild_id)
                if description:
                    self.data["description"] = description
                else:
                    self.data.pop("description", None)
            self.data["leader"] = default_raid_leader(self.guild_id, team)
            self.applied_team_id = team_id
        self.data["raid_team_id"] = team_id
        return True


def recurring_text(raid_data: dict) -> str:
    is_recurring = bool(raid_data.get("is_recurring", False))
    interval = raid_data.get("recurring_interval_days")

    if not is_recurring:
        return tr("No")

    if interval:
        return tr("Every day") if interval == 1 else tr("Every {0} days", interval)

    return tr("Yes")


def raid_description(raid_data: dict, team: dict | None) -> str:
    if "description" in raid_data:
        return raid_data["description"] or ""
    raid_type = raid_data.get("raid_type")
    raid = display_raid_title(raid_type_label(raid_type) or tr("the raid"), raid_type)
    team_name = (discord.utils.escape_markdown(team["name"])
                 if team and raid_data.get("raid_team_id") != OPEN_RAID_TEAM_ID else None)
    return automatic_signup_description(raid, team_name, raid_data.get("time"))


def build_preview_embed(guild: discord.Guild, raid_data: dict) -> discord.Embed:
    title = display_raid_title(raid_title(raid_data), raid_data.get("raid_type"))
    leader = raid_data.get("leader", "") or "-"
    date_str = raid_data.get("date", "-")
    time_str = raid_data.get("time", "-")
    channel_id = raid_data.get("channel_id")
    team_id = raid_data.get("raid_team_id") or DEFAULT_RAID_TEAM_ID
    team = get_signup_raid_team(guild.id, team_id)

    channel_text = f"<#{channel_id}>" if channel_id else "-"

    embed = discord.Embed(
        title=tr("Raid Builder — {0}", guild.name),
        description=tr("Review the signup before posting."),
        color=discord.Color.purple(),
    )
    embed.add_field(name=tr("Title"), value=title, inline=False)
    embed.add_field(name=tr("Description"), value=raid_description(raid_data, team) or "—", inline=False)
    embed.add_field(
        name=tr("Raid Team"),
        value=discord.utils.escape_markdown(team["name"]) if team else tr("Select a raid team"),
        inline=False,
    )
    embed.add_field(name=tr("Leader"), value=leader, inline=False)
    embed.add_field(name=tr("Date"), value=date_str, inline=True)
    embed.add_field(name=tr("Time"), value=time_str, inline=True)
    embed.add_field(name=tr("Channel"), value=channel_text, inline=True)
    embed.add_field(name=tr("Recurring"), value=recurring_text(raid_data), inline=False)
    embed.set_footer(text=tr("Use the buttons below to edit and post the raid."))

    return embed


def build_signup_from_raid_data(
    guild_id: int,
    raid_data: dict,
) -> tuple[bool, dict | None, str | None]:
    raid_type = raid_data.get("raid_type")
    if raid_type not in RAID_TYPES:
        return False, None, tr("Select a raid before posting.")

    date_str = (raid_data.get("date") or "").strip()
    time_str = (raid_data.get("time") or "").strip()

    try:
        year, month, day = [int(x) for x in date_str.split("-")]
    except ValueError:
        return False, None, tr("Date must be in YYYY-MM-DD format.")

    try:
        hour, minute = [int(x) for x in time_str.split(":")]
    except ValueError:
        return False, None, tr("Time must be in HH:MM format.")

    try:
        dt = datetime(year, month, day, hour, minute, tzinfo=SWEDEN_TZ)
    except ValueError as e:
        return False, None, tr("Invalid date/time: {0}", e)

    start_ts = int(dt.timestamp())
    team_id = raid_data.get("raid_team_id") or DEFAULT_RAID_TEAM_ID
    team = get_signup_raid_team(guild_id, team_id) if "description" not in raid_data else None

    try:
        signup = build_signup_payload(
            guild_id=guild_id,
            title=raid_title(raid_data),
            description=raid_description(raid_data, team),
            leader=raid_data.get("leader", ""),
            start_ts=start_ts,
            channel_id=raid_data.get("channel_id"),
            raid_type=raid_type,
            raid_team_id=team_id,
        )
    except ValueError as error:
        return False, None, str(error)

    signup["is_recurring"] = bool(raid_data.get("is_recurring", False))
    signup["recurring_interval_days"] = raid_data.get("recurring_interval_days")
    signup["recurring_created_next"] = False

    # Scheduling absences are date-based and must be applied to every newly
    # posted raid, not only to raids created later by the recurring lifecycle.
    apply_scheduled_absences_to_signup(signup)

    return True, signup, None
