RAID_TYPES = {
    "barrow_deeps": ("Barrow Deeps", 10),
    "hyjal_summit": ("Hyjal Summit", 20),
    "onyxias_lair": ("Onyxia’s Lair", 40),
}
PARTY_SIZE = 5


def raid_group_keys(raid_type: str | None) -> list[str]:
    size = RAID_TYPES.get(raid_type, ("", 10))[1]
    return [f"group_{number}" for number in range(1, size // PARTY_SIZE + 1)]


def raid_type_label(raid_type: str | None) -> str | None:
    raid = RAID_TYPES.get(raid_type)
    if raid is None:
        return None

    name, size = raid
    return f"{name} ({size} players)"
