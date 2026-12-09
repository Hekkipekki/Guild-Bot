from pathlib import Path

import discord

from services.professions.profession_service import PROFESSION_GROUPS


_ICON_PATH = Path(__file__).resolve().parents[2] / "files" / "profession_icons"
_FALLBACK_ICONS = {
    "alchemy": "⚗️",
    "enchanting": "✨",
    "blacksmithing": "⚒️",
    "leatherworking": "🪡",
    "tailoring": "🧵",
}
_icons: dict[str, discord.Emoji] = {}


def profession_icon(profession: str) -> discord.Emoji | str:
    if profession not in PROFESSION_GROUPS:
        profession = next(key for key, specialties in PROFESSION_GROUPS.items() if profession in specialties)
    return _icons.get(profession) or _FALLBACK_ICONS[profession]


async def sync_profession_icons(client: discord.Client) -> None:
    if _icons.keys() == PROFESSION_GROUPS.keys():
        return
    try:
        existing = {emoji.name: emoji for emoji in await client.fetch_application_emojis()}
    except discord.DiscordException as error:
        print(f"[Profession Icons] Could not load application emojis: {error}")
        return
    for key in PROFESSION_GROUPS:
        name = f"forever_{key}"
        try:
            _icons[key] = existing.get(name) or await client.create_application_emoji(
                name=name, image=(_ICON_PATH / f"{key}.png").read_bytes(),
            )
        except (discord.DiscordException, OSError) as error:
            print(f"[Profession Icons] Could not load {key}: {error}")
    print(f"[Profession Icons] Loaded {len(_icons)} of {len(PROFESSION_GROUPS)} WoW Forever icons.")
