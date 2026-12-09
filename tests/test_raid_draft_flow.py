import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import discord

from cogs.raid_builder import RaidBuilderCommands
from data.character_store import load_characters, save_characters
from data.signup_store import load_signups, save_signups
from services.comp.comp_control_service import apply_comp_player_spec
from services.guild.raid_team_service import save_raid_team_name, set_raid_team_description, set_raid_team_leader
from services.raid.raid_lifecycle_service import build_next_recurring_signup
from views.raid_builder.raid_builder_helpers import RaidDraft, SWEDEN_TZ
from views.raid_builder.raid_builder_steps import RaidChannelSelect, RaidStep, apply_step_value, build_raid_step
from views.raid_builder.raid_builder_view import RaidBuilderView
from views.raid_builder.raid_date_picker import RaidDatePickerView, RaidWeekSelect
from views.signup.comp.comp_control_view import ApplyCompActionButton, CompActionSelect, CompControlView
from views.signup.comp.comp_spec_view import CompSpecView


class RaidDraftFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))

    async def test_slash_command_walks_through_six_steps_and_posts_the_review(self):
        guild_id, channel_id = 123, 456
        team_id = save_raid_team_name(guild_id, "Thursday Team")
        set_raid_team_description(guild_id, team_id, "Bring consumables.")
        set_raid_team_leader(guild_id, team_id, 321)
        channel = Mock(spec=discord.TextChannel)
        channel.id = channel_id
        channel.permissions_for.return_value = discord.Permissions(
            view_channel=True, send_messages=True, embed_links=True,
        )
        guild = SimpleNamespace(id=guild_id, name="Test", me=object(), get_channel=Mock(return_value=channel))
        interaction = SimpleNamespace(
            guild=guild, guild_id=guild_id, channel=channel,
            response=SimpleNamespace(send_message=AsyncMock(), send_modal=AsyncMock(), defer=AsyncMock()),
        )
        with patch("cogs.raid_builder.can_manage_raid_tools", return_value=True):
            await RaidBuilderCommands.raid.callback(RaidBuilderCommands(None), interaction)
        first = interaction.response.send_message.call_args.kwargs["view"]
        self.assertIn("Step 1 of 6", interaction.response.send_message.call_args.args[0])

        with (
            patch("views.raid_builder.raid_builder_steps.safe_panel_edit", new_callable=AsyncMock) as step_edit,
            patch("views.raid_builder.raid_builder_view.safe_panel_edit", new_callable=AsyncMock) as review_edit,
        ):
            with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=["hyjal_summit"]):
                await first.select.callback(interaction)
            team_picker = step_edit.call_args.kwargs["view"]
            await team_picker.select_signup_team(interaction, team_id)

            channel_view = step_edit.call_args.kwargs["view"]
            select = next(item for item in channel_view.children if isinstance(item, RaidChannelSelect))
            with patch.object(RaidChannelSelect, "values", new_callable=PropertyMock, return_value=[channel]):
                await select.callback(interaction)
            calendar = step_edit.call_args.kwargs["view"]
            self.assertIsInstance(calendar, RaidDatePickerView)
            weeks = [item for item in calendar.children if isinstance(item, RaidWeekSelect)]
            self.assertEqual(len(weeks), 2)
            today = datetime.now(SWEDEN_TZ).date()
            self.assertEqual(weeks[0].options[0].value, today.isoformat())
            self.assertEqual(len(weeks[0].options), 7 - today.weekday())
            self.assertEqual(len(weeks[1].options), 7)
            self.assertEqual([len(row["components"]) for row in calendar.to_components()], [1, 1, 1, 3])

            await calendar.manual.callback(interaction)
            modal = interaction.response.send_modal.call_args.args[0]
            outside_calendar = (today + timedelta(days=30)).isoformat()
            await modal.on_value(interaction, outside_calendar)
            times = step_edit.call_args.kwargs["view"]
            manual_time = next(item for item in times.children if getattr(item, "label", None) == "Enter Time Manually")
            await manual_time.callback(interaction)
            await interaction.response.send_modal.call_args.args[0].on_value(interaction, "19:37")

            recurring = step_edit.call_args.kwargs["view"]
            weekly = next(item for item in recurring.children if item.label == "Weekly")
            await weekly.callback(interaction)
            review = review_edit.call_args.kwargs["view"]
            self.assertIsInstance(review, RaidBuilderView)
            self.assertEqual(review.draft.data["leader"], "<@321>")
            self.assertEqual(review.draft.data["description"], "Bring consumables.")
            self.assertEqual(review.draft.data["date"], outside_calendar)
            self.assertEqual(review.draft.data["time"], "19:37")

            await review.edit_title.callback(interaction)
            await interaction.response.send_modal.call_args.args[0].on_value(interaction, "Progression")
            review = review_edit.call_args.kwargs["view"]
            preview_fields = {field.name: field.value for field in review_edit.call_args.kwargs["embed"].fields}
            self.assertEqual(preview_fields["Title"], "Hyjal Summit (20 players) — Progression")
            self.assertEqual(preview_fields["Recurring"], "Every 7 days")

            with (
                patch("views.raid_builder.raid_builder_buttons.send_signup_message",
                      new_callable=AsyncMock, return_value=777) as send,
                patch("views.raid_builder.raid_builder_buttons.close_raid_builder", new_callable=AsyncMock),
                patch("views.raid_builder.raid_builder_buttons.send_panel_error", new_callable=AsyncMock) as error,
            ):
                await review.post.callback(interaction)
                await review.post.callback(interaction)
            send.assert_awaited_once()
            error.assert_awaited_once()
            signup = send.call_args.args[1]
            self.assertEqual(signup["title"], preview_fields["Title"])
            self.assertEqual((signup["raid_team_id"], signup["channel_id"]), (team_id, channel_id))
            self.assertEqual(signup["recurring_interval_days"], 7)

    async def test_one_time_button_proceeds_to_overview_and_clears_interval(self):
        for editing in (False, True):
            with self.subTest(editing=editing):
                draft = RaidDraft(123, 456, {"is_recurring": editing, "recurring_interval_days": 7 if editing else None})
                _, view = build_raid_step(draft, RaidStep.RECURRING, editing=editing)
                button = next(item for item in view.children if item.label == "One-time Raid")
                interaction = SimpleNamespace()
                with patch("views.raid_builder.raid_builder_view.show_raid_overview", new_callable=AsyncMock) as review:
                    await button.callback(interaction)
                    review.assert_awaited_once_with(interaction, draft)
                self.assertFalse(draft.data["is_recurring"])
                self.assertIsNone(draft.data["recurring_interval_days"])

    async def test_invalid_manual_values_do_not_advance_the_draft(self):
        draft = RaidDraft(123, 456, {"date": "2035-02-01"})
        for step, value in ((RaidStep.DATE, "2035-02-31"), (RaidStep.TIME, "25:00"), (RaidStep.RECURRING, "0")):
            with self.subTest(step=step):
                with self.assertRaises(ValueError):
                    apply_step_value(draft, step, value)
        self.assertEqual(draft.data, {"date": "2035-02-01"})

    async def test_comp_control_spec_change_is_local_to_one_raid(self):
        player = {"name": "FeralOne", "class": "Druid", "spec": "Feral Druid", "role": "Melee", "status": "sign"}
        guild_id, user_id = 123, "21"
        save_characters({user_id: [player]}, guild_id)
        now = int(datetime.now(SWEDEN_TZ).timestamp())
        signup = {
            "guild_id": guild_id, "channel_id": 456, "raid_type": "hyjal_summit",
            "comp_message_id": 555, "is_recurring": True, "recurring_interval_days": 7,
            "start_ts": now, "users": {user_id: player},
            "last_comp_data": {
                "raid_type": "hyjal_summit",
                "group_3": [[user_id, player]],
                "selected_players": [[user_id, player]],
                "status_buckets": {"sign": [[user_id, player]]},
            },
        }
        save_signups({"1": signup, "2": {**signup, "comp_message_id": None}}, guild_id)
        signup_message = SimpleNamespace(edit=AsyncMock())
        comp_message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(side_effect={1: signup_message, 555: comp_message}.get))
        interaction = SimpleNamespace(
            guild_id=guild_id, channel=channel, response=SimpleNamespace(defer=AsyncMock()),
        )
        control = CompControlView("1", selected_user_id=user_id)
        action = next(item for item in control.children if isinstance(item, CompActionSelect))
        with (
            patch("views.signup.comp.comp_control_view.can_manage_raid_tools", return_value=True),
            patch("views.signup.comp.comp_spec_view.can_manage_raid_tools", return_value=True),
            patch("views.signup.comp.comp_spec_view.safe_panel_edit", new_callable=AsyncMock) as edit,
            patch("views.signup.comp.comp_control_view.safe_panel_edit", new_callable=AsyncMock) as control_edit,
        ):
            with patch.object(CompActionSelect, "values", new_callable=PropertyMock, return_value=["change_spec"]):
                await action.callback(interaction)
            control = control_edit.call_args.kwargs["view"]
            apply = next(item for item in control.children if isinstance(item, ApplyCompActionButton))
            await apply.callback(interaction)
            spec_view = edit.call_args.kwargs["view"]
            self.assertIsInstance(spec_view, CompSpecView)
            self.assertIn("Feral Druid|Tank", [option.value for option in spec_view.select.options])
            with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=["Feral Druid|Tank"]):
                await spec_view.select.callback(interaction)

        records = load_signups(guild_id)
        self.assertEqual(records["1"]["users"][user_id]["role"], "Tank")
        comp = records["1"]["last_comp_data"]
        self.assertEqual(comp["group_3"][0][1]["role"], "Tank")
        self.assertEqual(comp["status_buckets"]["sign"][0][1]["role"], "Tank")
        self.assertEqual(records["2"]["users"][user_id]["role"], "Melee")
        self.assertEqual(load_characters(guild_id)[user_id][0]["role"], "Melee")
        self.assertEqual(build_next_recurring_signup(records["1"], now)["users"], {})
        signup_message.edit.assert_awaited_once()
        comp_message.edit.assert_awaited_once()

        ok, _ = await apply_comp_player_spec(
            channel=channel, guild_id=guild_id, raid_id="1", user_id=user_id, spec="Frost", role="Ranged",
        )
        self.assertFalse(ok)
