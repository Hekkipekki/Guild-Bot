from pathlib import Path

# ============================================================
# Application config
# ============================================================
# Runtime/app-level settings belong here.
# Local/live secrets and environment flags belong in secrets_local.py.
#
# Local DEV secrets_local.py:
#   TOKEN = "DEV_TOKEN"
#   DEV_MODE = True
#   TEST_GUILD_ID = 123456789123456789
#
# PebbleHost LIVE secrets_local.py:
#   TOKEN = "LIVE_TOKEN"
#   DEV_MODE = False
#   TEST_GUILD_ID = None
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

try:
    from secrets_local import TOKEN
except ImportError:
    TOKEN = None

try:
    from secrets_local import DEV_MODE
except ImportError:
    DEV_MODE = False

try:
    from secrets_local import TEST_GUILD_ID
except ImportError:
    TEST_GUILD_ID = None


CLASSES = [
    "Warrior",
    "Druid",
    "Paladin",
    "Priest",
    "Mage",
    "Warlock",
    "Hunter",
    "Rogue",
    "Shaman",
]

FERAL_DRUID = "Feral Druid"

CLASS_SPECS = {
    "Warrior": {
        "Arms": "Melee",
        "Fury": "Melee",
        "ProtectionWarrior": "Tank",
    },
    "Druid": {
        "Balance": "Ranged",
        FERAL_DRUID: ("Tank", "Melee"),
        "RestorationDruid": "Healer",
    },
    "Paladin": {
        "HolyPaladin": "Healer",
        "ProtectionPaladin": "Tank",
        "Retribution": "Melee",
    },
    "Priest": {
        "Discipline": "Healer",
        "HolyPriest": "Healer",
        "Shadow": "Ranged",
    },
    "Mage": {
        "Arcane": "Ranged",
        "Fire": "Ranged",
        "Frost": "Ranged",
    },
    "Warlock": {
        "Affliction": "Ranged",
        "Demonology": "Ranged",
        "Destruction": "Ranged",
    },
    "Hunter": {
        "Beast Mastery": "Ranged",
        "Marksmanship": "Ranged",
        "Survival": "Ranged",
    },
    "Rogue": {
        "Assassination": "Melee",
        "Combat": "Melee",
        "Subtlety": "Melee",
    },
    "Shaman": {
        "Elemental": "Ranged",
        "Enhancement": "Melee",
        "RestorationShaman": "Healer",
    },
}

ROLE_LIMITS = {
    "Tank": 2,
    "Healer": 3,
    "DPS": 9,
}

SPEC_EMOJIS = {
    "Balance": "<:ff_druid_balance:1579912742419173551>",
    FERAL_DRUID: "<:ff_druid_feral:1579912745250332795>",
    "RestorationDruid": "<:ff_druid_restoration:1579912748018442350>",
    "Beast Mastery": "<:ff_hunter_beast_mastery:1579912764451725473>",
    "BeastMastery": "<:ff_hunter_beast_mastery:1579912764451725473>",
    "Marksmanship": "<:ff_hunter_marksmanship:1579912766360129547>",
    "Survival": "<:ff_hunter_survival:1579912768071667713>",
    "Arcane": "<:ff_mage_arcane:1579912770038534335>",
    "Fire": "<:ff_mage_fire:1579912772144201748>",
    "Frost": "<:ff_mage_frost:1579912773830184960>",
    "HolyPaladin": "<:ff_paladin_holy:1579912775449321522>",
    "ProtectionPaladin": "<:ff_paladin_protection:1579912777559183461>",
    "Retribution": "<:ff_paladin_retribution:1579912780050464788>",
    "Discipline": "<:ff_priest_discipline:1579912781984178256>",
    "HolyPriest": "<:ff_priest_holy:1579912783728869446>",
    "Shadow": "<:ff_priest_shadow:1579912785301610648>",
    "Assassination": "<:ff_rogue_assassination:1579912787000434729>",
    "Combat": "<:ff_rogue_combat:1579912788925481002>",
    "Subtlety": "<:ff_rogue_subtlety:1579912791064842370>",
    "Sublety": "<:ff_rogue_subtlety:1579912791064842370>",
    "Elemental": "<:ff_shaman_elemental:1579912793606586489>",
    "Enhancement": "<:ff_shaman_enhancement:1579912795594432722>",
    "Enmhancement": "<:ff_shaman_enhancement:1579912795594432722>",
    "RestorationShaman": "<:ff_shaman_restoration:1579912797624598568>",
    "Affliction": "<:ff_warlock_affliction:1579912799428018370>",
    "Demonology": "<:ff_warlock_demonology:1579912801483235328>",
    "Destruction": "<:ff_warlock_destruction:1579912803307888770>",
    "Arms": "<:ff_warrior_arms:1579912805295989009>",
    "Fury": "<:ff_warrior_fury:1579912808873599067>",
    "ProtectionWarrior": "<:ff_warrior_protection:1579912810870210560>",
}

CLASS_EMOJIS = {
    "Warrior": "<:ff_class_warrior:1579912740850639029>",
    "Druid": "<:ff_class_druid:1579912724580671598>",
    "Paladin": "<:ff_class_paladin:1579912731216060437>",
    "Priest": "<:ff_class_priest:1579912733376118936>",
    "Mage": "<:ff_class_mage:1579912728351342725>",
    "Warlock": "<:ff_class_warlock:1579912738870792344>",
    "Hunter": "<:ff_class_hunter:1579912726409642024>",
    "Rogue": "<:ff_class_rogue:1579912735087403259>",
    "Shaman": "<:ff_class_shaman:1579912736731832481>",
}

SUMMARY_EMOJIS = {
    "Countdown": "<:Countdown:1482050770453921883>",
    "Absence": "<:Absence:1482050771800555640>",
    "Signups": "<:Signups:1482050773616693449>",
    "DPS": "<:DPS:1482050775311192187>",
    "Melee": "<:raid_melee:1580001599168839812>",
    "Ranged": "<:raid_ranged:1580001601094025277>",
    "Tank": "<:raid_tank:1580001602880798852>",
    "Healer": "<:raid_healer:1580001605279817788>",
    "Tentative": "<:Tentative:1482050766704349334>",
    "Late": "<:Late:1482050767803121755>",
    "Calendar": "<:Calendar:1482050769015537794>",
    "Bench": "<:Bench:1482050765278412942>",
}

BUTTON_EMOJIS = {
    "sign": "<:Sign:1482050762912825414>",
    "late": "<:Late:1482050767803121755>",
    "note": "<:Signups:1482050773616693449>",
    "bench": "<:Bench:1482050765278412942>",
    "tentative": "<:Tentative:1482050766704349334>",
    "absence": "<:Absence:1482050771800555640>",
    "config": "<:Config:1482050761507471390>",
    "leave": "<:Leave:1482050763973988392>",
    "create_raid": "<:create_raid:1482050739625787581>",
    "create_template": "<:create_template:1482050738342461510>",
    "submit_raid": "<:submit_raid:1482050736840900701>",
    "cancel_raid": "<:cancel_raid:1482050734672314518>",
    "spec": "<:Config:1482050761507471390>",
    "attendance": "<:create_template:1482050738342461510>",
    "comp": "<:create_raid:1482050739625787581>",
}
