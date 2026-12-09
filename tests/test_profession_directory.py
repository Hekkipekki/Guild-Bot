import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from services.professions.profession_service import (
    CATALOG,
    OVERVIEW,
    change_recipes,
    configure_profession,
    load_professions,
    refresh_professions,
)
from views.professions.profession_view import ProfessionPublicView, ProfessionRecipeView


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
