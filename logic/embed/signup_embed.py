import discord
from constants.raid_types import raid_type_label
from logic.embed.raid_embed_limits import fit_raid_embed_fields

from logic.embed.signup_themes.classic import build_classic_signup_embed
from logic.embed.signup_themes.compact import build_compact_signup_embed
from logic.embed.signup_themes.split_by_class import build_split_by_class_signup_embed


DEFAULT_SIGNUP_THEME = "classic"


def get_signup_theme(signup: dict) -> str:
    return (
        signup.get("signup_theme")
        or signup.get("theme")
        or DEFAULT_SIGNUP_THEME
    )


def build_signup_embed(title: str, description: str, signup: dict) -> discord.Embed:
    theme = get_signup_theme(signup)
    raid_label = raid_type_label(signup.get("raid_type"))
    if raid_label:
        description = f"**{raid_label}**\n\n{description}".rstrip()

    if theme == "compact":
        embed = build_compact_signup_embed(title, description, signup)
    elif theme == "split_by_class":
        embed = build_split_by_class_signup_embed(title, description, signup)
    else:
        embed = build_classic_signup_embed(title, description, signup)

    if raid_label:
        fit_raid_embed_fields(embed)
    return embed
