import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import discord

from cogs.guild_admin import GuildAdminCommands
from services.guild.guild_settings_service import add_raid_control_user, remove_raid_control_user
from services.professions.profession_icons import sync_profession_icons
from services.professions.profession_service import (
    CATALOG,
    OVERVIEW,
    build_overview_embeds,
    build_overview_pages,
    bump_profession_overview,
    change_recipes,
    configure_profession,
    load_professions,
    recipe_line,
    refresh_professions,
)
from services.professions.recipe_matching import match_recipes, split_recipe_list
from views.professions.profession_view import (
    ProfessionMemberView,
    ProfessionPickerView,
    ProfessionPublicView,
    ProfessionRecipeView,
    RecipeSearchModal,
)
from views.professions.recipe_match_view import RecipeMatchSelect, RecipeMatchView


def _channel(first_message_id: int):
    messages = {}

    async def send(*args, **kwargs):
        view = kwargs.get("view")
        components = [SimpleNamespace(children=view.children)] if view else []
        message = SimpleNamespace(id=first_message_id + len(messages), pinned=False, edit=AsyncMock(), delete=AsyncMock(),
                                  components=components)
        message.pin = AsyncMock(side_effect=lambda **_: setattr(message, "pinned", True))
        messages[message.id] = message
        return message

    channel = SimpleNamespace(fetch_message=AsyncMock(side_effect=messages.__getitem__), send=AsyncMock(side_effect=send))
    return channel, messages


class ProfessionDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_lists_recipes_for_a_member_from_existing_overview(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        channel, messages = _channel(200)
        guild = SimpleNamespace(id=9, get_channel=Mock(return_value=channel))
        await configure_profession(None, guild, OVERVIEW, 20)
        controls = messages[201]
        controls.components[0].children = controls.components[0].children[:1]
        self.assertEqual(await refresh_professions(None, guild, OVERVIEW), [])
        public = controls.edit.await_args.kwargs["view"]
        self.assertEqual([button.label for button in public.children], ["Find or List Recipes", "Admin"])
        self.assertEqual(channel.send.await_count, 2)

        admin = SimpleNamespace(id=42, guild=guild, guild_permissions=discord.Permissions.none())
        crafter = SimpleNamespace(id=43, guild=guild, bot=False)
        interaction = SimpleNamespace(
            guild_id=9, guild=guild, user=admin, message=controls, client=None,
            response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock(), defer=AsyncMock(),
                                     is_done=Mock(return_value=False)),
            edit_original_response=AsyncMock(),
        )
        admin_button = public.children[1]
        await admin_button.callback(interaction)
        self.assertIn("Only server admins", interaction.response.send_message.await_args.args[0])
        self.assertNotIn("view", interaction.response.send_message.await_args.kwargs)

        add_raid_control_user(9, admin.id)
        await admin_button.callback(interaction)
        response = interaction.response.send_message.await_args.kwargs
        self.assertTrue(response["ephemeral"])
        member_view = response["view"]
        self.assertIsInstance(member_view, ProfessionMemberView)
        self.assertTrue(await member_view.interaction_check(interaction))
        with patch.object(discord.ui.UserSelect, "values", new_callable=PropertyMock, return_value=[crafter]):
            await member_view.select_member.callback(interaction)
        picker = interaction.response.edit_message.await_args.kwargs["view"]
        self.assertIn("<@43>", picker.prompt)
        await picker.choose_profession("alchemy", interaction)
        view = interaction.response.edit_message.await_args.kwargs["view"]

        existing_recipe = "Flask of Distilled Wisdom"
        new_recipe = "Flask of Supreme Power"
        change_recipes(9, "alchemy", crafter.id, {existing_recipe: True})
        await view.choose_category("Flasks", interaction)
        self.assertIn("<@43>", view.embed().description)
        self.assertNotIn(existing_recipe, [option.value for option in view.recipe_select.options])
        with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=[new_recipe]):
            await view.recipe_select.callback(interaction)
        self.assertEqual(view.pending, {new_recipe: True})

        remove_raid_control_user(9, admin.id)
        self.assertFalse(await view.interaction_check(interaction))
        await view.save.callback(interaction)
        self.assertEqual(load_professions(9)["recipes"]["alchemy"], {existing_recipe: ["43"]})

        admin.guild_permissions = discord.Permissions(administrator=True)
        matched_recipe = "Flask of the Titans"
        review = RecipeMatchView(view, "flask titans", match_recipes(["flask titans"], view.recipes))
        self.assertIn("<@43>", review.embed().description)
        await review.use_matches.callback(interaction)
        interaction.response.is_done.return_value = True
        await view.save.callback(interaction)
        self.assertEqual(load_professions(9)["recipes"]["alchemy"], {
            existing_recipe: ["43"], new_recipe: ["43"], matched_recipe: ["43"],
        })
        field, = messages[200].edit.await_args.kwargs["embeds"][0].fields
        self.assertIn(f"{new_recipe}](https://www.wowhead.com/forever/", field.value)
        self.assertIn("<@43>", field.value)
        self.assertEqual(messages[200].edit.await_args.kwargs["allowed_mentions"].to_dict(), {"parse": []})

    async def test_pins_and_updates_both_messages_from_member_claims(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        alchemy_channel, alchemy_messages = _channel(100)
        overview_channel, overview_messages = _channel(200)
        channels = {10: alchemy_channel, 20: overview_channel}
        guild = SimpleNamespace(id=9, get_channel=Mock(side_effect=channels.get))
        await configure_profession(None, guild, "alchemy", 10)
        await configure_profession(None, guild, OVERVIEW, 20)
        self.assertEqual(load_professions(9)["panels"]["alchemy"]["message_id"], 100)
        self.assertEqual(load_professions(9)["panels"][OVERVIEW]["message_id"], 200)
        self.assertEqual(load_professions(9)["panels"][OVERVIEW]["controls_message_id"], 201)
        for message in (alchemy_messages[100], overview_messages[200]):
            message.pin.assert_awaited_once()
        self.assertNotIn("view", overview_channel.send.await_args_list[0].kwargs)
        self.assertTrue(overview_channel.send.await_args_list[1].kwargs["view"].is_persistent())

        recipe = "Flask of Distilled Wisdom"
        self.assertEqual(change_recipes(9, "alchemy", 42, {recipe: True, "Invalid recipe": True}), 1)
        self.assertEqual(change_recipes(9, "alchemy", 42, {recipe: True}), 0)
        self.assertEqual(change_recipes(9, "alchemy", 43, {recipe: True}), 1)
        self.assertEqual(load_professions(99)["recipes"], {})
        self.assertEqual(await refresh_professions(None, guild, "alchemy"), [])
        profession_payload = alchemy_messages[100].edit.await_args.kwargs
        self.assertIn(f"**{recipe}** · <@42> <@43>", profession_payload["embed"].description)
        self.assertTrue(profession_payload["view"].is_persistent())
        overview_payload = overview_messages[200].edit.await_args.kwargs
        alchemy_embed, = overview_payload["embeds"]
        self.assertEqual(alchemy_embed.title, "Alchemy")
        self.assertEqual(alchemy_embed.author.name, "Professions Overview")
        self.assertEqual(alchemy_embed.description, "<#10>")
        self.assertEqual(alchemy_embed.fields[0].name, "Flasks")
        self.assertIn(f"**[{recipe}](https://www.wowhead.com/forever/spell=17636)** · <@42> <@43>",
                      alchemy_embed.fields[0].value)
        self.assertIsNone(overview_payload["content"])
        self.assertIsNone(overview_payload["view"])
        self.assertFalse(overview_payload["suppress"])
        for payload in (profession_payload, overview_payload):
            self.assertEqual(payload["allowed_mentions"].to_dict(), {"parse": []})

        public = ProfessionPublicView("alchemy")
        interaction = SimpleNamespace(guild_id=9, user=SimpleNamespace(id=42), message=alchemy_messages[100],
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

    async def test_overview_only_uses_all_professions_and_bumps_the_controls_below_it(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        channel, messages = _channel(200)
        guild = SimpleNamespace(id=9, name="Test Guild", get_channel=Mock(return_value=channel))
        await configure_profession(None, guild, OVERVIEW, 20)
        interaction = SimpleNamespace(guild_id=9, user=SimpleNamespace(id=42), message=messages[201],
                                      response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock(),
                                                               is_done=Mock(return_value=False)))
        await ProfessionPublicView(OVERVIEW).open_recipes(interaction)
        view = interaction.response.send_message.await_args.kwargs["view"]
        self.assertIsInstance(view, ProfessionPickerView)
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
        self.assertEqual([button.label for button in view.children],
                         ["Alchemy", "Enchanting", "Blacksmithing", "Leatherworking", "Tailoring"])
        self.assertTrue(all(isinstance(button, discord.ui.Button) and button.emoji for button in view.children))
        self.assertEqual([len(row["components"]) for row in view.to_components()], [5])
        first_timer = view._idle_task
        alchemy = next(button for button in view.children if button.label == "Alchemy")
        await alchemy.callback(interaction)
        await asyncio.gather(first_timer, return_exceptions=True)
        self.assertTrue(first_timer.cancelled())
        payload = interaction.response.edit_message.await_args.kwargs
        recipes = payload["view"]
        self.assertIsInstance(recipes, ProfessionRecipeView)
        self.assertEqual(recipes.profession, "alchemy")
        self.assertIn(str(alchemy.emoji), payload["embed"].title)
        self.assertFalse(any(isinstance(item, discord.ui.Select) for item in recipes.children))
        self.assertEqual([item.label for item in recipes.children if item.style == discord.ButtonStyle.primary][:5],
                         ["Elixirs", "Flasks", "Potions", "Transmutes", "Other"])
        flasks = next(item for item in recipes.children if item.label == "Flasks")
        await flasks.callback(interaction)
        self.assertEqual([item for item in recipes.children if isinstance(item, discord.ui.Select)],
                         [recipes.recipe_select])
        self.assertEqual(len(recipes.visible), 9)
        self.assertTrue(all(recipes.recipes[name] == "Flasks" for name in recipes.visible))
        self.assertIsNotNone(recipes._idle_task)
        await recipes.back_to_categories.callback(interaction)
        await recipes.back_to_professions.callback(interaction)
        self.assertIsInstance(interaction.response.edit_message.await_args.kwargs["view"], ProfessionPickerView)

        self.assertEqual(change_recipes(9, "alchemy", 42, {"Flask of Distilled Wisdom": True}), 1)
        self.assertEqual(change_recipes(9, "tailoring", 42, {"Mooncloth Boots": True}), 1)
        self.assertEqual(await refresh_professions(None, guild, "tailoring"), [])
        alchemy, tailoring = messages[200].edit.await_args.kwargs["embeds"]
        self.assertEqual(alchemy.title, "Alchemy")
        self.assertEqual(tailoring.title, "Tailoring")
        self.assertIn("**[Mooncloth Boots](https://www.wowhead.com/forever/spell=19435)** · <@42>",
                      tailoring.fields[0].value)
        self.assertFalse(channel.send.await_args_list[0].kwargs["suppress_embeds"])
        self.assertEqual(channel.send.await_count, 2)

        await bump_profession_overview(guild, 999)
        self.assertEqual(channel.send.await_count, 2)
        await bump_profession_overview(guild, 20)
        overview = load_professions(9)["panels"][OVERVIEW]
        self.assertEqual((overview["message_id"], overview["controls_message_id"]), (202, 203))
        messages[200].delete.assert_awaited_once()
        messages[201].delete.assert_awaited_once()
        messages[202].pin.assert_awaited_once()

    async def test_blacksmithing_search_and_save_span_all_specializations(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        channel, messages = _channel(200)
        guild = SimpleNamespace(id=9, get_channel=Mock(return_value=channel))
        await configure_profession(None, guild, OVERVIEW, 20)
        view = ProfessionRecipeView(9, 42, "blacksmithing", overview=True)
        interaction = SimpleNamespace(
            guild_id=9, guild=guild, user=SimpleNamespace(id=42), client=Mock(),
            response=SimpleNamespace(
                send_modal=AsyncMock(), defer=AsyncMock(), edit_message=AsyncMock(), is_done=Mock(return_value=False),
            ),
            edit_original_response=AsyncMock(),
        )
        self.assertEqual([item.label for item in view.children[:6]],
                         ["General", "Armorsmith", "Weaponsmith", "Axesmith", "Hammersmith", "Swordsmith"])
        await view.children[1].callback(interaction)
        self.assertEqual(set(view.visible), set(CATALOG["armorsmith"]["recipes"]))
        await view.search.callback(interaction)
        modal = interaction.response.send_modal.await_args.args[0]
        with patch.object(type(modal.keyword), "value", new_callable=PropertyMock, return_value="Dark Iron"):
            await modal.on_submit(interaction)
        claims = ["Dark Iron Helm", "Dark Iron Sunderer", "Dark Iron Destroyer", "Dark Iron Reaver"]
        self.assertTrue(set(claims) <= set(view.visible))
        self.assertNotIn("Flask of Distilled Wisdom", view.recipes)
        with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=claims):
            await view.recipe_select.callback(interaction)
        self.assertEqual(load_professions(9)["recipes"], {})
        interaction.response.is_done.return_value = True
        await view.save.callback(interaction)
        self.assertEqual(load_professions(9)["recipes"], {
            "armorsmith": {"Dark Iron Helm": ["42"]},
            "weaponsmith": {"Dark Iron Sunderer": ["42"]},
            "axesmith": {"Dark Iron Destroyer": ["42"]},
            "swordsmith": {"Dark Iron Reaver": ["42"]},
        })
        messages[200].edit.assert_awaited_once()

    async def test_official_pack_icons_are_reused_or_uploaded_once_and_used_on_buttons(self):
        existing = discord.PartialEmoji(name="forever_alchemy", id=10)

        async def create_emoji(*, name, image):
            self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
            return discord.PartialEmoji(name=name, id=len(image))

        client = SimpleNamespace(fetch_application_emojis=AsyncMock(return_value=[existing]),
                                 create_application_emoji=AsyncMock(side_effect=create_emoji))
        with patch("services.professions.profession_icons._icons", {}):
            await sync_profession_icons(client)
            await sync_profession_icons(client)
            picker = ProfessionPickerView(9, 42)
            self.assertEqual(picker.children[0].emoji.id, existing.id)
            self.assertTrue(all(button.emoji.id is not None for button in picker.children))
        client.fetch_application_emojis.assert_awaited_once()
        self.assertEqual(client.create_application_emoji.await_count, 4)

    async def test_member_messages_coalesce_into_one_overview_bump(self):
        cog = GuildAdminCommands(None)
        self.addCleanup(cog.cog_unload)
        message = SimpleNamespace(guild=SimpleNamespace(id=9), author=SimpleNamespace(bot=False),
                                  channel=SimpleNamespace(id=20), webhook_id=None, type=discord.MessageType.default)
        with patch("cogs.guild_admin.overview_channel_id", return_value=20):
            await cog.on_message(message)
            first = cog._overview_bumps[9]
            await cog.on_message(message)
            second = cog._overview_bumps[9]
            self.assertTrue(first.cancelled())
            self.assertIsNot(first, second)
            message.author.bot = True
            await cog.on_message(message)
            self.assertIs(cog._overview_bumps[9], second)

    def test_long_overview_preserves_all_listings_within_discord_message_limit(self):
        names = CATALOG["tailoring"]["recipes"]
        pages = build_overview_pages({
            "panels": {OVERVIEW: {"channel_id": 20}},
            "recipes": {"tailoring": {name: ["42"] for name in names}},
        })
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(page) <= 2000 and "Tailoring" in page for page in pages))
        for name in names:
            self.assertIn(recipe_line(name, ["42"], link=True), "\n".join(pages))

    def test_grouped_embeds_use_one_profession_title_and_smaller_specialty_fields(self):
        branches = ("leatherworking", "dragonscale", "elemental", "tribal", "axesmith", "swordsmith")
        data = {
            "panels": {OVERVIEW: {"channel_id": 20}, "tribal": {"channel_id": 5}},
            "recipes": {key: {next(iter(CATALOG[key]["recipes"])): ["42"]} for key in branches},
        }
        blacksmithing, leatherworking = build_overview_embeds(data)[0]
        self.assertEqual(blacksmithing.title, "Blacksmithing")
        self.assertEqual([field.name for field in blacksmithing.fields], ["Axesmith", "Swordsmith"])
        self.assertEqual(leatherworking.title, "Leatherworking")
        self.assertEqual([field.name for field in leatherworking.fields],
                         ["General", "Dragonscale", "Elemental", "Tribal"])
        self.assertTrue(all(field.inline for field in leatherworking.fields))
        self.assertTrue(leatherworking.fields[-1].value.startswith("<#5>\n"))

    def test_rich_overview_splits_large_catalogs_without_losing_recipe_lines(self):
        contacts = [str(10**18 + number) for number in range(5)]
        recipes = {key: {name: contacts for name in profession["recipes"]} for key, profession in CATALOG.items()}
        messages = build_overview_embeds({"panels": {}, "recipes": recipes})
        self.assertGreater(len(messages), 1)
        self.assertTrue(all(0 < len(cards) <= 10 and sum(map(len, cards)) <= 6000 for cards in messages))
        cards = [card for message in messages for card in message]
        self.assertTrue(all(0 < len(card.fields) <= 25 for card in cards))
        fields = [field for card in cards for field in card.fields]
        self.assertTrue(all(0 < len(field.value) <= 1024 for field in fields))
        self.assertTrue(any(not field.inline for field in fields))
        expected = {recipe_line(name, contacts, limit=4, link=True) for names in recipes.values() for name in names}
        rendered = {line for field in fields for line in field.value.splitlines()}
        self.assertEqual(rendered, expected)

    async def test_overview_keeps_working_when_channel_cannot_embed_links(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        channel, messages = _channel(200)
        channel.permissions_for = Mock(return_value=discord.Permissions.none())
        guild = SimpleNamespace(id=9, me=object(), get_channel=Mock(return_value=channel))
        result = await configure_profession(None, guild, OVERVIEW, 20)
        self.assertIn("Grant Embed Links", result)
        payload = channel.send.await_args_list[0].kwargs
        self.assertTrue(payload["content"].startswith("# Professions Overview"))
        self.assertEqual(payload["embeds"], [])
        channel.permissions_for.return_value.embed_links = True
        self.assertEqual(await refresh_professions(None, guild, OVERVIEW), [])
        self.assertFalse(messages[200].edit.await_args.kwargs["suppress"])
        self.assertEqual(messages[200].edit.await_args.kwargs["embeds"][0].title, "Professions Overview")
        self.assertEqual(channel.send.await_count, 2)

    def test_unmapped_recipe_links_to_its_exact_wowhead_forever_search(self):
        self.assertEqual(
            recipe_line("Mage's Recipe (Test)", ["42"], link=True),
            "**[Mage's Recipe (Test)](https://www.wowhead.com/forever/search?q=Mage%27s%20Recipe%20%28Test%29)** · <@42>",
        )

    def test_catalog_covers_requested_specializations_and_gear_guide_additions(self):
        self.assertTrue({"alchemy", "armorsmith", "weaponsmith", "axesmith", "hammersmith", "swordsmith",
                         "enchanting", "dragonscale", "elemental", "tribal", "tailoring"} <= CATALOG.keys())
        self.assertEqual(CATALOG["alchemy"]["recipes"]["Flask of Distilled Wisdom"], "Flasks")
        self.assertIn("Black Dragonscale Helm", CATALOG["leatherworking"]["recipes"])
        self.assertIn("Mooncloth Boots", CATALOG["tailoring"]["recipes"])
        self.assertFalse(any("gear guides" in category.casefold()
                             for profession in CATALOG.values() for category in profession["recipes"].values()))

    async def test_flask_search_fits_on_one_screen_and_broad_search_stays_within_limits(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(root)))
        self.enterContext(patch("services.professions.profession_service.ensure_permanent_panel",
                                new=AsyncMock(return_value=(True, "posted"))))
        guild = SimpleNamespace(id=9)
        await configure_profession(None, guild, "alchemy", 10)
        view = ProfessionRecipeView(9, 42, "alchemy")
        view.category = "Potions"
        view.rebuild()
        self.assertIn(view.next_page, view.children)
        view.query = "flask"
        view.rebuild()
        flasks = {name for name in CATALOG["alchemy"]["recipes"] if "flask" in name.casefold()}
        self.assertEqual(set(view.visible), flasks)
        self.assertEqual({option.value for option in view.recipe_select.options}, flasks)
        self.assertNotIn(view.next_page, view.children)
        self.assertNotIn(view.previous, view.children)
        self.assertIsNone(view.embed().footer.text)
        self.assertNotIn("class gear guides", view.embed().description.casefold())

        view.query = "potion"
        view.rebuild()
        self.assertEqual(len(view.visible), 25)
        self.assertGreater(view.result_count, 25)
        self.assertIn("Try a more specific search", view.embed().description)
        view.contacts = {name: [str(10**18 + index) for index in range(150)] for name in view.visible}
        embed = view.embed("Search complete.")
        self.assertLessEqual(len(embed.description), 4096)
        for name in view.visible:
            self.assertIn(name, embed.description)

    async def test_search_and_review_extend_the_same_idle_timer(self):
        view = ProfessionRecipeView(9, 42, "alchemy")
        original = SimpleNamespace(delete_original_response=AsyncMock())
        interaction = SimpleNamespace(
            guild_id=9, user=SimpleNamespace(id=42), delete_original_response=AsyncMock(),
            response=SimpleNamespace(edit_message=AsyncMock(), is_done=Mock(return_value=False)),
        )
        view.reset_idle_timer(original)
        first_timer = view._idle_task
        self.assertTrue(await view.interaction_check(interaction))
        opening_timer = view._idle_task
        self.assertIsNot(first_timer, opening_timer)
        await asyncio.gather(first_timer, return_exceptions=True)
        self.assertTrue(first_timer.cancelled())

        with patch("views.professions.profession_view.PANEL_IDLE_SECONDS", 0):
            modal = RecipeSearchModal(view)
            with patch.object(type(modal.keyword), "value", new_callable=PropertyMock, return_value="flask"):
                await modal.on_submit(interaction)
            search_timer = view._idle_task
            review = RecipeMatchView(view, "Major Mana Potion",
                                     match_recipes(["Major Mana Potion"], CATALOG["alchemy"]["recipes"]))
            await review.redraw(interaction)
            await asyncio.gather(opening_timer, search_timer, return_exceptions=True)
            self.assertTrue(opening_timer.cancelled())
            self.assertTrue(search_timer.cancelled())
            await view._idle_task
        original.delete_original_response.assert_not_awaited()
        interaction.delete_original_response.assert_awaited_once()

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
        parent = ProfessionRecipeView(9, 42, "alchemy")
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
