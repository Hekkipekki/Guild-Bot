from itertools import zip_longest

import discord

from logic.embed.player_formatting import format_player_line, format_unassigned_player
from logic.embed.raid_embed_limits import field_chunks
from logic.embed.summary_helpers import build_time_fields, get_summary_icons, signup_count_text
from logic.player_specializations import canonical_spec, spec_roles
from logic.roster_builder import rebuild_roster
from logic.unassigned import get_unassigned_players
from utils.localization import tr


BLANK = "\u200b"
OTHER_STATUSES = (("Late", "late"), ("Tentative", "tentative"), ("Bench", "bench"), ("Absence", "absence"))


def _player_lines(players: list[tuple[str, dict]], numbers: dict[str, int]) -> list[str]:
    grouped = sorted(players, key=lambda member: (
        (member[1].get("class") or "~").casefold(),
        canonical_spec(member[1].get("spec") or "~").casefold(),
        numbers[member[0]],
    ))
    return [
        format_player_line(user_id, info, signup_number=numbers[user_id])
        for user_id, info in grouped
    ]


def _dps_role(player: dict) -> str:
    role = player.get("role")
    if role in ("Melee", "Ranged"):
        return role
    roles = spec_roles(player.get("class"), player.get("spec"))
    if roles == ("Melee",) or roles == ("Ranged",):
        return roles[0]
    return tr("Other DPS")


def _add_roster_columns(
    embed: discord.Embed, roles: dict, icons: dict, numbers: dict[str, int], *, space_after: bool,
) -> None:
    tanks = roles["Tank"]
    healers = roles["Healer"]
    dps = {"Melee": [], "Ranged": [], "Other DPS": []}
    for player in roles["DPS"]:
        dps[_dps_role(player[1])].append(player)

    tank_lines = "\n".join(_player_lines(tanks, numbers)) or "-"
    healer_lines = "\n".join(_player_lines(healers, numbers)) or "-"
    tank_and_healer = f"{tank_lines}\n\n**{icons['healer']} __Healer__ ({len(healers)})**\n{healer_lines}"
    columns = (
        (f"{icons['tank']} __Tank__ ({len(tanks)})", tank_and_healer),
        (tr("{0} __Melee__ ({1})", icons['melee'], len(dps['Melee'])), "\n".join(_player_lines(dps["Melee"], numbers)) or "-"),
        (tr("{0} __Ranged__ ({1})", icons['ranged'], len(dps['Ranged'])), "\n".join(_player_lines(dps["Ranged"], numbers)) or "-"),
    )
    names = [name for name, _ in columns]
    chunks = [field_chunks(value) for _, value in columns]
    rows = list(zip_longest(*chunks, fillvalue=BLANK))
    other = dps["Other DPS"]
    for index, row in enumerate(rows):
        add_space = space_after and not other and index == len(rows) - 1
        for name, value in zip(names, row):
            if add_space and len(value) <= 1022:
                value += f"\n{BLANK}"
            embed.add_field(name=name if index == 0 else BLANK, value=value, inline=True)

    if other:
        value = "\n".join(_player_lines(other, numbers))
        if space_after:
            value += f"\n{BLANK}"
        embed.add_field(name=tr("{0} Other DPS ({1})", icons['dps'], len(other)), value=value, inline=False)


def _status_lines(players: list[tuple[str, dict]], numbers: dict[str, int]) -> str:
    rows = []
    current = ""
    for player in _player_lines(players, numbers):
        if current and len(current) + len(player) + 3 > 1000:
            rows.append(current)
            current = ""
        current = f"{current} · {player}" if current else player
    rows.append(current)
    return "\n".join(rows)


def build_classic_signup_embed(title: str, description: str, signup: dict) -> discord.Embed:
    users = signup.get("users", {})
    roster = rebuild_roster(users, use_legacy_role_limits=not signup.get("raid_type"))
    roles = roster["roles"]
    status_groups = [(label, key, roster[key]) for label, key in OTHER_STATUSES if roster[key]]
    visible_groups = [*roles.values(), *(entries for _, _, entries in status_groups)]
    visible_ids = {user_id for group in visible_groups for user_id, _ in group}
    # Signup entries retain their insertion order when a player updates their response.
    response_order = (user_id for user_id in users if user_id in visible_ids)
    numbers = {user_id: number for number, user_id in enumerate(response_order, start=1)}
    total_signed = sum(map(len, roles.values()))
    icons = get_summary_icons()
    embed = discord.Embed(title=title, description=description, color=discord.Color.purple())
    embed.add_field(name=tr("Leader"), value=signup.get("leader") or "—", inline=True)
    embed.add_field(
        name=tr("Signups"), value=f"{icons['signups']} {signup_count_text(signup, total_signed)}", inline=True,
    )
    embed.add_field(name=BLANK, value=BLANK, inline=True)

    time_values = build_time_fields(signup.get("start_ts"), icons["calendar"], icons["countdown"])
    for label, value in zip((tr("Date"), tr("Time"), tr("Countdown")), time_values):
        embed.add_field(name=label, value=value, inline=True)

    _add_roster_columns(embed, roles, icons, numbers, space_after=bool(status_groups))

    for label, key, entries in status_groups:
        embed.add_field(name=f"{icons[key]} {label} ({len(entries)})", value=_status_lines(entries, numbers), inline=False)

    unassigned = get_unassigned_players(signup)
    if unassigned:
        mentions = [format_unassigned_player(user_id) for user_id in unassigned]
        embed.add_field(name=tr("Unassigned Players ({0})", len(unassigned)), value=" ".join(mentions), inline=False)

    return embed
