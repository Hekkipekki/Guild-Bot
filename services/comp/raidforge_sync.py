from collections import defaultdict, deque
from hashlib import sha256
from secrets import token_hex
from time import time

import discord

from constants.raid_types import PARTY_SIZE, raid_group_keys
from data.signup_store import find_message_signup, load_signups, save_signups
from services.comp.comp_message_service import build_posted_comp_message, refresh_existing_comp_message
from services.comp.raidforge_export import (
    RAIDFORGE_URL,
    _export_member,
    build_raidforge_comp_url,
    posted_raidforge_url,
)
from services.raid.raid_message_cleanup import reconcile_deleted_raid_messages
from utils.localization import activate_language


EDIT_LINK_SECONDS = 30 * 60
WEB_ROLES = {"t": ("tank", ""), "h": ("heal", ""), "m": ("dps", "melee"), "r": ("dps", "ranged")}


def get_admin_edit_link(guild_id: int, raid_id: str) -> str | None:
    signups = load_signups(guild_id)
    signup = find_message_signup(signups, raid_id)
    if not signup or not signup.get("comp_message_id") or not signup.get("last_comp_data"):
        return None
    url = posted_raidforge_url(raid_id, signup["last_comp_data"])
    if not url:
        return None

    source = url.split("#comp=", 1)[1]
    now = int(time())
    edit = signup.get("raidforge_edit", {})
    if (edit.get("url") != url or edit.get("message_id") != signup["comp_message_id"]
            or edit.get("expires", 0) <= now):
        secret = token_hex(32)
        edit = {
            "url": url, "message_id": signup["comp_message_id"], "secret": secret,
            "key": sha256(f"discord:{source}:{secret}".encode()).hexdigest(),
            "expires": now + EDIT_LINK_SECONDS,
        }
        signup["raidforge_edit"] = edit
        save_signups(signups, guild_id)
    return f"{url}&discord={edit['secret']}&until={edit['expires']}"


def arrange_raidforge_groups(comp_data: dict, roster: dict) -> dict | None:
    """Apply planner positions using the original Discord player records."""
    keys = raid_group_keys(comp_data.get("raid_type"))
    size = len(keys) * PARTY_SIZE
    slots = roster.get("slots")
    if roster.get("v") != 2 or roster.get("size") != size or not isinstance(slots, list) or len(slots) != size:
        return None

    players = defaultdict(deque)
    for key in keys:
        for entry in comp_data.get(key, []):
            exported = _export_member(entry[1])
            if not exported:
                return None
            spec, role_code, name = exported
            players[spec, name, *WEB_ROLES[role_code]].append(entry)

    groups = {key: [] for key in keys}
    for position, member in enumerate(slots):
        if member is None:
            continue
        if member.get("id") == "survival_hunter" and member.get("damageRole") == "ranged":
            member = {**member, "damageRole": "melee"}
        identity = tuple(member.get(field, "") for field in ("id", "name", "role", "damageRole"))
        if not all(isinstance(part, str) for part in identity) or not players.get(identity):
            return None
        groups[keys[position // PARTY_SIZE]].append(players[identity].popleft())
    if any(players.values()):
        return None
    return {**comp_data, **groups}


def _edit_matches(signup: dict, raid_id: str, edit: dict) -> bool:
    return bool(
        signup.get("raidforge_edit") == edit
        and signup.get("comp_message_id") == edit["message_id"]
        and signup.get("last_comp_data")
        and posted_raidforge_url(raid_id, signup["last_comp_data"]) == edit["url"]
        and edit["expires"] > time()
    )


async def apply_raidforge_groups(bot, raid_id: str, signup: dict, roster: dict) -> str:
    guild_id = signup["guild_id"]
    edit = signup["raidforge_edit"]
    if not _edit_matches(signup, raid_id, edit):
        return "changed"
    channel_id = int(signup["channel_id"])
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    if str(channel.guild.id) != str(guild_id):
        return "changed"
    try:
        message = await channel.fetch_message(int(edit["message_id"]))
    except discord.NotFound:
        reconcile_deleted_raid_messages(guild_id, channel_id, [edit["message_id"]])
        return "changed"

    latest = find_message_signup(load_signups(guild_id), raid_id) or {}
    if not _edit_matches(latest, raid_id, edit):
        return "changed"
    original = latest["last_comp_data"]
    updated = arrange_raidforge_groups(original, roster)
    if updated is None:
        return "changed"
    if updated == original:
        return "updated"

    updated["raidforge_original_url"] = edit["url"]
    updated["raidforge_synced_roster"] = build_raidforge_comp_url({**updated, "raid_id": raid_id})
    activate_language(guild_id)
    embed, view = build_posted_comp_message(raid_id, updated)
    await message.edit(embed=embed, view=view, allowed_mentions=discord.AllowedMentions.none())

    signups = load_signups(guild_id)
    latest = find_message_signup(signups, raid_id) or {}
    if not _edit_matches(latest, raid_id, edit) or latest["last_comp_data"] != original:
        if latest.get("comp_message_id") == edit["message_id"]:
            await refresh_existing_comp_message(channel, raid_id)
        return "changed"
    latest["last_comp_data"] = updated
    save_signups(signups, guild_id)
    return "updated"


async def sync_pending_raidforge_comp(bot, session, raid_id: str, signup: dict) -> None:
    url = RAIDFORGE_URL + "api/shared-comp/" + signup["raidforge_edit"]["key"]
    async with session.get(url) as response:
        if response.status == 404:
            return
        response.raise_for_status()
        pending = await response.json()
    if pending.get("discordSync") != "pending":
        return
    roster = pending["roster"]
    outcome = await apply_raidforge_groups(bot, raid_id, signup, roster)
    async with session.put(url, json={
        "roster": roster, "revision": pending["revision"], "discordSync": outcome,
    }) as response:
        if response.status != 409:
            response.raise_for_status()
