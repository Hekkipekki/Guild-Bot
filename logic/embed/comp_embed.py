import discord
import config
from constants.raid_types import display_raid_title, raid_group_keys, raid_type_label
from logic.embed.raid_embed_limits import fit_raid_embed_fields
from utils.emoji_helpers import get_spec_emoji_text
from utils.localization import tr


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
    raid_type = comp_data.get("raid_type")
    title = display_raid_title(comp_data.get("title") or tr("Raid Comp"), raid_type)
    description = comp_data.get("description") or ""
    if raidforge_url:
        link = tr("[Comp · Open in Raid Forge]({0})", raidforge_url)
        remaining = 4096 - len(link) - 2
        if len(description) > remaining:
            description = description[:remaining - 1].rstrip() + "…"
        description = f"{description}\n\n{link}" if description else link
    leader = comp_data.get("leader", "")
    if leader in {"Raid Leader", "Raidledare"}:
        leader = tr("Raid Leader")
    start_ts = comp_data.get("start_ts")

    summary_emojis = getattr(config, "SUMMARY_EMOJIS", {})
    late_icon = summary_emojis.get("Late", "⏰")

    embed = discord.Embed(
        title=title,
        description=description,
        color=discord.Color.purple(),
    )

    if leader:
        embed.add_field(name=tr("Leader"), value=f"🏳️ {leader}", inline=False)

    if start_ts:
        embed.add_field(name=tr("Date"), value=f"<t:{start_ts}:D>", inline=True)
        embed.add_field(name=tr("Time"), value=f"<t:{start_ts}:t>", inline=True)
        embed.add_field(name=tr("Countdown"), value=f"<t:{start_ts}:R>", inline=True)

    raid_label = raid_type_label(raid_type)
    if raid_label:
        embed.add_field(name="Raid", value=display_raid_title(raid_label, raid_type), inline=False)

    for index, key in enumerate(raid_group_keys(raid_type), 1):
        embed.add_field(
            name=tr("Group {0}", index),
            value=_group_value(comp_data.get(key, [])),
            inline=True,
        )

    late_players = comp_data.get("late_players", [])
    if late_players:
        embed.add_field(name="\u200b", value="\u200b", inline=False)
        embed.add_field(name=tr("{0} Late ({1})", late_icon, len(late_players)), value=_group_value(late_players), inline=False)

    embed.set_footer(text=tr("Composition Tool"))
    if raid_label:
        fit_raid_embed_fields(embed)
    return embed
