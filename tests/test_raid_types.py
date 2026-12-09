import unittest
from unittest.mock import patch

from constants.raid_types import RAID_TYPES, raid_group_keys, raid_type_label
from logic.embed.comp_embed import build_comp_embed
from logic.embed.signup_embed import build_signup_embed
from services.comp.comp_control_service import _add_signed_player, _remove_user_from_comp_lists
from services.comp.roster_comp_service import analyze_roster_comp
from services.raid.raid_lifecycle_service import build_next_recurring_signup
from services.raid.raid_template_service import (
    build_raid_data_from_template,
    overwrite_template,
    save_template,
)
from views.raid_builder.raid_builder_helpers import RaidDraft, build_signup_from_raid_data
from views.raid_builder.raid_builder_steps import RaidStep, build_raid_step
from views.raid_builder.raid_builder_view import RaidBuilderView
from views.signup.comp.comp_control_view import CompControlView, CompPlayerSelect


class RaidTypeTests(unittest.TestCase):
    def test_raid_builder_requires_a_raid_type_before_posting(self):
        ok, signup, error = build_signup_from_raid_data(123, {})
        self.assertFalse(ok)
        self.assertIsNone(signup)
        self.assertEqual(error, "Select a raid before posting.")

    @patch("services.raid.raid_template_service.save_guild_templates")
    @patch("services.raid.raid_template_service.get_guild_templates")
    def test_template_preserves_raid_type_on_save_and_overwrite(self, load, save):
        load.return_value = []
        self.assertTrue(save_template(123, "Sundays", {"raid_type": "hyjal_summit"}))
        templates = save.call_args.args[1]
        load.return_value = templates
        self.assertEqual(
            build_raid_data_from_template(123, 456, "Sundays", "2026-12-20")["raid_type"],
            "hyjal_summit",
        )
        self.assertTrue(overwrite_template(123, "Sundays", {"raid_type": "onyxias_lair"}))
        self.assertEqual(save.call_args.args[1][0]["raid_type"], "onyxias_lair")

    @patch("services.raid.raid_lifecycle_service.build_signup_payload")
    def test_recurring_raid_copies_raid_type(self, build):
        build.return_value = {}
        build_next_recurring_signup(
            {
                "guild_id": 123,
                "channel_id": 456,
                "recurring_interval_days": 7,
                "raid_type": "onyxias_lair",
            },
            now_ts=1797000000,
        )
        self.assertEqual(build.call_args.kwargs["raid_type"], "onyxias_lair")

    def test_all_signup_themes_fit_a_full_onyxia_roster(self):
        users = {
            str(index): {
                "class": "Mage", "name": f"Raider {index:02}",
                "role": "Ranged", "spec": "Fire", "status": "sign",
            }
            for index in range(40)
        }
        for theme in ("classic", "compact", "split_by_class"):
            with self.subTest(theme=theme):
                embed = build_signup_embed(
                    "Onyxia’s Lair", "Sunday raid",
                    {"raid_type": "onyxias_lair", "signup_theme": theme, "users": users},
                )
                text = str(embed.to_dict())
                self.assertIn("40/40", text)
                self.assertIn("Raider 39", text)
                self.assertTrue(all(len(field.value) <= 1024 for field in embed.fields))
                self.assertLessEqual(len(embed), 6000)
        self.assertTrue(all(entry["status"] == "sign" for entry in users.values()))

    def test_role_columns_place_healers_under_tanks_and_keep_other_statuses_below(self):
        for raid_type, (_, size) in RAID_TYPES.items():
            with self.subTest(raid_type=raid_type):
                names = {"Tank": "TankOne", "Healer": "HealerOne", "Melee": "MeleeOne", "Ranged": "RangedOne"}
                users = {
                    str(index): {"name": name, "role": role, "status": "sign"}
                    for index, (role, name) in enumerate(names.items())
                }
                for index in range(len(users), size):
                    users[str(index)] = {"name": f"Ranged {index}", "role": "Ranged", "status": "sign"}
                users["99"] = {"name": "AwayOne", "status": "absence"}
                embed = build_signup_embed("Raid", "", {"raid_type": raid_type, "users": users})
                tank, melee, ranged = embed.fields[6:9]
                self.assertNotIn("Signed Players", [field.name for field in embed.fields])
                self.assertIn("__Tank__ (1)", tank.name)
                self.assertIn("__Healer__ (1)", tank.value)
                self.assertLess(tank.value.index("TankOne"), tank.value.index("HealerOne"))
                self.assertIn("MeleeOne", melee.value)
                self.assertIn(f"Ranged {size - 1}", ranged.value)
                self.assertTrue(all(field.inline for field in (tank, melee, ranged)))
                self.assertTrue(all(field.value.endswith("\n\u200b") for field in (tank, melee, ranged)))
                self.assertIn("AwayOne", embed.fields[-1].value)
                self.assertFalse(embed.fields[-1].inline)

    def test_class_groups_keep_global_signup_numbers_when_status_changes(self):
        users = {
            "99": {"status": "sign", "role": "Ranged", "class": "Warlock", "spec": "Demonology", "name": "WarlockOne", "timestamp": 1},
            "21": {"status": "sign", "role": "Ranged", "class": "Mage", "name": "MageOne", "timestamp": 2},
            "87": {"status": "sign", "role": "Ranged", "class": "Warlock", "spec": "Affliction", "name": "WarlockTwo", "timestamp": 3},
            "47": {"status": "late", "role": "Tank", "class": "Druid", "name": "TankOne", "timestamp": 4},
            "16": {"status": "sign", "role": "Ranged", "class": "Warlock", "spec": "Demonology", "name": "WarlockThree", "timestamp": 5},
        }
        signup = {"raid_type": "barrow_deeps", "users": users}
        embed = build_signup_embed("Raid", "", signup)
        ranged = embed.fields[8].value.splitlines()
        self.assertTrue(ranged[0].endswith("`2` MageOne"))
        self.assertTrue(ranged[1].endswith("`3` WarlockTwo"))
        self.assertTrue(ranged[2].endswith("`1` WarlockOne"))
        self.assertTrue(ranged[3].endswith("`5` WarlockThree"))
        self.assertEqual(embed.fields[-1].value, "`4` TankOne")

        users["99"].update(status="late", timestamp=5)
        embed = build_signup_embed("Raid", "", signup)
        self.assertTrue(embed.fields[8].value.splitlines()[1].endswith("`3` WarlockTwo"))
        self.assertIn("`1` WarlockOne", embed.fields[-1].value)

    def test_comp_displays_only_late_below_the_groups(self):
        comp = {
            "raid_type": "barrow_deeps",
            "bench_players": [("1", {"name": "Benched"})],
            "late_players": [("2", {"name": "RunningLate"})],
            "tentative_players": [("3", {"name": "Tentative"})],
            "absence_players": [("4", {"name": "Absent"})],
        }
        embed = build_comp_embed(comp)
        self.assertEqual([field.name for field in embed.fields[:4]], ["Raid", "Group 1", "Group 2", "\u200b"])
        self.assertTrue(embed.fields[-1].name.endswith("Late (1)"))
        self.assertEqual(embed.fields[-1].value, "RunningLate")
        self.assertEqual(len(embed.fields), 5)

    def test_hunter_specs_and_warriors_stay_together_within_their_roles(self):
        roster = [
            ("Warrior", "Fury", "Melee", "FuryOne"),
            ("Rogue", "Combat", "Melee", "CombatOne"),
            ("Warrior", "Arms", "Melee", "ArmsOne"),
            ("Hunter", "Marksmanship", "Ranged", "MarksOne"),
            ("Hunter", "Beast Mastery", "Ranged", "BeastOne"),
            ("Hunter", "Marksmanship", "Ranged", "MarksTwo"),
        ]
        users = {
            str(index): {"class": wow_class, "spec": spec, "role": role, "name": name, "status": "sign"}
            for index, (wow_class, spec, role, name) in enumerate(roster, 1)
        }
        embed = build_signup_embed("Raid", "", {"raid_type": "hyjal_summit", "users": users})
        melee, ranged = (field.value.splitlines() for field in embed.fields[7:9])
        self.assertEqual([line.split()[-1] for line in melee], ["CombatOne", "ArmsOne", "FuryOne"])
        self.assertEqual([line.split()[-1] for line in ranged], ["BeastOne", "MarksOne", "MarksTwo"])

    @patch("services.comp.roster_comp_service.load_signups")
    def test_large_comps_fill_parties_and_bench_overflow(self, load):
        users = {
            str(index): {"role": "Ranged", "status": "sign", "timestamp": index}
            for index in range(42)
        }
        for raid_type in ("hyjal_summit", "onyxias_lair"):
            with self.subTest(raid_type=raid_type):
                size = RAID_TYPES[raid_type][1]
                load.return_value = {"1": {"raid_type": raid_type, "users": users}}
                status, result = analyze_roster_comp("1")
                self.assertEqual(status, "ready")
                comp = result["comp_data"]
                keys = raid_group_keys(raid_type)
                self.assertEqual([len(comp[key]) for key in keys], [5] * (size // 5))
                self.assertEqual(
                    [user_id for key in keys for user_id, _ in comp[key]],
                    list(map(str, range(size))),
                )
                self.assertEqual(len(comp["bench_players"]), 42 - size)
                self.assertIn(raid_type_label(raid_type), str(build_comp_embed(comp).to_dict()))

                _remove_user_from_comp_lists(comp, str(size - 1))
                _remove_user_from_comp_lists(comp, str(size))
                _add_signed_player(comp, str(size), users[str(size)])
                self.assertEqual(comp[keys[-1]][-1][0], str(size))
                self.assertEqual(len(comp["selected_players"]), size)


class RaidTypeViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_raid_selector_opens_first_and_overview_actions_share_a_row(self):
        draft = RaidDraft(123, 456, {"raid_type": "hyjal_summit"})
        content, first_step = build_raid_step(draft, RaidStep.RAID)
        self.assertIn("Step 1 of 6", content)
        selector = first_step.select
        self.assertEqual([option.value for option in selector.options], list(RAID_TYPES))
        self.assertEqual([option.value for option in selector.options if option.default], ["hyjal_summit"])
        view = RaidBuilderView(draft, existing_template_name="Sunday")
        action_labels = [item.label for item in view.children if item.row == 2]
        self.assertEqual(action_labels, ["Save Template", "Post Raid", "Back", "Cancel"])
        self.assertEqual(len(view.to_components()), 4)

    @patch("views.signup.comp.comp_control_view.get_comp_control_players")
    async def test_comp_control_reaches_players_on_second_page(self, load):
        load.return_value = [{"name": f"Raider {index}", "user_id": str(index)} for index in range(40)]
        view = CompControlView("123", player_offset=25)
        selector = next(item for item in view.children if isinstance(item, CompPlayerSelect))
        self.assertEqual([option.value for option in selector.options], list(map(str, range(25, 40))))
