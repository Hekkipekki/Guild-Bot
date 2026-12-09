import discord
from config import FERAL_DRUID

from utils.emoji_helpers import parse_spec_emoji
from utils.localization import tr


def spec_options(choices: list[tuple[str, str]]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=spec_label(spec, role),
            value=f"{spec}|{role}",
            description=tr("Role: {0}", role_label(role)),
            emoji=parse_spec_emoji(spec),
        )
        for spec, role in choices
    ]


def role_label(role: str) -> str:
    return f"{role} DPS" if role in ("Melee", "Ranged") else role


def spec_label(spec: str, role: str) -> str:
    return f"{spec} ({role_label(role)})" if spec == FERAL_DRUID and role else spec


def selected_spec_and_role(value: str) -> tuple[str, str]:
    spec, role = value.rsplit("|", 1)
    return spec, role
