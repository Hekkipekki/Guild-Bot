from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import discord

from services.panels.panel_registry import get_permanent_panels
from services.panels.permanent_panel_service import PermanentPanelDefinition
from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_guild
from utils.localization import tr


class ValidationState(str, Enum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class ValidationItem:
    key: str
    label: str
    state: ValidationState
    detail: str


@dataclass(frozen=True)
class SetupValidationReport:
    guild_id: int
    items: tuple[ValidationItem, ...]

    @property
    def is_healthy(self) -> bool:
        return all(item.state is ValidationState.OK for item in self.items)

    @property
    def error_count(self) -> int:
        return sum(item.state is ValidationState.ERROR for item in self.items)

    @property
    def warning_count(self) -> int:
        return sum(item.state is ValidationState.WARNING for item in self.items)


_REQUIRED_CHANNEL_PERMISSIONS = (
    "view_channel",
    "send_messages",
    "embed_links",
    "read_message_history",
)

_PERMISSION_LABELS = {
    "view_channel": "View Channel",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "read_message_history": "Read Message History",
}


def _channel_from_id(
    guild: discord.Guild,
    channel_id: int | None,
) -> discord.TextChannel | None:
    if channel_id is None:
        return None
    channel = guild.get_channel(channel_id)
    return channel if isinstance(channel, discord.TextChannel) else None


def _validate_channel(
    guild: discord.Guild,
    panel: PermanentPanelDefinition,
) -> tuple[ValidationItem, discord.TextChannel | None]:
    key = f"{panel.key}_channel"
    label = tr("{0} Channel", panel.label)
    channel_id = panel.get_channel_id(guild.id)

    if channel_id is None:
        return (
            ValidationItem(key, label, ValidationState.ERROR, tr("No channel configured.")),
            None,
        )

    channel = _channel_from_id(guild, channel_id)
    if channel is None:
        return (
            ValidationItem(
                key,
                label,
                ValidationState.ERROR,
                tr("Configured channel no longer exists or is not a text channel."),
            ),
            None,
        )

    bot_member = guild.me
    if bot_member is None:
        return (
            ValidationItem(
                key,
                label,
                ValidationState.WARNING,
                tr("Channel is {0}, but bot permissions could not be resolved.", channel.mention),
            ),
            channel,
        )

    permissions = channel.permissions_for(bot_member)
    missing = [
        _PERMISSION_LABELS[name]
        for name in _REQUIRED_CHANNEL_PERMISSIONS
        if not getattr(permissions, name, False)
    ]
    if missing:
        return (
            ValidationItem(
                key,
                label,
                ValidationState.ERROR,
                tr("{0} is missing: {1}.", channel.mention, ', '.join(missing)),
            ),
            channel,
        )

    return (
        ValidationItem(
            key,
            label,
            ValidationState.OK,
            tr("{0} is configured and accessible.", channel.mention),
        ),
        channel,
    )


def _first_message_id(panel: PermanentPanelDefinition, guild_id: int) -> int | None:
    for value in panel.get_message_ids(guild_id):
        if value in (None, "", 0):
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


async def _validate_panel_message(
    panel: PermanentPanelDefinition,
    guild_id: int,
    channel: discord.TextChannel | None,
) -> ValidationItem:
    key = f"{panel.key}_panel"
    label = tr("{0} Panel", panel.label)

    if channel is None:
        return ValidationItem(
            key,
            label,
            ValidationState.ERROR,
            tr("Cannot validate the panel until its channel is valid."),
        )

    message_id = _first_message_id(panel, guild_id)
    if message_id is None:
        return ValidationItem(
            key,
            label,
            ValidationState.WARNING,
            tr("No stored panel message ID. The panel can be repaired."),
        )

    try:
        await channel.fetch_message(message_id)
    except discord.NotFound:
        return ValidationItem(
            key,
            label,
            ValidationState.WARNING,
            tr("Stored panel message was not found. The panel can be repaired."),
        )
    except discord.Forbidden:
        return ValidationItem(
            key,
            label,
            ValidationState.ERROR,
            tr("The bot cannot read the configured panel message."),
        )
    except discord.HTTPException:
        return ValidationItem(
            key,
            label,
            ValidationState.WARNING,
            tr("Discord could not verify the panel message right now."),
        )

    return ValidationItem(
        key,
        label,
        ValidationState.OK,
        tr("Panel message `{0}` exists.", message_id),
    )


async def validate_guild_setup(guild: discord.Guild) -> SetupValidationReport:
    items: list[ValidationItem] = []

    for panel in get_permanent_panels(guild.id):
        channel_item, channel = _validate_channel(guild, panel)
        panel_item = await _validate_panel_message(panel, guild.id, channel)
        items.extend((channel_item, panel_item))

    return SetupValidationReport(guild_id=guild.id, items=tuple(items))


async def repair_scheduling_panel(
    bot: discord.Client,
    guild: discord.Guild,
) -> tuple[bool, str]:
    return await ensure_scheduling_panel_for_guild(bot, guild)
