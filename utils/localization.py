import json
from contextvars import ContextVar
from pathlib import Path

import discord

from data.guild_data import get_guild_file, read_json
from data.guild_settings_store import LEGACY_DATA_FILE_NAME


LANGUAGE_NAMES = {"en": "English", "sv": "Svenska"}
_language = ContextVar("guild_language", default="en")
_swedish = json.loads(Path(__file__).with_name("sv.json").read_text(encoding="utf-8"))


def guild_language(guild_id: int | str | None) -> str:
    if guild_id is None:
        return "en"
    settings = read_json(get_guild_file(guild_id, LEGACY_DATA_FILE_NAME), {})
    return "sv" if isinstance(settings, dict) and settings.get("language") == "sv" else "en"


def activate_language(guild_id: int | str | None) -> None:
    _language.set(guild_language(guild_id))


def tr(message: str, *values, language: str | None = None) -> str:
    if (language or _language.get()) == "sv":
        message = _swedish.get(message, message)
    return message.format(*values) if values else message


_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def local_date(value, pattern: str) -> str:
    weekday = _WEEKDAYS[value.weekday()]
    month = _MONTHS[value.month - 1]
    return value.strftime(pattern.replace("%A", tr(weekday)).replace("%a", tr(weekday[:3]))
                           .replace("%B", tr(month)).replace("%b", tr(month[:3])))


class LocalizedView(discord.ui.View):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for item in self.children:
            _localize_item(item)

    def add_item(self, item):
        _localize_item(item)
        return super().add_item(item)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        return True


class LocalizedModal(discord.ui.Modal):
    def __init__(self, *, title: str = discord.utils.MISSING, **kwargs):
        if title is discord.utils.MISSING:
            title = self.title
        super().__init__(title=tr(title), **kwargs)
        for item in self.children:
            if isinstance(item, discord.ui.TextInput) and _language.get() == "sv":
                item.label = tr(item.label)
                if item.placeholder:
                    item.placeholder = tr(item.placeholder)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        return True


def _localize_item(item) -> None:
    if isinstance(item, discord.ui.Button) and item.label:
        item.label = tr(item.label)
    if isinstance(item, (discord.ui.Select, discord.ui.ChannelSelect, discord.ui.UserSelect, discord.ui.RoleSelect)):
        if item.placeholder:
            item.placeholder = tr(item.placeholder)
