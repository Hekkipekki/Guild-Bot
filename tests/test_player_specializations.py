import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from data.character_store import get_user_characters
from data.signup_store import load_signups
from logic.player_specializations import spec_choices
from services.raid.raid_control_service import change_player_spec
from views.spec_select import selected_spec_and_role, spec_options


class PlayerSpecializationTests(unittest.TestCase):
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
