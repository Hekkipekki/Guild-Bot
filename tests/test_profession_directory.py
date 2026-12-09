import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

from services.professions.profession_service import (
    CATALOG,
    OVERVIEW,
    change_recipes,
    configure_profession,
    load_professions,
    refresh_professions,
)
from services.professions.recipe_matching import match_recipes, split_recipe_list
from views.professions.profession_view import ProfessionPublicView, ProfessionRecipeView
from views.professions.recipe_match_view import RecipeMatchSelect, RecipeMatchView


class ProfessionDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_pins_and_updates_both_messages_from_member_claims(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        channels = {}
        public_messages = {}
        for channel_id, message_id in ((10, 100), (20, 200)):
            message = SimpleNamespace(id=message_id, pinned=False, edit=AsyncMock(), pin=AsyncMock())
            public_messages[channel_id] = message
            channels[channel_id] = SimpleNamespace(fetch_message=AsyncMock(return_value=message),
                                                   send=AsyncMock(return_value=message))
        guild = SimpleNamespace(id=9, get_channel=Mock(side_effect=channels.get))
        await configure_profession(None, guild, "alchemy", 10)
        await configure_profession(None, guild, OVERVIEW, 20)
        self.assertEqual(load_professions(9)["panels"]["alchemy"]["message_id"], 100)
        self.assertEqual(load_professions(9)["panels"][OVERVIEW]["message_id"], 200)
        for message in public_messages.values():
            message.pin.assert_awaited_once()
            message.pinned = True

        recipe = "Flask of Distilled Wisdom"
        self.assertEqual(change_recipes(9, "alchemy", 42, {recipe: True, "Invalid recipe": True}), 1)
        self.assertEqual(change_recipes(9, "alchemy", 42, {recipe: True}), 0)
        self.assertEqual(change_recipes(9, "alchemy", 43, {recipe: True}), 1)
        self.assertEqual(load_professions(99)["recipes"], {})
        self.assertEqual(await refresh_professions(None, guild, "alchemy"), [])
        for message in public_messages.values():
            payload = message.edit.await_args.kwargs
            self.assertIn(f"**{recipe}** · <@42> <@43>", payload["embed"].description)
            self.assertTrue(payload["view"].is_persistent())
            self.assertEqual(payload["allowed_mentions"].to_dict(), {"parse": []})

        public = ProfessionPublicView("alchemy")
        interaction = SimpleNamespace(guild_id=9, user=SimpleNamespace(id=42), message=public_messages[10],
                                      response=SimpleNamespace(send_message=AsyncMock()))
        await public.open_recipes(interaction)
        payload = interaction.response.send_message.await_args.kwargs
        self.assertTrue(payload["ephemeral"])
        view = payload["view"]
        self.assertIsInstance(view, ProfessionRecipeView)
        view.query = recipe
        view.rebuild()
        self.assertEqual(view.visible, [recipe])
        self.assertTrue(view.recipe_select.options[0].default)

        self.assertEqual(change_recipes(9, "alchemy", 42, {recipe: False}), 1)
        self.assertEqual(load_professions(9)["recipes"]["alchemy"][recipe], ["43"])

    def test_catalog_covers_requested_specializations_and_gear_guide_additions(self):
        self.assertTrue({"alchemy", "armorsmith", "weaponsmith", "axesmith", "hammersmith", "swordsmith",
                         "enchanting", "dragonscale", "elemental", "tribal", "tailoring"} <= CATALOG.keys())
        self.assertEqual(CATALOG["alchemy"]["recipes"]["Flask of Distilled Wisdom"], "Flasks")
        self.assertIn("Black Dragonscale Helm", CATALOG["leatherworking"]["recipes"])
        self.assertIn("Mooncloth Boots", CATALOG["tailoring"]["recipes"])

    def test_bulk_matching_handles_typos_shorthand_and_ambiguous_names(self):
        recipes = CATALOG["alchemy"]["recipes"]
        typed = split_recipe_list(
            "- Flask of Distiled Wisdm\n2. major mana pot; GFPP, unknown zzzz\nMAJOR MANA POT", recipes,
        )
        self.assertEqual(len(typed), 4)
        flask, mana, protection, unknown = match_recipes(typed, recipes)
        self.assertEqual(flask.suggested, "Flask of Distilled Wisdom")
        self.assertEqual(mana.suggested, "Major Mana Potion")
        self.assertEqual(set(protection.candidates), {
            "Greater Fire Protection Potion", "Greater Frost Protection Potion",
        })
        self.assertIsNone(protection.suggested)
        self.assertEqual(unknown.candidates, ())
        enchant, = match_recipes(["spell blasting"], CATALOG["enchanting"]["recipes"])
        self.assertEqual(enchant.suggested, "Enchant 2H Weapon - Spellblasting")

    async def test_bulk_review_stages_choices_without_saving_until_confirmed(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        self.enterContext(patch("services.professions.profession_service.ensure_permanent_panel",
                                new=AsyncMock(return_value=(True, "posted"))))
        guild = SimpleNamespace(id=9)
        await configure_profession(None, guild, "alchemy", 10)
        parent = ProfessionRecipeView(9, 42, "alchemy", ["alchemy"])
        interaction = SimpleNamespace(
            guild_id=9, guild=guild, user=SimpleNamespace(id=42), client=Mock(),
            response=SimpleNamespace(
                send_modal=AsyncMock(), defer=AsyncMock(), edit_message=AsyncMock(), is_done=Mock(return_value=False),
            ),
            edit_original_response=AsyncMock(),
        )
        await parent.add_by_name.callback(interaction)
        modal = interaction.response.send_modal.await_args.args[0]
        typed = "Flask of Distiled Wisdm\nGFPP\nMajor Mana Potion\nUnknown zzzz\nMighty Rage Potion"
        with patch.object(type(modal.names), "value", new_callable=PropertyMock, return_value=typed):
            await modal.on_submit(interaction)
        review = interaction.edit_original_response.await_args.kwargs["view"]
        self.assertIsInstance(review, RecipeMatchView)
        self.assertEqual(len(review.to_components()), 4)
        protection = next(item for item in review.children if isinstance(item, RecipeMatchSelect) and item.index == 1)
        with patch.object(RecipeMatchSelect, "values", new_callable=PropertyMock,
                          return_value=["Greater Frost Protection Potion"]):
            await protection.callback(interaction)
        await review.next_page.callback(interaction)
        self.assertIn("Mighty Rage Potion", review.embed().description)
        await review.use_matches.callback(interaction)
        self.assertEqual(parent.pending, {"Flask of Distilled Wisdom": True, "Major Mana Potion": True,
                                          "Greater Frost Protection Potion": True, "Mighty Rage Potion": True})
        self.assertEqual(load_professions(9)["recipes"], {})
        interaction.response.is_done.return_value = True
        await parent.save.callback(interaction)
        self.assertEqual(set(load_professions(9)["recipes"]["alchemy"]), {
            "Flask of Distilled Wisdom", "Major Mana Potion", "Greater Frost Protection Potion", "Mighty Rage Potion",
        })
