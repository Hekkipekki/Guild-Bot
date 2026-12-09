from __future__ import annotations
from utils.localization import tr


def get_player_display_name(player: dict) -> str:
    return (
        (player.get("name") or "").strip()
        or (player.get("display_name") or "").strip()
        or tr("Unknown")
    )