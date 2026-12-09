import discord

from data.signup_store import load_signups, save_signups, find_message_signup
from logic.embed.comp_embed import build_comp_embed
from services.comp.comp_description import DEFAULT_COMP_DESCRIPTION, comp_description
from services.comp.raidforge_export import build_raidforge_comp_url
from services.raid.raid_message_cleanup import reconcile_deleted_raid_messages
from views.signup.comp.comp_message_view import CompMessageView
from utils.localization import tr


def _apply_signup_metadata_to_comp_data(signup: dict, comp_data: dict) -> dict:
    updated = dict(comp_data)
    updated["title"] = signup.get("title", updated.get("title", tr("Raid Comp")))
    updated["description"] = comp_description(signup)
    updated["leader"] = signup.get("leader", updated.get("leader", ""))
    updated["start_ts"] = signup.get("start_ts", updated.get("start_ts"))
    return updated


def _persist_comp_data(guild_id, raid_id, comp_message_id: int | None, comp_data: dict) -> bool:
    data = load_signups(guild_id)
    signup = find_message_signup(data, raid_id)
    if not signup:
        return False
    signup["comp_message_id"] = comp_message_id
    signup["last_comp_data"] = comp_data
    signup["reminders_disabled"] = True
    signup["reminders_disabled_reason"] = "comp_posted"
    save_signups(data, guild_id)
    return True


def build_posted_comp_message(raid_id: str, comp_data: dict) -> tuple[discord.Embed, CompMessageView]:
    if comp_data.get("description") in (DEFAULT_COMP_DESCRIPTION, tr(DEFAULT_COMP_DESCRIPTION, language="sv")):
        comp_data = {**comp_data, "description": tr(DEFAULT_COMP_DESCRIPTION)}
    link = build_raidforge_comp_url({**comp_data, "raid_id": raid_id})
    if link and len(link) > 512:
        # Discord caps link button URLs at 512 characters.
        return build_comp_embed(comp_data, raidforge_url=link), CompMessageView(raid_id)
    return build_comp_embed(comp_data), CompMessageView(raid_id, link=link)


async def post_comp_message(channel, comp_data: dict) -> tuple[bool, str]:
    data = load_signups()
    raid_id = comp_data["raid_id"]
    signup = find_message_signup(data, raid_id)

    if not signup:
        return False, tr("Raid not found.")

    comp_data = _apply_signup_metadata_to_comp_data(signup, comp_data)

    embed, view = build_posted_comp_message(str(raid_id), comp_data)
    mentions = " ".join(comp_data.get("mentions", []))
    message_id = signup.get("comp_message_id")

    try:
        if message_id:
            try:
                msg = await channel.fetch_message(int(message_id))
                await msg.edit(
                    content=mentions,
                    embed=embed,
                    view=view,
                )

                if not _persist_comp_data(signup.get("guild_id"), raid_id, msg.id, comp_data):
                    return False, tr("The signup was removed while the comp was being updated.")

                return True, tr("Comp updated.")

            except discord.NotFound:
                reconcile_deleted_raid_messages(signup["guild_id"], channel.id, [message_id])

        msg = await channel.send(
            content=mentions,
            embed=embed,
            view=view,
        )

        if not _persist_comp_data(signup.get("guild_id"), raid_id, msg.id, comp_data):
            await msg.delete()
            return False, tr("The signup was removed while the comp was being posted.")

        return True, tr("Comp posted.")

    except Exception as e:
        return False, str(e)


async def refresh_existing_comp_message(channel, raid_id: int | str) -> tuple[bool, str]:
    data = load_signups()
    signup = find_message_signup(data, raid_id)

    if not signup:
        return False, tr("Raid not found.")

    comp_message_id = signup.get("comp_message_id")
    last_comp_data = signup.get("last_comp_data")

    if not comp_message_id or not last_comp_data:
        return True, tr("No existing comp message to refresh.")

    updated_comp_data = _apply_signup_metadata_to_comp_data(signup, last_comp_data)
    embed, view = build_posted_comp_message(str(raid_id), updated_comp_data)
    mentions = " ".join(updated_comp_data.get("mentions", []))

    try:
        msg = await channel.fetch_message(int(comp_message_id))
        await msg.edit(
            content=mentions,
            embed=embed,
            view=view,
        )

        if not _persist_comp_data(signup.get("guild_id"), raid_id, msg.id, updated_comp_data):
            return False, tr("The signup was removed while the comp was being refreshed.")

        return True, tr("Comp metadata refreshed.")

    except discord.NotFound:
        reconcile_deleted_raid_messages(signup["guild_id"], channel.id, [comp_message_id])
        return False, tr("Existing comp message was not found.")

    except Exception as e:
        return False, str(e)
