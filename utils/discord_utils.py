from __future__ import annotations

import asyncio
from dataclasses import dataclass

import discord


@dataclass
class _PanelTimer:
    delay: int
    deadline: float
    latest: discord.Interaction | None = None


_panel_timers: dict[int, _PanelTimer] = {}
_MESSAGE_UPDATES = (
    discord.InteractionResponseType.message_update, discord.InteractionResponseType.deferred_message_update,
)


def extend_ephemeral_panel(interaction: discord.Interaction) -> None:
    message = interaction.message
    if message and message.flags.ephemeral and (timer := _panel_timers.get(message.id)):
        timer.deadline = asyncio.get_running_loop().time() + timer.delay
        timer.latest = interaction


async def delete_message_after(
    message: discord.Message,
    delay: int,
):
    """
    Safely delete a Discord message after a delay.
    """

    await _delete_with_idle_timer(getattr(message, "id", None), delay, message.delete)


async def delete_interaction_after(
    interaction: discord.Interaction,
    delay: int,
):
    """
    Safely delete the original interaction response after a delay.
    """

    source = getattr(interaction, "message", None)
    response_type = getattr(getattr(interaction, "response", None), "type", None)
    if source and response_type in _MESSAGE_UPDATES:
        message_id = source.id
    else:
        try:
            message_id = (await interaction.original_response()).id
        except (AttributeError, discord.DiscordException):
            message_id = None
    async def delete_original():
        await interaction.delete_original_response()

    await _delete_with_idle_timer(message_id, delay, delete_original)


async def _delete_with_idle_timer(message_id, delay, delete):
    loop = asyncio.get_running_loop()
    timer = _PanelTimer(delay, loop.time() + delay)
    if message_id is not None:
        _panel_timers[message_id] = timer
    try:
        while (remaining := timer.deadline - loop.time()) > 0:
            await asyncio.sleep(remaining)
            if message_id is not None and _panel_timers.get(message_id) is not timer:
                return
        candidate = timer.latest
        if candidate and candidate.response.type in _MESSAGE_UPDATES:
            await candidate.delete_original_response()
        else:
            await delete()
    except (AttributeError, discord.DiscordException):
        pass
    finally:
        if message_id is not None and _panel_timers.get(message_id) is timer:
            _panel_timers.pop(message_id, None)


async def send_ephemeral_error(
    interaction: discord.Interaction,
    message: str,
    *,
    delete_after: int | None = None,
):
    """
    Legacy helper kept for backwards compatibility.
    """

    try:
        if interaction.response.is_done():
            msg = await interaction.followup.send(
                message,
                ephemeral=True,
                wait=True,
            )

            if delete_after:
                asyncio.create_task(
                    delete_message_after(
                        msg,
                        delete_after,
                    )
                )

        else:
            await interaction.response.send_message(
                message,
                ephemeral=True,
            )

            if delete_after:
                asyncio.create_task(
                    delete_interaction_after(
                        interaction,
                        delete_after,
                    )
                )

    except Exception:
        pass
