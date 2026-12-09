import asyncio
import time
from types import SimpleNamespace

import discord

from services.signup.signup_message_service import send_signup_message
from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.ui_timing import SHORT_CONFIRMATION_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import RaidDraft, build_signup_from_raid_data
from views.raid_builder.raid_builder_steps import raid_channel_can_post
from utils.localization import tr


async def cancel_raid_builder(interaction: discord.Interaction):
    await close_raid_builder(interaction, tr("Raid creation cancelled."))


async def close_raid_builder(interaction: discord.Interaction, content: str):
    await safe_panel_edit(interaction, content=content, embed=None, view=None)
    asyncio.create_task(delete_interaction_after(interaction, SHORT_CONFIRMATION_AUTO_DELETE_SECONDS))


async def post_raid(interaction: discord.Interaction, draft: RaidDraft):
    if draft.posting or draft.posted:
        await send_panel_error(interaction, tr("This draft is already being posted or has been posted."))
        return
    draft.posting = True
    try:
        await interaction.response.defer()
        guild = interaction.guild
        ok, signup, error = build_signup_from_raid_data(guild.id, draft.data)
        if not ok or signup is None:
            await send_panel_error(interaction, error or tr("Could not build the raid signup."))
            return
        if signup["start_ts"] <= time.time():
            await send_panel_error(interaction, tr("The raid start time has passed. Pick a future date and time."))
            return

        channel_id = draft.data["channel_id"]
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.HTTPException:
                await send_panel_error(interaction, tr("The selected channel could not be found."))
                return
        if not raid_channel_can_post(channel, guild.me):
            await send_panel_error(
                interaction, tr("I need permission to view the selected channel, send messages, and embed links."),
            )
            return

        message_id = await send_signup_message(SimpleNamespace(channel=channel, send=channel.send), signup)
        if message_id is None:
            await send_panel_error(interaction, tr("Failed to create the raid signup."))
            return

        draft.posted = True
        url = f"https://discord.com/channels/{guild.id}/{channel.id}/{message_id}"
        await close_raid_builder(interaction, tr("Raid signup posted in <#{0}>. [View signup]({1})", channel.id, url))
    finally:
        draft.posting = False
