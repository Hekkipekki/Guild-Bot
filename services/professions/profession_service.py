import asyncio
from collections import defaultdict
from functools import partial
import json
from pathlib import Path

import discord

from data.guild_data import get_guild_file, read_json, write_json
from services.panels.permanent_panel_service import PermanentPanelDefinition, ensure_permanent_panel


OVERVIEW = "overview"
CLASS_GUIDES = "https://www.wowhead.com/forever/guides/classes"
CATALOG = json.loads(Path(__file__).with_name("forever_recipes.json").read_text(encoding="utf-8"))
PROFESSION_NAMES = {key: profession["name"] for key, profession in CATALOG.items()}
PANEL_NAMES = {OVERVIEW: "Professions Overview", **PROFESSION_NAMES}
_refresh_locks = defaultdict(asyncio.Lock)


def load_professions(guild_id: int) -> dict:
    data = read_json(get_guild_file(guild_id, "professions.json"), {})
    return {"panels": data.get("panels", {}), "recipes": data.get("recipes", {})}


def _save(guild_id: int, data: dict) -> None:
    write_json(get_guild_file(guild_id, "professions.json"), data)


def change_recipes(guild_id: int, profession: str, user_id: int, changes: dict[str, bool]) -> int:
    data = load_professions(guild_id)
    if profession not in data["panels"] or profession not in CATALOG:
        raise ValueError("This profession no longer has a configured channel.")

    recipes = data["recipes"].setdefault(profession, {})
    member = str(user_id)
    changed = 0
    for recipe, selected in changes.items():
        if recipe not in CATALOG[profession]["recipes"]:
            continue
        contacts = recipes.get(recipe, [])
        if selected and member not in contacts:
            recipes[recipe] = [*contacts, member]
            changed += 1
        elif not selected and member in contacts:
            contacts = [contact for contact in contacts if contact != member]
            if contacts:
                recipes[recipe] = contacts
            else:
                del recipes[recipe]
            changed += 1
    if changed:
        _save(guild_id, data)
    return changed


def recipe_line(recipe: str, contacts: list[str], limit: int = 6) -> str:
    names = " ".join(f"<@{member}>" for member in contacts[:limit])
    if len(contacts) > limit:
        names += f" +{len(contacts) - limit} more"
    return f"**{discord.utils.escape_markdown(recipe)}** · {names or 'No crafter listed'}"


def _public_lines(profession: str, recipes: dict) -> list[str]:
    categories = defaultdict(list)
    for recipe, category in sorted(CATALOG[profession]["recipes"].items(), key=lambda item: item[0].casefold()):
        contacts = recipes.get(recipe)
        if contacts:
            categories[category].append(recipe_line(recipe, contacts, limit=4))
    return [f"**{category}**\n" + "\n".join(lines) for category, lines in categories.items()]


def build_profession_embed(guild_id: int, key: str) -> discord.Embed:
    data = load_professions(guild_id)
    panels = data["panels"]
    directory = data["recipes"]
    embed = discord.Embed(title=PANEL_NAMES[key], color=discord.Color.purple())
    blocks = []
    channel_links = []
    if key == OVERVIEW:
        for profession, name in PROFESSION_NAMES.items():
            if profession not in panels:
                continue
            channel = panels[profession]["channel_id"]
            channel_links.append(f"<#{channel}>")
            lines = _public_lines(profession, directory.get(profession, {}))
            summary = f"### {name} · <#{channel}>"
            blocks.append(f"{summary}\n" + ("\n\n".join(lines) if lines else "No recipes listed yet."))
        empty = "Set a profession channel in /setup to start the directory."
    else:
        blocks = _public_lines(key, directory.get(key, {}))
        empty = "No crafters listed yet. Open the catalog to find a recipe or list one you can make."
    footer = "Open **Find or List Recipes** for the full catalog and crafter directory."
    lines = []
    header = "**Profession channels**\n" + " · ".join(dict.fromkeys(channel_links)) + "\n\n" if channel_links else ""
    length = len(header)
    for line in "\n\n".join(blocks).splitlines():
        if length + len(line) + 1 > 3750:
            lines.append("… More recipes in the catalog below.")
            break
        lines.append(line)
        length += len(line) + 1
    embed.description = header + ("\n".join(lines) or empty) + f"\n\n{footer}"
    if key != OVERVIEW:
        embed.url = CATALOG[key]["url"]
    return embed


def _panel_id(key: str, guild_id: int) -> list[int | None]:
    return [load_professions(guild_id)["panels"].get(key, {}).get("message_id")]


def _set_panel_id(key: str, guild_id: int, message_id: int | None) -> None:
    data = load_professions(guild_id)
    panel = data["panels"].get(key)
    if panel is not None and panel.get("message_id") != message_id:
        panel["message_id"] = message_id
        _save(guild_id, data)


def _channel_id(key: str, guild_id: int) -> int | None:
    return load_professions(guild_id)["panels"].get(key, {}).get("channel_id")


def _panel_payload(key: str, guild: discord.Guild) -> dict:
    from views.professions.profession_view import ProfessionPublicView

    return {
        "embed": build_profession_embed(guild.id, key),
        "view": ProfessionPublicView(key),
        "allowed_mentions": discord.AllowedMentions.none(),
    }


def profession_panel(key: str) -> PermanentPanelDefinition:
    return PermanentPanelDefinition(
        key=f"profession:{key}",
        label=PANEL_NAMES[key],
        get_channel_id=partial(_channel_id, key),
        get_message_ids=partial(_panel_id, key),
        set_message_id=partial(_set_panel_id, key),
        build_payload=partial(_panel_payload, key),
        pin=True,
    )


def get_profession_panels(guild_id: int) -> tuple[PermanentPanelDefinition, ...]:
    panels = load_professions(guild_id)["panels"]
    return tuple(profession_panel(key) for key in PANEL_NAMES if key in panels)


async def refresh_professions(bot, guild, profession: str) -> list[str]:
    errors = []
    async with _refresh_locks[guild.id]:
        panels = load_professions(guild.id)["panels"]
        keys = (OVERVIEW,) if profession == OVERVIEW else (profession, OVERVIEW)
        for key in keys:
            if key in panels:
                ok, message = await ensure_permanent_panel(bot, guild, profession_panel(key))
                if not ok:
                    errors.append(message)
    return errors


async def configure_profession(bot, guild, key: str, channel_id: int | None) -> str:
    async with _refresh_locks[guild.id]:
        data = load_professions(guild.id)
        panels = data["panels"]
        previous = panels.get(key, {})
        if channel_id is not None:
            if previous.get("channel_id") != channel_id:
                panels[key] = {"channel_id": channel_id, "message_id": None}
                _save(guild.id, data)
            ok, result = await ensure_permanent_panel(bot, guild, profession_panel(key))
            if not ok and previous.get("channel_id") != channel_id:
                data = load_professions(guild.id)
                if previous:
                    data["panels"][key] = previous
                else:
                    data["panels"].pop(key, None)
                _save(guild.id, data)
                return result
        else:
            panels.pop(key, None)
            _save(guild.id, data)
            ok, result = True, f"{PANEL_NAMES[key]} channel cleared."

        if key != OVERVIEW and OVERVIEW in panels:
            overview_ok, overview_result = await ensure_permanent_panel(bot, guild, profession_panel(OVERVIEW))
            if not overview_ok:
                result += f" {overview_result}"

        old_channel_id = previous.get("channel_id")
        if ok and old_channel_id and old_channel_id != channel_id and previous.get("message_id"):
            try:
                channel = guild.get_channel(old_channel_id) or await guild.fetch_channel(old_channel_id)
                message = await channel.fetch_message(previous["message_id"])
                replacement = f" See <#{channel_id}>." if channel_id else ""
                await message.edit(content=f"{PANEL_NAMES[key]} has moved or been disabled.{replacement}", embed=None, view=None)
                if message.pinned:
                    await message.unpin(reason="Profession directory moved")
            except discord.NotFound:
                pass
            except discord.HTTPException:
                result += " I could not retire the previous post."
        return result
