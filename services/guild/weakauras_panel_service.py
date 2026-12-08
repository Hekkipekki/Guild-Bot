import discord

from data.guild_settings_store import ensure_guild_settings, update_guild_settings
from services.guild.guild_settings_service import (
    get_hidden_weakaura_items,
    get_weakauras_channel_id,
    get_weakauras_message_id,
    set_weakauras_message_id,
)
from services.panels.permanent_panel_service import (
    PermanentPanelDefinition,
    ensure_permanent_panel,
)


WA_SECTIONS = [
    {
        "heading": "## Raid addons",
        "items": [
            ("required.method_raid_tools", "- [Method Raid Tools](https://www.curseforge.com/wow/addons/method-raid-tools)"),
            ("required.rc_loot_council", "- [RC Loot Council](https://www.curseforge.com/wow/addons/rclootcouncil-classic)"),
            ("required.gargul", "- [Gargul](https://www.curseforge.com/wow/addons/gargul)"),
        ],
    },
]


WA_ITEM_LABELS = {
    "required.method_raid_tools": "Method Raid Tools",
    "required.rc_loot_council": "RC Loot Council",
    "required.gargul": "Gargul",
}


def build_weakauras_panel_text(guild_id: int) -> str:
    hidden = set(get_hidden_weakaura_items(guild_id))
    lines = ["# Raid resources", ""]

    for section in WA_SECTIONS:
        visible_items = [line for key, line in section["items"] if key not in hidden]
        if not visible_items:
            continue

        lines.append(section["heading"])
        lines.extend(visible_items)
        lines.append("")

    if len(lines) == 2:
        lines.append("No raid resources are visible.")

    return "\n".join(lines).strip()


def _weakauras_preferences_saved(guild_id: int) -> bool:
    settings = ensure_guild_settings(guild_id)
    return bool(settings.get("weakauras_preferences_saved", False))


def _get_configured_weakauras_channel_id(guild_id: int) -> int | None:
    if not _weakauras_preferences_saved(guild_id):
        return None
    return get_weakauras_channel_id(guild_id)


def _get_weakauras_message_ids(guild_id: int):
    return (get_weakauras_message_id(guild_id),)


def _build_weakauras_payload(guild: discord.Guild) -> dict:
    return {
        "content": build_weakauras_panel_text(guild.id),
        "view": None,
    }


WEAKAURAS_PANEL = PermanentPanelDefinition(
    key="weakauras",
    label="WeakAuras",
    get_channel_id=_get_configured_weakauras_channel_id,
    get_message_ids=_get_weakauras_message_ids,
    set_message_id=set_weakauras_message_id,
    build_payload=_build_weakauras_payload,
    suppress_embeds=True,
)


async def ensure_weakauras_panel_for_guild(
    bot: discord.Client,
    guild: discord.Guild,
) -> tuple[bool, str]:
    update_guild_settings(guild.id, {"weakauras_preferences_saved": True})
    return await ensure_permanent_panel(bot, guild, WEAKAURAS_PANEL)
