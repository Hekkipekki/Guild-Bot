import discord
import config
from constants.raid_types import raid_group_keys, raid_type_label
from logic.embed.raid_embed_limits import fit_raid_embed_fields
from utils.emoji_helpers import get_spec_emoji_text


def _player_line(user_id: str, entry: dict) -> str:
    name = (entry.get("name") or "").strip()
    if not name:
        name = (entry.get("display_name") or "").strip()

    if not name:
        name = f"<@{user_id}>"

    spec = entry.get("spec", "")
    emoji = get_spec_emoji_text(spec)

    return f"{emoji} {name}".strip() if emoji else name


def _group_value(players: list[tuple[str, dict]]) -> str:
    if not players:
        return "-"

    return "\n".join(_player_line(user_id, entry) for user_id, entry in players)


def build_comp_embed(comp_data: dict, *, raidforge_url: str | None = None) -> discord.Embed:
    title = comp_data.get("title", "Raid Comp")
    description = comp_data.get("description") or ""
    if raidforge_url:
        link = f"[Comp · Open in Raid Forge]({raidforge_url})"
        remaining = 4096 - len(link) - 2
        if len(description) > remaining:
            description = description[:remaining - 1].rstrip() + "…"
        description = f"{description}\n\n{link}" if description else link
    leader = comp_data.get("leader", "")
    start_ts = comp_data.get("start_ts")

    summary_emojis = getattr(config, "SUMMARY_EMOJIS", {})
    late_icon = summary_emojis.get("Late", "⏰")

    embed = discord.Embed(
        title=title,
        description=description,
        color=discord.Color.purple(),
    )

    if leader:
        embed.add_field(name="Leader", value=f"🏳️ {leader}", inline=False)

    if start_ts:
        embed.add_field(name="Date", value=f"<t:{start_ts}:D>", inline=True)
        embed.add_field(name="Time", value=f"<t:{start_ts}:t>", inline=True)
        embed.add_field(name="Countdown", value=f"<t:{start_ts}:R>", inline=True)

    raid_type = comp_data.get("raid_type")
    raid_label = raid_type_label(raid_type)
    if raid_label:
        embed.add_field(name="Raid", value=raid_label, inline=False)

    for index, key in enumerate(raid_group_keys(raid_type), 1):
        embed.add_field(
            name=f"Group {index}",
            value=_group_value(comp_data.get(key, [])),
            inline=True,
        )

    late_players = comp_data.get("late_players", [])
    if late_players:
        embed.add_field(name="\u200b", value="\u200b", inline=False)
        embed.add_field(name=f"{late_icon} Late ({len(late_players)})", value=_group_value(late_players), inline=False)

    embed.set_footer(text="Composition Tool")
    if raid_label:
        fit_raid_embed_fields(embed)
    return embed
