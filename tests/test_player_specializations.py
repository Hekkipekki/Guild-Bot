import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from data.character_store import get_user_characters
from data.signup_store import load_signups
from logic.embed.signup_embed import build_signup_embed
from logic.player_specializations import spec_choices
from services.comp.comp_control_service import get_comp_control_players
from services.raid.raid_control_service import change_player_spec
from views.spec_select import selected_spec_and_role, spec_options


class PlayerSpecializationTests(unittest.TestCase):
    def test_survival_is_melee_in_new_and_existing_signups(self):
        self.assertIn(("Survival", "Melee"), spec_choices("Hunter"))
        option = next(option for option in spec_options(spec_choices("Hunter")) if option.label == "Survival")
        self.assertEqual(option.description, "Role: Melee DPS")
        self.assertIn(("Marksmanship", "Ranged"), spec_choices("Hunter"))
        self.assertIn(("Beast Mastery", "Ranged"), spec_choices("Hunter"))
        survival = {"name": "Survival Player", "class": "Hunter", "spec": "Survival", "role": "Ranged", "status": "sign"}
        marksman = {**survival, "name": "Marksman Player", "spec": "Marksmanship"}
        signup = {"guild_id": "1", "raid_type": "barrow_deeps", "users": {"10": survival, "20": marksman}}
        old_comp = {"raid_type": "barrow_deeps", "group_1": [["30", survival]]}
        with tempfile.TemporaryDirectory() as temp_dir:
            guild_dir = Path(temp_dir) / "1"
            guild_dir.mkdir()
            (guild_dir / "characters.json").write_text(json.dumps({"10": [survival]}), encoding="utf-8")
            (guild_dir / "signups.json").write_text(
                json.dumps({"101": {**signup, "last_comp_data": old_comp}}), encoding="utf-8",
            )
            with patch("data.guild_data.GUILDS_ROOT", Path(temp_dir)):
                self.assertEqual(get_user_characters(1, 10)[0]["role"], "Melee")
                self.assertEqual(load_signups(1)["101"]["users"]["10"]["role"], "Melee")
                comp_player = next(player for player in get_comp_control_players("101") if player["user_id"] == "30")
                self.assertEqual(comp_player["role"], "Melee")

        embed = build_signup_embed("Test Raid", "", signup)
        melee = next(field for field in embed.fields if "__Melee__" in field.name)
        ranged = next(field for field in embed.fields if "__Ranged__" in field.name)
        self.assertIn("(1)", melee.name)
        self.assertIn("Survival Player", melee.value)
        self.assertIn("(1)", ranged.name)
        self.assertIn("Marksman Player", ranged.value)

    def test_feral_variants_share_a_specialization_and_icon(self):
        with patch.object(config, "DEV_MODE", False):
            options = spec_options(spec_choices("Druid"))

        feral_options = [option for option in options if option.label.startswith("Feral Druid")]
        self.assertEqual(
            [selected_spec_and_role(option.value) for option in feral_options],
            [("Feral Druid", "Tank"), ("Feral Druid", "Melee")],
        )
        self.assertEqual(
            [str(option.emoji) for option in feral_options],
            [config.SPEC_EMOJIS["Feral Druid"]] * 2,
        )
        for retired_class in ("Monk", "Death Knight"):
            self.assertNotIn(retired_class, config.CLASSES)
            self.assertEqual(spec_choices(retired_class), [])

    def test_saved_characters_and_signups_keep_legacy_feral_roles(self):
        guardian = {"name": "Bear", "class": "Druid", "spec": "Guardian", "role": "Tank"}
        feral = {"name": "Cat", "class": "Druid", "spec": "Feral", "role": "Melee"}
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            guild_dir = root / "1"
            guild_dir.mkdir()
            (guild_dir / "characters.json").write_text(json.dumps({"10": [guardian]}), encoding="utf-8")
            (guild_dir / "signups.json").write_text(
                json.dumps({"101": {"guild_id": "1", "users": {"10": guardian, "20": feral}}}),
                encoding="utf-8",
            )

            with patch("data.guild_data.GUILDS_ROOT", root):
                self.assertEqual(
                    get_user_characters(1, 10),
                    [{**guardian, "spec": "Feral Druid"}],
                )
                self.assertEqual(
                    load_signups(1)["101"]["users"],
                    {"10": {**guardian, "spec": "Feral Druid"}, "20": {**feral, "spec": "Feral Druid"}},
                )
                self.assertTrue(change_player_spec("101", "20", "Feral Druid", "Tank"))
                self.assertFalse(change_player_spec("101", "20", "Feral Druid", "Healer"))
                self.assertEqual(load_signups(1)["101"]["users"]["20"]["role"], "Tank")
