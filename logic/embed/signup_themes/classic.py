from itertools import zip_longest

import discord

from logic.embed.player_formatting import format_player_line, format_unassigned_player
from logic.embed.raid_embed_limits import field_chunks
from logic.embed.summary_helpers import build_time_fields, get_summary_icons, signup_count_text
from logic.player_specializations import spec_roles
from logic.roster_builder import rebuild_roster
from logic.unassigned import get_unassigned_players


BLANK = "\u200b"


def _player_lines(players: list) -> str:
    return "\n".join(format_player_line(user_id, info) for user_id, info in players) or "—"


def _dps_role(player: dict) -> str:
    role = player.get("role")
    if role in ("Melee", "Ranged"):
        return role
    roles = spec_roles(player.get("class"), player.get("spec"))
    if roles == ("Melee",) or roles == ("Ranged",):
        return roles[0]
    return "Other DPS"


def _add_roster_columns(embed: discord.Embed, roles: dict, icons: dict) -> None:
    tanks = roles["Tank"]
    healers = roles["Healer"]
    dps = {"Melee": [], "Ranged": [], "Other DPS": []}
    for player in roles["DPS"]:
        dps[_dps_role(player[1])].append(player)

    tank_and_healer = (
        f"{_player_lines(tanks)}\n\n"
        f"**{icons['healer']} __Healer__ ({len(healers)})**\n{_player_lines(healers)}"
    )
    columns = (
        (f"{icons['tank']} __Tank__ ({len(tanks)})", tank_and_healer),
        (f"{icons['melee']} __Melee__ ({len(dps['Melee'])})", _player_lines(dps["Melee"])),
        (f"{icons['ranged']} __Ranged__ ({len(dps['Ranged'])})", _player_lines(dps["Ranged"])),
    )
    names = [name for name, _ in columns]
    chunks = [field_chunks(value) for _, value in columns]
    for index, row in enumerate(zip_longest(*chunks, fillvalue=BLANK)):
        for name, value in zip(names, row):
            embed.add_field(name=name if index == 0 else BLANK, value=value, inline=True)

    other = dps["Other DPS"]
    if other:
        embed.add_field(name=f"{icons['dps']} Other DPS ({len(other)})", value=_player_lines(other), inline=False)


def _status_lines(players: list) -> str:
    rows = []
    current = ""
    for user_id, info in players:
        player = format_player_line(user_id, info)
        if current and len(current) + len(player) + 3 > 1000:
            rows.append(current)
            current = ""
        current = f"{current} · {player}" if current else player
    rows.append(current)
    return "\n".join(rows)


def build_classic_signup_embed(title: str, description: str, signup: dict) -> discord.Embed:
    roster = rebuild_roster(signup.get("users", {}), use_legacy_role_limits=not signup.get("raid_type"))
    roles = roster["roles"]
    total_signed = sum(map(len, roles.values()))
    icons = get_summary_icons()
    embed = discord.Embed(title=title, description=description, color=discord.Color.purple())
    embed.add_field(name="Leader", value=signup.get("leader") or "—", inline=True)
    embed.add_field(
        name="Signups", value=f"{icons['signups']} {signup_count_text(signup, total_signed)}", inline=True,
    )
    embed.add_field(name=BLANK, value=BLANK, inline=True)

    time_values = build_time_fields(signup.get("start_ts"), icons["calendar"], icons["countdown"])
    for label, value in zip(("Date", "Time", "Countdown"), time_values):
        embed.add_field(name=label, value=value, inline=True)

    embed.add_field(name="Signed Players", value=BLANK, inline=False)
    _add_roster_columns(embed, roles, icons)

    for label, key in (("Late", "late"), ("Tentative", "tentative"), ("Bench", "bench"), ("Absence", "absence")):
        entries = roster[key]
        if entries:
            embed.add_field(name=f"{icons[key]} {label} ({len(entries)})", value=_status_lines(entries), inline=False)

    unassigned = get_unassigned_players(signup)
    if unassigned:
        mentions = [format_unassigned_player(user_id) for user_id in unassigned]
        embed.add_field(name=f"Unassigned Players ({len(unassigned)})", value=" ".join(mentions), inline=False)

    return embed
