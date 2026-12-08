import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from data.guild_settings_store import get_guild_settings, update_guild_settings
from data.scheduling_store import get_panel, load_scheduling
from data.signup_store import load_signups, save_signups
from logic.embed.signup_embed import build_signup_embed
from logic.unassigned import get_unassigned_players
from services.attendance.attendance_report_service import build_attendance_matrix
from services.attendance.attendance_service import sync_attendance_from_comp
from services.guild.raid_team_service import (
    DEFAULT_RAID_TEAM_ID,
    OPEN_RAID_TEAM_ID,
    archive_raid_team,
    get_raid_teams,
    get_signup_raid_team,
    save_raid_team_name,
    set_raid_team_description,
    set_raid_team_leader,
    update_raid_team_members,
)
from services.raid.raid_lifecycle_service import build_next_recurring_signup, is_recurring_signup
from services.raid.raid_template_service import build_raid_data_from_template, save_template
from services.scheduling.scheduling_service import create_scheduling_panel, set_panel_message_id
from views.guild_admin.raid_team_views import (
    ConfirmRaidTeamRemovalView, RaidTeamDetailView, RaidTeamMembersView, RaidTeamRemovalPicker, RaidTeamsView,
)
from views.raid_builder.raid_builder_helpers import RaidDraft, build_signup_from_raid_data
from views.raid_builder.raid_team_select_view import SignupRaidTeamView


class RaidTeamIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        self.guild_id = 123
        update_guild_settings(self.guild_id, {"expected_players": [11, "12"]})

    def test_removed_team_is_retained_for_history_but_cannot_be_reused_by_id(self):
        team_id = save_raid_team_name(self.guild_id, "Hyjal Team")
        update_raid_team_members(self.guild_id, team_id, [21], remove=False)
        self.assertEqual(archive_raid_team(self.guild_id, team_id), "Hyjal Team")
        self.assertIsNone(get_signup_raid_team(self.guild_id, team_id))
        archived = get_guild_settings(self.guild_id)["raid_teams"][team_id]
        self.assertTrue(archived["archived"])
        self.assertEqual(archived["member_ids"], ["21"])
        self.assertNotEqual(save_raid_team_name(self.guild_id, "Hyjal Team"), team_id)
        with self.assertRaises(ValueError):
            archive_raid_team(self.guild_id, DEFAULT_RAID_TEAM_ID)

    def test_multiple_teams_preserve_the_default_and_allow_shared_members(self):
        hyjal = save_raid_team_name(self.guild_id, "  Hyjal Team  ")
        onyxia = save_raid_team_name(self.guild_id, "Onyxia Team")
        update_raid_team_members(self.guild_id, hyjal, [12, 21, 21], remove=False)
        update_raid_team_members(self.guild_id, onyxia, [12, 31], remove=False)
        update_raid_team_members(self.guild_id, hyjal, [21], remove=True)
        save_raid_team_name(self.guild_id, "Hyjal Thursdays", hyjal)
        update_raid_team_members(self.guild_id, DEFAULT_RAID_TEAM_ID, [13], remove=False)

        teams = get_raid_teams(self.guild_id)
        self.assertEqual(teams[DEFAULT_RAID_TEAM_ID]["member_ids"], ["11", "12", "13"])
        self.assertEqual(teams[hyjal], {"name": "Hyjal Thursdays", "member_ids": ["12"]})
        self.assertEqual(teams[onyxia]["member_ids"], ["12", "31"])
        self.assertEqual(len(get_raid_teams(999)), 1)
        with self.assertRaises(ValueError):
            save_raid_team_name(self.guild_id, "HYJAL THURSDAYS")

    def test_template_signup_recurring_raid_and_attendance_use_the_selected_team(self):
        team_id = save_raid_team_name(self.guild_id, "Hyjal Team")
        update_raid_team_members(self.guild_id, team_id, [21, 22], remove=False)
        save_template(self.guild_id, "Thursday", {
            "raid_team_id": team_id, "raid_type": "hyjal_summit", "is_recurring": True,
            "recurring_interval_days": 7,
        })
        draft = build_raid_data_from_template(self.guild_id, 456, "Thursday", "2026-12-10")
        self.assertEqual(draft["raid_team_id"], team_id)

        with patch(
            "services.scheduling.scheduling_signup_sync_service.get_scheduled_absences_for_date",
            return_value={"11": {"reason": "Other team"}, "21": {"reason": "Away"}},
        ):
            ok, signup, error = build_signup_from_raid_data(self.guild_id, draft)

        self.assertTrue(ok, error)
        self.assertEqual(signup["expected_players"], ["21", "22"])
        self.assertEqual(set(signup["users"]), {"21"})
        self.assertEqual(get_unassigned_players(signup), ["22"])
        embed = build_signup_embed("Thursday raid", "", signup)
        self.assertIn("Hyjal Team", embed.description)

        update_raid_team_members(self.guild_id, team_id, [23], remove=False)
        next_signup = build_next_recurring_signup(signup, signup["start_ts"])
        self.assertEqual(next_signup["raid_team_id"], team_id)
        self.assertEqual(next_signup["expected_players"], ["21", "22", "23"])
        self.assertEqual(signup["expected_players"], ["21", "22"])

        save_signups({"1": signup}, guild_id=self.guild_id)
        record = sync_attendance_from_comp(
            raid_id="1", guild_id=self.guild_id, channel_id=456,
            comp_message_id=None, comp_data={}, actor_user_id=None,
        )
        self.assertEqual(record["raid_team_id"], team_id)
        self.assertEqual({player["user_id"] for player in build_attendance_matrix(self.guild_id)["players"]},
                         {"21", "22"})

    def test_open_signup_has_no_expected_roster(self):
        ok, signup, error = build_signup_from_raid_data(self.guild_id, {
            "raid_type": "barrow_deeps", "raid_team_id": OPEN_RAID_TEAM_ID,
            "date": "2026-12-10", "time": "19:30", "channel_id": 456,
        })
        self.assertTrue(ok, error)
        self.assertEqual(signup["expected_players"], [])
        self.assertEqual(get_unassigned_players(signup), [])

    def test_default_leaders_are_independent_and_a_signup_leader_can_be_overridden(self):
        hyjal = save_raid_team_name(self.guild_id, "Hyjal Team")
        set_raid_team_leader(self.guild_id, DEFAULT_RAID_TEAM_ID, 11)
        set_raid_team_leader(self.guild_id, hyjal, 21)
        update_raid_team_members(self.guild_id, hyjal, [22], remove=False)
        save_raid_team_name(self.guild_id, "Hyjal Thursdays", hyjal)

        self.assertEqual(get_raid_teams(self.guild_id)[hyjal]["leader_id"], "21")
        self.assertEqual(get_raid_teams(self.guild_id)[hyjal]["member_ids"], ["22"])
        draft = RaidDraft(self.guild_id, 456)
        draft.select_team(DEFAULT_RAID_TEAM_ID)
        self.assertEqual(draft.data["leader"], "<@11>")

        ok, signup, error = build_signup_from_raid_data(self.guild_id, {
            "raid_type": "hyjal_summit", "raid_team_id": hyjal, "leader": "Guest raid leader",
            "date": "2026-12-10", "time": "19:30", "channel_id": 456,
        })
        self.assertTrue(ok, error)
        self.assertEqual(signup["leader"], "Guest raid leader")
        self.assertEqual(get_raid_teams(self.guild_id)[hyjal]["leader_id"], "21")

        set_raid_team_leader(self.guild_id, DEFAULT_RAID_TEAM_ID, None)
        draft = RaidDraft(self.guild_id, 456)
        draft.select_team(DEFAULT_RAID_TEAM_ID)
        self.assertEqual(draft.data["leader"], "Raid Leader")
        self.assertEqual(get_raid_teams(self.guild_id)[DEFAULT_RAID_TEAM_ID]["member_ids"], ["11", "12"])

    def test_team_description_is_a_default_for_new_drafts(self):
        team_id = save_raid_team_name(self.guild_id, "Hyjal Team")
        set_raid_team_description(self.guild_id, team_id, " Bring fire resistance ")
        set_raid_team_description(self.guild_id, DEFAULT_RAID_TEAM_ID, "Default team note")
        draft = RaidDraft(self.guild_id, 456)
        draft.select_team(team_id)
        self.assertEqual(draft.data["description"], "Bring fire resistance")
        draft.data["description"] = "This week's instructions"
        draft.select_team(team_id)
        self.assertEqual(draft.data["description"], "This week's instructions")
        draft.select_team(DEFAULT_RAID_TEAM_ID)
        self.assertEqual(draft.data["description"], "Default team note")


class RaidTeamViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_remove_picks_a_custom_team_and_stops_its_future_schedule(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        guild_id = 123
        team_id = save_raid_team_name(guild_id, "Hyjal Team")
        other_id = save_raid_team_name(guild_id, "Onyxia Team")
        raid = {"guild_id": guild_id, "raid_team_id": team_id, "users": {"21": {"status": "sign"}},
                "is_recurring": True, "recurring_interval_days": 7}
        save_signups({"3": raid}, guild_id)
        panel_id = create_scheduling_panel(guild_id, 456, team_id)
        set_panel_message_id(guild_id, panel_id, 789)
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message))
        guild = SimpleNamespace(id=guild_id, get_channel=Mock(return_value=channel))
        interaction = SimpleNamespace(
            guild_id=guild_id, guild=guild, message=None, response=SimpleNamespace(defer=AsyncMock()),
            permissions=SimpleNamespace(administrator=True),
        )

        with patch("views.guild_admin.raid_team_views.edit_setup_panel", new_callable=AsyncMock) as edit:
            await RaidTeamsView(guild_id).remove_team.callback(interaction)
            picker = edit.call_args.kwargs["view"]
            self.assertIsInstance(picker, RaidTeamRemovalPicker)
            self.assertEqual({option.value for option in picker.team_select.options}, {team_id, other_id})
            await picker.confirm_selection(interaction, team_id)
            confirm = edit.call_args.kwargs["view"]
            self.assertIsInstance(confirm, ConfirmRaidTeamRemovalView)
            self.assertIn(team_id, get_raid_teams(guild_id))
            self.assertTrue(is_recurring_signup(raid))
            await confirm.confirm.callback(interaction)
            self.assertIsInstance(edit.call_args.kwargs["view"], RaidTeamsView)

        self.assertEqual(set(get_raid_teams(guild_id)), {DEFAULT_RAID_TEAM_ID, other_id})
        self.assertEqual(load_signups(guild_id)["3"], raid)
        self.assertFalse(is_recurring_signup(raid))
        self.assertIsNone(get_panel(load_scheduling(guild_id), panel_id)["message_id"])
        message.edit.assert_awaited_once()
        self.assertIsNone(message.edit.call_args.kwargs["view"])

    async def test_setup_and_raid_builder_expose_named_team_options(self):
        teams = {
            DEFAULT_RAID_TEAM_ID: {"name": "Default Raid Team", "member_ids": ["11"]},
            "hyjal": {"name": "Hyjal Team", "member_ids": ["21", "22"], "leader_id": "21"},
        }
        with patch("views.guild_admin.raid_team_views.get_raid_teams", return_value=teams):
            setup = RaidTeamsView(123)
        self.assertTrue(any(getattr(item, "label", "") == "Create Team" for item in setup.children))
        self.assertEqual({option.value for option in setup.team_select.options}, {"default", "hyjal"})
        self.assertEqual(RaidTeamMembersView("hyjal", remove=False).select_members.max_values, 25)
        detail = RaidTeamDetailView("hyjal", "Hyjal Team")
        self.assertIn("Default Raid Leader", [item.label for item in detail.children])
        self.assertIn("Default Description", [item.label for item in detail.children])

        draft = RaidDraft(123, 456, {"raid_type": "hyjal_summit"})
        with patch("views.raid_builder.raid_team_select_view.get_raid_teams", return_value=teams):
            picker = SignupRaidTeamView(draft, editing=True)
        interaction = SimpleNamespace(guild_id=123, guild=SimpleNamespace(id=123, name="Test Guild"))
        with (
            patch("views.raid_builder.raid_builder_view.safe_panel_edit", new_callable=AsyncMock) as edit,
            patch("views.raid_builder.raid_builder_helpers.get_signup_raid_team", return_value=teams["hyjal"]),
            patch("views.raid_builder.raid_builder_helpers.get_default_description", return_value=""),
        ):
            await picker.select_signup_team(interaction, "hyjal")
        view = edit.call_args.kwargs["view"]
        self.assertEqual(view.draft.data["raid_team_id"], "hyjal")
        self.assertEqual(view.draft.data["leader"], "<@21>")
        preview = edit.call_args.kwargs["embed"]
        self.assertEqual(next(field.value for field in preview.fields if field.name == "Leader"), "<@21>")
        self.assertEqual(len(view.to_components()), 3)
