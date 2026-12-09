import discord
import config

from logic.roster_builder import rebuild_roster
from logic.unassigned import get_unassigned_players
from logic.embed.player_formatting import format_player_line, format_unassigned_player
from logic.embed.summary_helpers import (
    get_summary_icons,
    count_signed_melee_and_ranged,
    build_time_fields,
    signup_count_text,
)
from utils.localization import tr


def _class_icon(class_name: str) -> str:
    return config.CLASS_EMOJIS.get(class_name, "")


def _group_signed_by_class(roles: dict) -> dict[str, list[tuple[str, dict]]]:
    grouped = {class_name: [] for class_name in config.CLASSES}

    sorted_users = sorted(
        (player for players in roles.values() for player in players),
        key=lambda item: item[1].get("timestamp", 0),
    )

    for user_id, info in sorted_users:
        class_name = info.get("class")
        if class_name not in grouped:
            continue

        grouped[class_name].append((user_id, info))

    return grouped


def _lines(entries: list[tuple[str, dict]]) -> str:
    if not entries:
        return "-"

    return "\n".join(format_player_line(user_id, info) for user_id, info in entries)


def _status_block(label: str, entries: list[tuple[str, dict]], icon: str) -> str:
    if not entries:
        return ""

    return f"{icon} **{label} ({len(entries)})**\n{_lines(entries)}"


def build_split_by_class_signup_embed(title: str, description: str, signup: dict) -> discord.Embed:
    users = signup.get("users", {})
    roster = rebuild_roster(users, use_legacy_role_limits=not signup.get("raid_type"))
    icons = get_summary_icons()

    leader_text = signup.get("leader", tr("Raid Leader"))
    start_ts = signup.get("start_ts")

    tanks = roster["roles"]["Tank"]
    healers = roster["roles"]["Healer"]
    dps = roster["roles"]["DPS"]

    melee_count, ranged_count = count_signed_melee_and_ranged(users)
    total_signed = len(tanks) + len(healers) + len(dps)

    date_value, time_value, countdown_value = build_time_fields(
        start_ts,
        icons["calendar"],
        icons["countdown"],
    )

    embed = discord.Embed(
        title=title,
        color=discord.Color.purple(),
    )

    role_counts = [
        f"{icons['tank']} {len(tanks)}",
        f"{icons['healer']} {len(healers)}",
        f"{icons['dps']} {len(dps)}",
    ]
    if not signup.get("raid_type"):
        role_counts = [
            f"{count}/{config.ROLE_LIMITS[role]}"
            for count, role in zip(role_counts, ("Tank", tr("Healer"), "DPS"))
        ]

    role_summary = "  ".join(role_counts)
    embed.description = (
        f"{description}\n\n"
        f"🏳️ **Leader:** {leader_text}\n"
        f"{date_value} • {time_value} • {countdown_value}\n\n"
        f"{icons['signups']} **{signup_count_text(signup, total_signed)} signed**  "
        f"{role_summary}  "
        f"⚔️ M {melee_count} / 🏹 R {ranged_count}"
    )

    grouped = _group_signed_by_class(roster["roles"])

    for class_name in config.CLASSES:
        entries = grouped.get(class_name, [])
        if not entries:
            continue

        icon = _class_icon(class_name)
        embed.add_field(
            name=f"{icon} {class_name} ({len(entries)})".strip(),
            value=_lines(entries),
            inline=True,
        )

    status_blocks = [
        _status_block(tr("Late"), roster["late"], icons["late"]),
        _status_block(tr("Tentative"), roster["tentative"], icons["tentative"]),
        _status_block(tr("Bench"), roster["bench"], icons["bench"]),
        _status_block(tr("Absence"), roster["absence"], icons["absence"]),
    ]
    status_blocks = [block for block in status_blocks if block]

    if status_blocks:
        embed.add_field(
            name=tr("Other Statuses"),
            value="\n\n".join(status_blocks),
            inline=False,
        )

    unassigned_players = get_unassigned_players(signup)
    if unassigned_players:
        embed.add_field(
            name=tr("📌 Unassigned ({0})", len(unassigned_players)),
            value=" ".join(format_unassigned_player(user_id) for user_id in unassigned_players),
            inline=False,
        )

    embed.set_footer(text=tr("Signup theme: Split by Class"))
    return embed
