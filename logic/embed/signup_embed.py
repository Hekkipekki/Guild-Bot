import discord
from datetime import datetime
from zoneinfo import ZoneInfo
from constants.raid_types import display_raid_title, raid_type_label
from logic.embed.raid_embed_limits import fit_raid_embed_fields

from logic.embed.signup_themes.classic import build_classic_signup_embed
from logic.embed.signup_themes.compact import build_compact_signup_embed
from logic.embed.signup_themes.split_by_class import build_split_by_class_signup_embed
from logic.player_specializations import normalize_player_spec
from utils.localization import tr
from services.comp.comp_description import automatic_signup_description, is_generated_signup_description


DEFAULT_SIGNUP_THEME = "classic"


def get_signup_theme(signup: dict) -> str:
    return (
        signup.get("signup_theme")
        or signup.get("theme")
        or DEFAULT_SIGNUP_THEME
    )


def build_signup_embed(title: str, description: str, signup: dict) -> discord.Embed:
    users = signup.get("users", {})
    signup = {**signup, "users": {user_id: normalize_player_spec(entry) for user_id, entry in users.items()}}
    theme = get_signup_theme(signup)
    raid_label = raid_type_label(signup.get("raid_type"))
    team_name = signup.get("raid_team_name")
    if signup.get("raid_team_id") == "open":
        team_name = tr("Open signup")
    elif signup.get("raid_team_id") == "default" and team_name in {"Default Raid Team", "Standardlag"}:
        team_name = tr("Default Raid Team")
    if signup.get("leader") in {"Raid Leader", "Raidledare"}:
        signup = {**signup, "leader": tr("Raid Leader")}
    if raid_label and is_generated_signup_description(description or ""):
        start = signup.get("start_ts")
        clock = datetime.fromtimestamp(start, ZoneInfo("Europe/Stockholm")).strftime("%H:%M") if start else None
        group = discord.utils.escape_markdown(team_name) if team_name and signup.get("raid_team_id") != "open" else None
        description = automatic_signup_description(display_raid_title(raid_label, signup.get("raid_type")), group, clock)
    details = []
    if raid_label and not title.startswith(raid_label):
        details.append(f"**{raid_label}**")
    if team_name:
        details.append(tr("Raid team: **{0}**", discord.utils.escape_markdown(team_name)))
    if details:
        description = "\n".join(details) + (f"\n\n{description}" if description else "")
    title = display_raid_title(title, signup.get("raid_type"))

    if raid_label:
        embed = build_classic_signup_embed(title, description, signup)
    elif theme == "compact":
        embed = build_compact_signup_embed(title, description, signup)
    elif theme == "split_by_class":
        embed = build_split_by_class_signup_embed(title, description, signup)
    else:
        embed = build_classic_signup_embed(title, description, signup)

    if raid_label or details or theme == "classic":
        fit_raid_embed_fields(embed)
    return embed
