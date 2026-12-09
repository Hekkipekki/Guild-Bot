import asyncio
from collections import defaultdict
from functools import partial
import json
from pathlib import Path
from urllib.parse import quote

import discord

from data.guild_data import get_guild_file, read_json, write_json
from services.panels.permanent_panel_service import PermanentPanelDefinition, ensure_permanent_panel


OVERVIEW = "overview"
CATALOG = json.loads(Path(__file__).with_name("forever_recipes.json").read_text(encoding="utf-8"))
WOWHEAD_RECIPE_LINKS = json.loads(Path(__file__).with_name("wowhead_recipe_links.json").read_text(encoding="utf-8"))
WOWHEAD_FOREVER = "https://www.wowhead.com/forever"
PROFESSION_NAMES = {key: profession["name"] for key, profession in CATALOG.items()}
PANEL_NAMES = {OVERVIEW: "Professions Overview", **PROFESSION_NAMES}
_refresh_locks = defaultdict(asyncio.Lock)


def load_professions(guild_id: int) -> dict:
    data = read_json(get_guild_file(guild_id, "professions.json"), {})
    return {"panels": data.get("panels", {}), "recipes": data.get("recipes", {})}


def _save(guild_id: int, data: dict) -> None:
    write_json(get_guild_file(guild_id, "professions.json"), data)


def available_professions(panels: dict) -> list[str]:
    return [key for key in PROFESSION_NAMES if key in panels or OVERVIEW in panels]


def overview_channel_id(guild_id: int) -> int | None:
    return _channel_id(OVERVIEW, guild_id)


def change_recipes(guild_id: int, profession: str, user_id: int, changes: dict[str, bool]) -> int:
    data = load_professions(guild_id)
    if profession not in available_professions(data["panels"]):
        raise ValueError("This profession is no longer available in the server's directory.")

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


def recipe_line(recipe: str, contacts: list[str], limit: int = 6, *, link: bool = False) -> str:
    names = " ".join(f"<@{member}>" for member in contacts[:limit])
    if len(contacts) > limit:
        names += f" +{len(contacts) - limit} more"
    label = discord.utils.escape_markdown(recipe)
    if link:
        target = WOWHEAD_RECIPE_LINKS.get(recipe, f"search?q={quote(recipe, safe='')}")
        label = f"[{label}]({WOWHEAD_FOREVER}/{target})"
    return f"**{label}** · {names or 'No crafter listed'}"


def _recipe_groups(profession: str, recipes: dict, *, link: bool = False) -> dict[str, list[str]]:
    categories = defaultdict(list)
    for recipe, category in sorted(CATALOG[profession]["recipes"].items(), key=lambda item: item[0].casefold()):
        contacts = recipes.get(recipe)
        if contacts:
            categories[category].append(recipe_line(recipe, contacts, limit=4, link=link))
    return categories


def build_profession_embed(guild_id: int, key: str) -> discord.Embed:
    data = load_professions(guild_id)
    embed = discord.Embed(title=PANEL_NAMES[key], color=discord.Color.purple())
    groups = _recipe_groups(key, data["recipes"].get(key, {}))
    blocks = [f"**{category}**\n" + "\n".join(lines) for category, lines in groups.items()]
    empty = "No crafters listed yet. Open the catalog to find a recipe or list one you can make."
    footer = "Open **Find or List Recipes** for the full catalog and crafter directory."
    lines = []
    length = 0
    for line in "\n\n".join(blocks).splitlines():
        if length + len(line) + 1 > 3750:
            lines.append("… More recipes in the catalog below.")
            break
        lines.append(line)
        length += len(line) + 1
    embed.description = ("\n".join(lines) or empty) + f"\n\n{footer}"
    embed.url = CATALOG[key]["url"]
    return embed


def build_overview_pages(data: dict) -> list[str]:
    pages = ["# Professions Overview"]
    panels = data["panels"]
    directory = data["recipes"]
    for key, name in PROFESSION_NAMES.items():
        groups = _recipe_groups(key, directory.get(key, {}), link=True)
        if not groups and key not in panels:
            continue
        heading = f"## {name}"
        if key in panels:
            heading += f" · <#{panels[key]['channel_id']}>"
        category_blocks = [
            (f"**{category}**\n", [f"- {line}" for line in lines])
            for category, lines in groups.items()
        ] or [("", ["-# No recipes listed yet."])]
        section_start = f"\n\n{heading}\n"
        for category_heading, lines in category_blocks:
            prefix = section_start + category_heading
            for line in lines:
                if len(pages[-1]) + len(prefix) + len(line) > 2000:
                    pages.append(f"{heading}\n{category_heading}{line}")
                else:
                    pages[-1] += prefix + line
                prefix = "\n"
            section_start = "\n\n"
    if len(pages) == 1 and pages[0] == "# Professions Overview":
        pages[0] += "\n\nNo crafters listed yet. Use the controls below to add your first recipes."
    return pages


async def _fetch_panel_message(channel, message_id: int | None):
    if message_id:
        try:
            return await channel.fetch_message(message_id)
        except discord.NotFound:
            pass
    return None


async def _remove_panel_messages(channel, message_ids) -> bool:
    failed = False
    for message_id in message_ids:
        if not message_id:
            continue
        try:
            message = await _fetch_panel_message(channel, message_id)
            if message:
                await message.delete()
        except discord.HTTPException:
            failed = True
    return not failed


async def _refresh_profession_overview(guild, *, bump: bool = False) -> tuple[bool, str]:
    from views.professions.profession_view import ProfessionPublicView

    data = load_professions(guild.id)
    panel = data["panels"][OVERVIEW]
    channel_id = panel["channel_id"]
    old_pages = [panel.get("message_id"), *panel.get("extra_message_ids", [])]
    old_controls = panel.get("controls_message_id")
    new_messages = []
    overview = []
    mentions = discord.AllowedMentions.none()
    result = "Professions Overview updated."
    try:
        channel = guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)
        for index, content in enumerate(build_overview_pages(data)):
            # Recreate the rest in order if a page is missing.
            message = None
            if not bump and index < len(old_pages) and not new_messages:
                message = await _fetch_panel_message(channel, old_pages[index])
            if message is None:
                message = await channel.send(content, allowed_mentions=mentions, suppress_embeds=True)
                new_messages.append(message.id)
            else:
                await message.edit(content=content, embed=None, view=None, allowed_mentions=mentions, suppress=True)
            overview.append(message)

        if not overview[0].pinned:
            try:
                await overview[0].pin(reason="Guild profession directory")
            except discord.HTTPException:
                result += " The bot could not pin this message. Check its Pin Messages permission."
        controls = None if new_messages else await _fetch_panel_message(channel, old_controls)
        if controls is None:
            controls = await channel.send(
                "**Crafting directory**\nFind a crafter or list the recipes you can make.",
                view=ProfessionPublicView(OVERVIEW),
                allowed_mentions=mentions,
            )
            new_messages.append(controls.id)
    except discord.HTTPException:
        if new_messages:
            await _remove_panel_messages(channel, new_messages)
        return False, "Could not publish the Professions Overview. Check the bot's channel permissions."

    overview_ids = [message.id for message in overview]
    data = load_professions(guild.id)
    data["panels"][OVERVIEW].update(
        message_id=overview_ids[0], extra_message_ids=overview_ids[1:], controls_message_id=controls.id,
    )
    _save(guild.id, data)
    obsolete = set([*old_pages, old_controls]) - set([*overview_ids, controls.id])
    cleanup_ok = await _remove_panel_messages(channel, obsolete)
    if not cleanup_ok:
        result += " I could not remove some obsolete overview messages."
    return True, result


async def restore_profession_overview(guild) -> tuple[bool, str] | None:
    async with _refresh_locks[guild.id]:
        if OVERVIEW in load_professions(guild.id)["panels"]:
            return await _refresh_profession_overview(guild)
    return None


async def bump_profession_overview(guild, channel_id: int) -> None:
    async with _refresh_locks[guild.id]:
        if overview_channel_id(guild.id) == channel_id:
            ok, result = await _refresh_profession_overview(guild, bump=True)
            if not ok:
                print(f"[Professions Overview] {guild.name}: {result}")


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
    return tuple(profession_panel(key) for key in PROFESSION_NAMES if key in panels)


async def refresh_professions(bot, guild, profession: str) -> list[str]:
    errors = []
    async with _refresh_locks[guild.id]:
        panels = load_professions(guild.id)["panels"]
        keys = (OVERVIEW,) if profession == OVERVIEW else (profession, OVERVIEW)
        for key in keys:
            if key in panels:
                if key == OVERVIEW:
                    ok, message = await _refresh_profession_overview(guild)
                else:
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
            if key == OVERVIEW:
                ok, result = await _refresh_profession_overview(guild)
            else:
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
            overview_ok, overview_result = await _refresh_profession_overview(guild)
            if not overview_ok:
                result += f" {overview_result}"

        old_channel_id = previous.get("channel_id")
        if ok and old_channel_id and old_channel_id != channel_id and previous.get("message_id"):
            try:
                channel = guild.get_channel(old_channel_id) or await guild.fetch_channel(old_channel_id)
                message = await _fetch_panel_message(channel, previous["message_id"])
                if message:
                    replacement = f" See <#{channel_id}>." if channel_id else ""
                    await message.edit(content=f"{PANEL_NAMES[key]} has moved or been disabled.{replacement}", embed=None, view=None)
                    if message.pinned:
                        await message.unpin(reason="Profession directory moved")
                if key == OVERVIEW and not await _remove_panel_messages(
                    channel, [*previous.get("extra_message_ids", []), previous.get("controls_message_id")],
                ):
                    result += " I could not remove some previous overview messages."
            except discord.HTTPException:
                result += " I could not retire the previous post."
        return result
