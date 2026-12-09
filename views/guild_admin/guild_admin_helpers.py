import discord

from constants.raid_types import RAID_TYPES
from logic.embed.raid_embed_limits import fit_raid_embed_fields

from services.guild.guild_settings_service import get_guild_defaults
from services.guild.raid_team_service import get_raid_teams
from utils.embed_theme import build_panel_embed
from utils.localization import LANGUAGE_NAMES, guild_language, tr


WEEKDAY_LABELS = {
    0: "Monday",
    1: "Tuesday",
    2: "Wednesday",
    3: "Thursday",
    4: "Friday",
    5: "Saturday",
    6: "Sunday",
}


def build_guild_config_embed(guild: discord.Guild) -> discord.Embed:
    settings = get_guild_defaults(guild.id)

    raid_admins = settings.get("raid_control_user_ids", [])
    raid_teams = get_raid_teams(guild.id)
    scheduling_channel_id = settings.get("scheduling_channel_id")
    raid_weekdays = settings.get("raid_weekdays_by_type", {})

    raid_admin_text = (
        "\n".join(f"• <@{user_id}>" for user_id in raid_admins)
        if raid_admins
        else "-"
    )

    team_lines = [
        f"• {discord.utils.escape_markdown(team['name'])} ({len(team['member_ids'])})"
        for team in list(raid_teams.values())[:10]
    ]
    if len(raid_teams) > 10:
        team_lines.append(tr("+ {0} more", len(raid_teams) - 10))

    scheduling_channel_text = (
        f"<#{scheduling_channel_id}>" if scheduling_channel_id else "-"
    )
    raid_days_text = []
    for raid_type, (name, _) in RAID_TYPES.items():
        days = ", ".join(tr(WEEKDAY_LABELS[day]) for day in raid_weekdays.get(raid_type, []))
        raid_days_text.append(f"**{name}** · {days or tr('No days configured')}")

    embed = build_panel_embed(
        title=tr("Setup — {0}", guild.name),
        description=tr("Configure this server's raid bot setup."),
    )

    embed.add_field(
        name=tr("Admins"),
        value=raid_admin_text,
        inline=False,
    )
    embed.add_field(name=tr("Raid Teams"), value="\n".join(team_lines), inline=False)
    embed.add_field(name=tr("Language"), value=LANGUAGE_NAMES[guild_language(guild.id)], inline=False)
    embed.add_field(
        name=tr("Scheduling"),
        value="\n".join([tr("Shared channel · {0}", scheduling_channel_text), tr("**Default team weekdays**"), *raid_days_text]),
        inline=False,
    )

    fit_raid_embed_fields(embed)
    return embed
