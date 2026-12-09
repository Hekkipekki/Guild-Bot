import asyncio
from collections import defaultdict

import discord

from data.signup_store import load_signups
from logic.embed.signup_embed import build_signup_embed
from services.comp.comp_message_service import build_posted_comp_message
from services.panels.panel_registry import get_permanent_panels
from services.panels.permanent_panel_service import ensure_permanent_panel
from services.professions.profession_service import restore_profession_overview
from services.reminder.reminder_service import (
    MISSING_SIGNUP_THRESHOLDS,
    build_missing_signup_reminder_message,
    build_signed_player_reminder_message,
    get_missing_players,
    get_signed_players,
)
from utils.localization import activate_language, tr
from views.signup.comp.comp_message_view import CompMessageView
from views.signup_views import SignupView


_refresh_locks = defaultdict(asyncio.Lock)


def _control_layout(rows: list[dict]) -> list[list[tuple]]:
    return [
        [(item.get("custom_id"), item.get("label"), item.get("url"), item.get("placeholder"),
          [(option.get("label"), option.get("description"), option.get("value")) for option in item.get("options", [])])
         for item in row.get("components", [])]
        for row in rows
    ]


async def refresh_existing_raid_messages(client, signups: dict) -> None:
    updated = 0
    for raid_id, signup in signups.items():
        try:
            guild = client.get_guild(int(signup["guild_id"]))
            channel = guild.get_channel_or_thread(int(signup["channel_id"])) if guild else None
        except (KeyError, TypeError, ValueError):
            continue
        if channel is None:
            continue
        activate_language(signup["guild_id"])

        messages = [(raid_id, False)]
        if signup.get("comp_message_id"):
            messages.append((signup["comp_message_id"], True))

        for message_id, is_comp in messages:
            try:
                embed = None
                if is_comp:
                    comp_data = signup.get("last_comp_data")
                    if comp_data:
                        embed, view = build_posted_comp_message(str(raid_id), comp_data)
                    else:
                        view = CompMessageView(str(raid_id))
                else:
                    view = SignupView(str(raid_id))
                    embed = build_signup_embed(
                        signup.get("title", tr("Raid Signup")), signup.get("description", ""), signup,
                    )
                message = await channel.fetch_message(int(message_id))
                layout_changed = (
                    _control_layout([row.to_dict() for row in message.components])
                    != _control_layout(view.to_components())
                )
                embed_changed = embed is not None and (
                    not message.embeds or message.embeds[0].to_dict() != embed.to_dict()
                )
                if layout_changed or embed_changed:
                    changes = {"view": view}
                    if embed_changed:
                        changes["embed"] = embed
                    await message.edit(**changes)
                    updated += 1
            except discord.NotFound:
                continue
            except (discord.HTTPException, TypeError, ValueError) as error:
                print(f"[Raid Messages] Could not update message {message_id}: {error}")
    if updated:
        print(f"[Raid Messages] Updated {updated} existing message(s).")


async def refresh_permanent_panels(client, guild) -> None:
    activate_language(guild.id)
    for panel in get_permanent_panels(guild.id):
        try:
            _, message = await ensure_permanent_panel(client, guild, panel)
            print(f"[{panel.label}] {guild.name}: {message}")
        except Exception as error:
            print(f"[{panel.label}] {guild.name}: failed - {error}")
    try:
        result = await restore_profession_overview(guild)
        if result is not None:
            _, message = result
            print(f"[Professions Overview] {guild.name}: {message}")
    except Exception as error:
        print(f"[Professions Overview] {guild.name}: failed - {error}")


async def refresh_localized_panels(client, guild) -> None:
    async with _refresh_locks[guild.id]:
        await refresh_permanent_panels(client, guild)
        signups = load_signups(guild.id)
        await refresh_existing_raid_messages(client, signups)
        await refresh_reminder_messages(guild, signups)


async def refresh_reminder_messages(guild, signups: dict) -> None:
    activate_language(guild.id)
    for signup in signups.values():
        if not signup.get("start_ts") or not signup.get("channel_id"):
            continue
        missing_state = signup.get("missing_signup_reminders_sent") or {}
        missing_label = next((MISSING_SIGNUP_THRESHOLDS[key] for key in ("1440", "2880") if missing_state.get(key)), None)
        reminders = (
            (signup.get("missing_reminder_message_id"), missing_label, get_missing_players, build_missing_signup_reminder_message),
            (signup.get("signed_reminder_message_id"), "1 hour", get_signed_players, build_signed_player_reminder_message),
        )
        for message_id, label, recipients, render in reminders:
            if not message_id or not label:
                continue
            try:
                channel_id = int(signup["channel_id"])
                channel = guild.get_channel_or_thread(channel_id) or await guild.fetch_channel(channel_id)
                message = await channel.fetch_message(int(message_id))
                content = render(
                    title=discord.utils.escape_mentions(signup.get("title") or "Raid"),
                    label=label, start_ts=signup["start_ts"], user_ids=recipients(signup),
                )
                await message.edit(content=content, allowed_mentions=discord.AllowedMentions.none())
            except (discord.HTTPException, TypeError, ValueError):
                continue
