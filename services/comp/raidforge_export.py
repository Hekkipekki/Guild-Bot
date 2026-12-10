import base64
import gzip
import json

from constants.raid_types import PARTY_SIZE, raid_group_keys
from logic.player_specializations import normalize_player_spec, spec_roles


RAIDFORGE_URL = "https://raidforge-forever.netlify.app/"
ROLE_CODES = {"Tank": "t", "Healer": "h", "Melee": "m", "Ranged": "r"}


def _export_member(player: dict) -> list[str] | None:
    player = normalize_player_spec(player)
    wow_class = player.get("class") or ""
    spec = player.get("spec") or ""
    spec = {"Enmhancement": "Enhancement", "Sublety": "Subtlety", "BeastMastery": "Beast Mastery"}.get(spec, spec)
    roles = spec_roles(wow_class, spec)
    role = player.get("role")
    if len(roles) == 1:
        role = roles[0]
    if role not in roles or role not in ROLE_CODES:
        return None

    tree = spec.lower().removesuffix(wow_class.lower()).strip().replace(" ", "_")
    spec_id = f"{tree}_{wow_class.lower()}"
    name = (player.get("name") or player.get("display_name") or "").strip()[:40]
    return [spec_id, ROLE_CODES[role], name]


def build_raidforge_comp_url(comp_data: dict, *, legacy_survival: bool = False) -> str | None:
    group_keys = raid_group_keys(comp_data.get("raid_type"))
    groups = [
        [_export_member(player) for _, player in comp_data.get(key, [])[:PARTY_SIZE]]
        for key in group_keys
    ]
    if not any(member for group in groups for member in group):
        return None
    if legacy_survival:
        for group in groups:
            for member in group:
                if member and member[0] == "survival_hunter":
                    member[1] = "r"

    payload = {"v": 1, "size": len(groups) * PARTY_SIZE, "groups": groups}
    if raid_id := comp_data.get("raid_id"):
        payload["raid"] = str(raid_id)
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = base64.urlsafe_b64encode(gzip.compress(encoded, mtime=0)).decode("ascii").rstrip("=")
    return f"{RAIDFORGE_URL}#comp={compressed}"


def posted_raidforge_url(raid_id: str, comp_data: dict) -> str | None:
    comp = {**comp_data, "raid_id": raid_id}
    current_url = build_raidforge_comp_url(comp)
    original_url = comp_data.get("raidforge_original_url")
    synced_roster = comp_data.get("raidforge_synced_roster")
    if original_url and synced_roster:
        if synced_roster == current_url or synced_roster == build_raidforge_comp_url(comp, legacy_survival=True):
            return original_url
    # Previously posted links are also keys for saved RaidForge layouts.
    if any(
        entry.get("class") == "Hunter" and entry.get("spec") == "Survival" and entry.get("role") == "Ranged"
        for key in raid_group_keys(comp_data.get("raid_type")) for _, entry in comp_data.get(key, [])[:PARTY_SIZE]
    ):
        return build_raidforge_comp_url(comp, legacy_survival=True)
    return current_url
