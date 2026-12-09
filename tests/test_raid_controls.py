import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import discord

from bot import _refresh_existing_raid_messages
from services.comp.comp_description import DEFAULT_COMP_DESCRIPTION
from services.comp.comp_message_service import _apply_signup_metadata_to_comp_data, build_posted_comp_message
from services.comp.roster_comp_service import analyze_roster_comp
from views.raid_builder.raid_builder_helpers import raid_description
from views.signup.comp.comp_bench_view import BenchSelect, CompBenchView
from views.signup.comp.comp_choice_view import CompChoiceView
from views.signup.comp.comp_message_view import CompControlButton
from views.signup.main.main_signup_view import SignupView
from views.signup.raid_control.raid_control_button import RaidControlButton
from views.signup.raid_control.raid_control_components import RaidControlActionSelect, RaidControlPlayerSelect
from views.signup.raid_control.raid_control_comp import handle_post_comp
from views.signup.raid_control.raid_control_spec_view import RaidControlSpecSelectView
from views.signup.raid_control.raid_control_view import RaidControlView


class RaidControlLayoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_posted_comp_has_link_and_cog_but_signup_has_no_comp(self):
        signup = SignupView("123")
        self.assertEqual([len(row["components"]) for row in signup.to_components()], [1, 5])
        self.assertFalse(any(getattr(item, "label", None) == "Comp" for item in signup.children))
        cog = next(item for item in signup.children if isinstance(item, RaidControlButton))
        self.assertEqual(cog.row, signup.children[-2].row)
        self.assertIsNone(cog.label)
        player = {"class": "Druid", "spec": "Balance", "name": "Player", "role": "Ranged"}
        embed, comp = build_posted_comp_message("123", {
            "raid_type": "barrow_deeps", "group_1": [("1", player)],
        })
        link, control = comp.children
        self.assertEqual(link.label, "Comp")
        self.assertEqual(link.style, discord.ButtonStyle.link)
        self.assertIn("raidforge-forever.netlify.app/#comp=", link.url)
        self.assertNotIn(link.url, embed.description or "")
        self.assertIsInstance(control, CompControlButton)
        self.assertIsNone(control.label)
        self.assertEqual(link.row, control.row)

    async def test_long_comp_link_is_visible_on_the_posted_embed(self):
        long_url = "https://raidforge-forever.netlify.app/#comp=" + "a" * 900
        with patch("services.comp.comp_message_service.build_raidforge_comp_url", return_value=long_url):
            embed, view = build_posted_comp_message("123", {
                "raid_type": "onyxias_lair", "description": "x" * 4096,
            })
        self.assertEqual(len(view.children), 1)
        self.assertIn(f"]({long_url})", embed.description)
        self.assertLessEqual(len(embed.description), 4096)
        self.assertLessEqual(len(embed), 6000)

    async def test_cog_routes_members_to_personal_controls_and_admins_to_private_raid_control(self):
        cog = RaidControlButton("123")
        interaction = SimpleNamespace(user=SimpleNamespace(id=456), response=SimpleNamespace(send_message=AsyncMock()))
        with (
            patch("views.signup.raid_control.raid_control_button.can_manage_raid_tools", return_value=False),
            patch("views.signup.raid_control.raid_control_button.get_signup_user", return_value={"spec": "Balance"}),
            patch("views.signup.raid_control.raid_control_button.show_signup_options_panel", new_callable=AsyncMock) as show,
        ):
            await cog.callback(interaction)
            self.assertEqual(show.call_args.args, (interaction, 123, 456))
            interaction.response.send_message.assert_not_called()

        with (
            patch("views.signup.raid_control.raid_control_button.can_manage_raid_tools", return_value=True),
            patch("views.signup.raid_control.raid_control_view.get_players", return_value=[]),
            patch("views.signup.raid_control.raid_control_button.delete_interaction_after", new_callable=AsyncMock),
        ):
            await cog.callback(interaction)
        reply = interaction.response.send_message.call_args.kwargs
        self.assertTrue(reply["ephemeral"])
        self.assertIsInstance(reply["view"], RaidControlView)

        interaction.response.send_message.reset_mock()
        with (
            patch("views.signup.comp.comp_message_view.can_manage_raid_tools", return_value=False),
            patch("views.signup.comp.comp_message_view.send_panel_error", new_callable=AsyncMock) as deny,
        ):
            await CompControlButton("123").callback(interaction)
        deny.assert_awaited_once()
        interaction.response.send_message.assert_not_called()

    async def test_raid_control_spec_is_an_action_available_on_second_player_page(self):
        players = [{"user_id": str(index), "name": f"Player {index}"} for index in range(40)]
        interaction = SimpleNamespace()
        with (
            patch("views.signup.raid_control.raid_control_view.get_players", return_value=players),
            patch("views.signup.raid_control.raid_control_view.can_manage_raid_tools", return_value=True),
            patch("views.signup.raid_control.raid_control_spec_view.get_valid_specs_for_player",
                  return_value=[("Feral Druid", "Tank")]),
            patch("views.signup.raid_control.raid_control_view.safe_panel_edit", new_callable=AsyncMock) as edit,
        ):
            view = RaidControlView("123", player_offset=25)
            player = next(item for item in view.children if isinstance(item, RaidControlPlayerSelect))
            action = next(item for item in view.children if isinstance(item, RaidControlActionSelect))
            self.assertEqual(player.options[-1].value, "39")
            with patch.object(RaidControlPlayerSelect, "values", new_callable=PropertyMock, return_value=["39"]):
                interaction.response = SimpleNamespace(defer=AsyncMock())
                await player.callback(interaction)
            with patch.object(RaidControlActionSelect, "values", new_callable=PropertyMock, return_value=["change_spec"]):
                await action.callback(interaction)
            picker = edit.call_args.kwargs["view"]
            self.assertIsInstance(picker, RaidControlSpecSelectView)
            self.assertEqual(picker.user_id, "39")
            self.assertEqual(picker.player_offset, 25)

    async def test_restart_refreshes_existing_embeds_without_rewriting_content(self):
        raid_type = "barrow_deeps"
        player = {"class": "Druid", "spec": "Balance", "name": "Player", "role": "Ranged"}
        comp_data = {"raid_type": raid_type, "group_1": [("44", player)]}
        comp_embed, comp_view = build_posted_comp_message("11", comp_data)
        comp_embed.add_field(name="Bench (1)", value="Old bench")
        signup = SimpleNamespace(
            components=[SimpleNamespace(to_dict=lambda row=row: row) for row in SignupView("11").to_components()],
            embeds=[discord.Embed(title="Raid Signup")],
            edit=AsyncMock(),
        )
        comp = SimpleNamespace(
            components=[SimpleNamespace(to_dict=lambda row=row: row) for row in comp_view.to_components()],
            embeds=[comp_embed],
            edit=AsyncMock(),
        )
        channel = SimpleNamespace(fetch_message=AsyncMock(side_effect={11: signup, 22: comp}.get))
        guild = SimpleNamespace(get_channel_or_thread=Mock(return_value=channel))
        with patch("bot.bot.get_guild", return_value=guild):
            await _refresh_existing_raid_messages({"11": {
                "guild_id": 1, "channel_id": 2, "comp_message_id": 22, "raid_type": raid_type,
                "users": {"44": player}, "last_comp_data": comp_data,
            }})
        signup.edit.assert_awaited_once()
        self.assertEqual(set(signup.edit.call_args.kwargs), {"view", "embed"})
        self.assertIn("`1` Player", str(signup.edit.call_args.kwargs["embed"].to_dict()))
        comp.edit.assert_awaited_once()
        self.assertEqual(set(comp.edit.call_args.kwargs), {"view", "embed"})
        self.assertNotIn("Old bench", str(comp.edit.call_args.kwargs["embed"].to_dict()))
        self.assertEqual(comp.edit.call_args.kwargs["view"].children[0].style, discord.ButtonStyle.link)

    async def test_build_comp_supports_composition_choice_and_bench_selection(self):
        healer = {"name": "Player", "class": "Druid", "spec": "RestorationDruid", "role": "Healer"}
        comp = {
            "description": DEFAULT_COMP_DESCRIPTION,
            "signed_players": [("123", healer)],
            "bench_choice_steps": [{"role": "Healer", "count_to_bench": 1, "candidates": [("123", healer)]}],
        }
        interaction = SimpleNamespace(channel=object(), response=SimpleNamespace(defer=AsyncMock()))
        with (
            patch("views.signup.raid_control.raid_control_comp.can_manage_raid_tools", return_value=True),
            patch("views.signup.raid_control.raid_control_comp.analyze_roster_comp",
                  return_value=("ambiguous", {"option_226": comp, "option_235": comp})),
            patch("views.signup.raid_control.raid_control_comp.safe_panel_edit", new_callable=AsyncMock) as choose,
            patch("views.signup.comp.comp_bench_view.can_manage_raid_tools", return_value=True),
            patch("views.signup.comp.comp_bench_view.safe_panel_edit", new_callable=AsyncMock) as open_bench,
            patch("views.signup.comp.comp_bench_view.post_comp_message", new_callable=AsyncMock,
                  return_value=(True, "Comp posted.")) as post,
            patch("views.signup.comp.comp_bench_view.close_panel", new_callable=AsyncMock),
        ):
            self.assertTrue(await handle_post_comp(interaction, raid_id="1"))
            choice = choose.call_args.kwargs["view"]
            self.assertIsInstance(choice, CompChoiceView)
            build = next(item for item in choice.children if item.label == "Build 2/2/6")
            await build.callback(interaction)
            bench = open_bench.call_args.kwargs["view"]
            self.assertIsInstance(bench, CompBenchView)
            select = next(item for item in bench.children if isinstance(item, BenchSelect))
            with patch.object(BenchSelect, "values", new_callable=PropertyMock, return_value=["123"]):
                await select.callback(interaction)
            self.assertEqual(post.call_args.args[1]["description"], DEFAULT_COMP_DESCRIPTION)
            self.assertEqual(post.call_args.args[1]["bench_players"], [("123", healer)])


class CompDescriptionTests(unittest.TestCase):
    def test_build_and_post_default_to_comp_guidance_and_preserve_custom_text(self):
        generated = raid_description({"raid_type": "hyjal_summit", "time": "19:30"}, {"name": "Team Alpha"})
        for value, expected in ((None, DEFAULT_COMP_DESCRIPTION), ("Raid signup", DEFAULT_COMP_DESCRIPTION),
                                (generated, DEFAULT_COMP_DESCRIPTION), ("Bring extra nature protection", "Bring extra nature protection")):
            with self.subTest(description=value):
                signup = {"raid_type": "hyjal_summit", "description": value}
                with patch("services.comp.roster_comp_service.load_signups", return_value={"1": signup}):
                    state, result = analyze_roster_comp("1")
                self.assertEqual(state, "ready")
                self.assertEqual(result["comp_data"]["description"], expected)
                self.assertEqual(_apply_signup_metadata_to_comp_data(signup, result["comp_data"])["description"], expected)
