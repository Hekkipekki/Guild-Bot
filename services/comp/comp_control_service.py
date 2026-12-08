from __future__ import annotations

from copy import deepcopy
from typing import Any

import discord

from constants.raid_types import PARTY_SIZE, raid_group_keys
from data.attendance_store import load_attendance, save_attendance
from data.signup_store import find_message_signup, load_signups, save_signups
from logic.embed.comp_embed import build_comp_embed
from logic.player_specializations import spec_roles
from services.comp.comp_message_service import post_comp_message
from services.raid.raid_message_cleanup import clear_posted_comp
from services.signup.signup_refresh_service import refresh_signup_message_by_id


ACTION_LABELS = {
    "sign": "Sign / Attending",
    "bench": "Bench",
    "late": "Late",
    "tentative": "Tentative",
    "absence": "Absence",
}


STATUS_LIST_KEYS = {
    "bench": "bench_players",
    "late": "late_players",
    "tentative": "tentative_players",
    "absence": "absence_players",
}


PLAYER_LIST_KEYS = [
    "selected_players",
    "signed_players",
    "bench_players",
    "late_players",
    "tentative_players",
    "absence_players",
]


def _entry_name(user_id: str, entry: dict) -> str:
    return (
        (entry.get("name") or "").strip()
        or (entry.get("display_name") or "").strip()
        or str(user_id)
    )


def _as_pair_list(value: Any) -> list[tuple[str, dict]]:
    result: list[tuple[str, dict]] = []

    if not isinstance(value, list):
        return result

    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue

        user_id, entry = item
        if not isinstance(entry, dict):
            continue

        result.append((str(user_id), dict(entry)))

    return result


def _replace_pair_list(comp_data: dict, key: str, pairs: list[tuple[str, dict]]) -> None:
    comp_data[key] = [[str(user_id), entry] for user_id, entry in pairs]


def _find_player_entry(users: dict, comp_data: dict, user_key: str) -> dict | None:
    entry = users.get(user_key)
    if entry:
        return entry
    for key in PLAYER_LIST_KEYS + raid_group_keys(comp_data.get("raid_type")):
        for uid, item in _as_pair_list(comp_data.get(key, [])):
            if uid == user_key:
                return item
    return None


def _update_player_spec_in_lists(lists: dict, keys: list[str], user_key: str, changes: dict) -> None:
    for key in keys:
        pairs = _as_pair_list(lists.get(key))
        for uid, player in pairs:
            if uid == user_key:
                player.update(changes)
                _replace_pair_list(lists, key, pairs)
                break


def _remove_user_from_comp_lists(comp_data: dict, user_id: str) -> None:
    user_id = str(user_id)

    for key in PLAYER_LIST_KEYS + raid_group_keys(comp_data.get("raid_type")):
        pairs = _as_pair_list(comp_data.get(key, []))
        pairs = [(uid, entry) for uid, entry in pairs if str(uid) != user_id]
        _replace_pair_list(comp_data, key, pairs)

    mentions = comp_data.get("mentions", [])
    if isinstance(mentions, list):
        comp_data["mentions"] = [
            mention for mention in mentions if mention != f"<@{user_id}>"
        ]

    status_buckets = comp_data.get("status_buckets", {})
    if isinstance(status_buckets, dict):
        for key, value in list(status_buckets.items()):
            pairs = _as_pair_list(value)
            pairs = [(uid, entry) for uid, entry in pairs if str(uid) != user_id]
            status_buckets[key] = [[uid, entry] for uid, entry in pairs]


def _add_to_status_bucket(comp_data: dict, user_id: str, entry: dict, status: str) -> None:
    status_buckets = comp_data.setdefault("status_buckets", {})
    bucket = _as_pair_list(status_buckets.get(status, []))
    bucket.append((user_id, entry))
    status_buckets[status] = [[uid, item] for uid, item in bucket]


def _add_signed_player(comp_data: dict, user_id: str, entry: dict) -> None:
    signed_players = _as_pair_list(comp_data.get("signed_players", []))
    signed_players.append((user_id, entry))
    _replace_pair_list(comp_data, "signed_players", signed_players)

    for key in raid_group_keys(comp_data.get("raid_type")):
        group = _as_pair_list(comp_data.get(key, []))
        if len(group) < PARTY_SIZE:
            group.append((user_id, entry))
            _replace_pair_list(comp_data, key, group)
            break
    else:
        _add_status_player(comp_data, user_id, {**entry, "status": "bench"}, "bench")
        return

    selected_players = _as_pair_list(comp_data.get("selected_players", []))
    selected_players.append((user_id, entry))
    _replace_pair_list(comp_data, "selected_players", selected_players)

    mentions = comp_data.setdefault("mentions", [])
    mention = f"<@{user_id}>"
    if user_id.isdecimal() and mention not in mentions:
        mentions.append(mention)

    _add_to_status_bucket(comp_data, user_id, entry, "sign")


def _add_status_player(comp_data: dict, user_id: str, entry: dict, status: str) -> None:
    list_key = STATUS_LIST_KEYS.get(status)
    if not list_key:
        return

    players = _as_pair_list(comp_data.get(list_key, []))
    players.append((user_id, entry))
    _replace_pair_list(comp_data, list_key, players)
    _add_to_status_bucket(comp_data, user_id, entry, status)


def get_comp_control_players(raid_id: int | str) -> list[dict]:
    data = load_signups()
    signup = find_message_signup(data, raid_id)
    if not signup:
        return []

    players_by_id: dict[str, dict] = {}

    for user_id, entry in signup.get("users", {}).items():
        if isinstance(entry, dict):
            players_by_id[str(user_id)] = {
                "user_id": str(user_id),
                "name": _entry_name(str(user_id), entry),
                "class": entry.get("class"),
                "spec": entry.get("spec"),
                "role": entry.get("role"),
                "status": entry.get("status") or "unknown",
            }

    comp_data = signup.get("last_comp_data") or {}
    for key in PLAYER_LIST_KEYS + raid_group_keys(comp_data.get("raid_type")):
        for user_id, entry in _as_pair_list(comp_data.get(key, [])):
            players_by_id.setdefault(
                str(user_id),
                {
                    "user_id": str(user_id),
                    "name": _entry_name(str(user_id), entry),
                    "class": entry.get("class"),
                    "spec": entry.get("spec"),
                    "role": entry.get("role"),
                    "status": entry.get("status") or "unknown",
                },
            )

    players = list(players_by_id.values())
    players.sort(key=lambda item: (item.get("name") or "").lower())
    return players


async def apply_comp_player_action(
    *,
    channel,
    raid_id: int | str,
    user_id: int | str,
    action: str,
) -> tuple[bool, str]:
    if action not in ACTION_LABELS:
        return False, "Invalid comp action."

    data = load_signups()
    signup = find_message_signup(data, raid_id)

    if not signup:
        return False, "Raid signup not found."

    comp_data = signup.get("last_comp_data")
    if not comp_data:
        return False, "No posted comp found for this raid."

    user_key = str(user_id)
    users = signup.setdefault("users", {})
    entry = _find_player_entry(users, comp_data, user_key)

    if not entry:
        return False, "Player not found in signup or comp."

    entry = dict(entry)
    entry["status"] = action
    users[user_key] = entry

    updated_comp_data = deepcopy(comp_data)
    _remove_user_from_comp_lists(updated_comp_data, user_key)

    if action == "sign":
        _add_signed_player(updated_comp_data, user_key, entry)
    else:
        _add_status_player(updated_comp_data, user_key, entry, action)

    updated_comp_data["raid_id"] = str(raid_id)
    signup["last_comp_data"] = updated_comp_data
    save_signups(data)

    ok, message = await post_comp_message(channel, updated_comp_data)
    if not ok:
        return False, message

    return True, f"Comp updated: {_entry_name(user_key, entry)} → {ACTION_LABELS[action]}"


async def apply_comp_player_spec(
    *, channel, guild_id: int, raid_id: str, user_id: str, spec: str, role: str,
) -> tuple[bool, str]:
    data = load_signups(guild_id)
    signup = find_message_signup(data, raid_id)
    if signup is None:
        return False, "Raid signup not found."

    comp_data = signup.get("last_comp_data")
    comp_message_id = signup.get("comp_message_id")
    if not comp_data or not comp_message_id:
        return False, "No posted comp found for this raid."

    users = signup.get("users", {})
    entry = _find_player_entry(users, comp_data, user_id)
    if not entry or role not in spec_roles(entry.get("class"), spec):
        return False, "That spec and role are unavailable for this player."

    changes = {"spec": spec, "role": role}
    if user_id in users:
        users[user_id].update(changes)
    _update_player_spec_in_lists(
        comp_data, PLAYER_LIST_KEYS + raid_group_keys(comp_data.get("raid_type")), user_id, changes,
    )
    status_buckets = comp_data.get("status_buckets")
    if isinstance(status_buckets, dict):
        _update_player_spec_in_lists(status_buckets, list(status_buckets), user_id, changes)
    save_signups(data, guild_id)

    attendance = load_attendance(guild_id)
    attendance_player = attendance.get(str(raid_id), {}).get("players", {}).get(user_id)
    if isinstance(attendance_player, dict):
        attendance_player.update(changes)
        save_attendance(attendance, guild_id)

    signup_refreshed = await refresh_signup_message_by_id(channel, int(raid_id))
    try:
        message = await channel.fetch_message(int(comp_message_id))
        latest = find_message_signup(load_signups(guild_id), raid_id) or {}
        if str(latest.get("comp_message_id")) != str(comp_message_id):
            return True, "Spec and role saved for this raid. The posted comp has changed."
        await message.edit(embed=build_comp_embed(latest["last_comp_data"]))
    except discord.HTTPException:
        return True, "Spec and role saved for this raid. The posted comp could not be refreshed."

    if not signup_refreshed:
        return True, "Spec and role saved for this raid. The signup message could not be refreshed."
    return True, "Spec and role updated for this raid."


async def cancel_posted_comp(
    *,
    channel,
    raid_id: int | str,
) -> tuple[bool, str]:
    raid_key = str(raid_id)

    guild_id = channel.guild.id
    data = load_signups(guild_id)
    signup = find_message_signup(data, raid_key)

    if not signup:
        return False, "Raid signup not found."

    comp_message_id = signup.get("comp_message_id")

    if comp_message_id:
        try:
            msg = await channel.fetch_message(int(comp_message_id))
            await msg.delete()
        except discord.NotFound:
            pass
        except discord.Forbidden:
            return False, "Bot does not have permission to delete the comp message."
        except discord.HTTPException as e:
            return False, f"Could not delete comp message: {e}"

    data = load_signups(guild_id)
    signup = find_message_signup(data, raid_key)
    if signup:
        if signup.get("comp_message_id") not in (comp_message_id, None):
            return False, "The posted comp changed. Open the latest comp to cancel it."
        clear_posted_comp(signup)
        save_signups(data, guild_id)

    attendance = load_attendance(guild_id)
    if raid_key in attendance:
        del attendance[raid_key]
        save_attendance(attendance, guild_id)

    return True, "Comp cancelled. Attendance snapshot removed."
