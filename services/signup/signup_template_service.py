import random
import time
from config import CLASSES
from logic.player_specializations import spec_choices
from utils.localization import tr


FAKE_NAMES = [
    "Thorgrim",
    "Leafhealz",
    "Shadowzap",
    "Bonkadin",
    "Totemlord",
    "Frostzug",
    "Moonbeef",
    "Sneakstab",
    "Pyroblastz",
    "Soulrot",
    "Mendrina",
    "Bearjuice",
    "Shockbot",
    "Arrowqt",
    "Smitey",
    "Hexella",
    "Clawbert",
    "Shieldbro",
    "Dotsdot",
    "Windbonk",
    "Holytoast",
    "Darkmoo",
    "Stonepaw",
    "Critlord",
    "Glimmer",
]


def _note_for_status(status: str) -> str:
    if status == "late":
        return "Will arrive around 15 minutes late."

    if status == "tentative":
        return "Not sure yet, depends on work."

    if status == "absence":
        return "Cannot attend this raid."

    if status == "bench":
        return "Available if needed."

    return ""


def is_fake_signup_user(user_id: str) -> bool:
    return str(user_id).startswith("demo_")


def build_fake_users(raid_size: int = 10) -> dict:
    tanks, healers = {10: (2, 3), 20: (2, 4), 40: (4, 8)}[raid_size]
    choices = [(wow_class, spec, role) for wow_class in CLASSES for spec, role in spec_choices(wow_class)]
    by_role = {role: [choice for choice in choices if choice[2] == role]
               for role in ("Tank", tr("Healer"), tr("Melee"), tr("Ranged"))}
    dps_count = raid_size - tanks - healers
    melee_count = random.randint(1, dps_count - 1)
    signed = [
        ("sign", player)
        for role, count in (("Tank", tanks), (tr("Healer"), healers), (tr("Melee"), melee_count),
                            (tr("Ranged"), dps_count - melee_count))
        for player in random.choices(by_role[role], k=count)
    ]
    extra_statuses = ["late", "tentative", "absence", "bench"]
    statuses = [*extra_statuses, random.choice(extra_statuses)]
    players = [*signed, *((status, random.choice(choices)) for status in statuses)]
    random.shuffle(players)
    names = random.sample(FAKE_NAMES, len(FAKE_NAMES))
    now = time.time()
    users = {}
    for index, (status, (wow_class, spec, role)) in enumerate(players):
        cycle, name_index = divmod(index, len(names))
        name = f"{names[name_index]} {cycle + 1}" if cycle else names[name_index]
        users[f"demo_{index}"] = {
            "display_name": name, "name": name, "class": wow_class, "spec": spec, "role": role,
            "status": status, "note": _note_for_status(status), "timestamp": now + index,
        }
    return users
