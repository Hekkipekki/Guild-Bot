import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from zoneinfo import ZoneInfo

import discord

from constants.raid_types import RAID_TYPES
from data.scheduling_store import get_panel, load_scheduling, save_scheduling
from data.signup_store import load_signups, save_signups
from services.guild.guild_settings_service import (
    get_raid_weekdays_by_type,
    get_team_scheduling_channel_id,
    set_raid_weekdays,
    set_scheduling_channel_id,
    set_team_scheduling_channel_id,
)
from services.guild.raid_team_service import DEFAULT_RAID_TEAM_ID, save_raid_team_name, update_raid_team_members
from services.scheduling.scheduling_absence_service import remove_user_absences
from services.scheduling.scheduling_service import (
    add_absence,
    build_scheduling_overview,
    build_scheduling_embed,
    create_scheduling_panel,
    get_raid_dates_ahead,
    set_panel_message_id,
)
from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_team, get_team_scheduling_panels
from services.scheduling.scheduling_signup_sync_service import apply_scheduled_absences_to_signup, sync_member_scheduling
from views.guild_admin.guild_admin_manage_views import (
    RaidWeekdaysTypeSelect, SchedulingChannelManageView, SchedulingChannelSelect, SchedulingTeamPicker,
)
from views.guild_admin.guild_admin_view import SchedulingSetupButton
from views.guild_admin.raid_team_views import RaidTeamDetailView
from views.scheduling.scheduling_message_view import (
    AbsenceDateSelect, AbsenceRaidView, AbsenceView, AbsentButton, SchedulingReasonModal,
)


GUILD_ID = 123
HYJAL = "hyjal_summit"
ONYXIA = "onyxias_lair"


class RaidSchedulingTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        self.panel_id = create_scheduling_panel(GUILD_ID, 456)

    def test_weekdays_are_independent_and_unconfigured_raids_have_no_dates(self):
        self.assertEqual(get_raid_dates_ahead(GUILD_ID, HYJAL), [])
        self.assertTrue(set_raid_weekdays(GUILD_ID, HYJAL, [2]))
        self.assertTrue(set_raid_weekdays(GUILD_ID, ONYXIA, [6]))
        self.assertEqual({day.weekday() for day in get_raid_dates_ahead(GUILD_ID, HYJAL)}, {2})
        self.assertEqual({day.weekday() for day in get_raid_dates_ahead(GUILD_ID, ONYXIA)}, {6})
        set_raid_weekdays(GUILD_ID, HYJAL, [])
        self.assertEqual(get_raid_weekdays_by_type(GUILD_ID)[HYJAL], [])
        self.assertEqual(get_raid_weekdays_by_type(GUILD_ID)[ONYXIA], [6])

    def test_same_day_absences_are_scoped_and_legacy_absences_still_apply(self):
        set_raid_weekdays(GUILD_ID, HYJAL, [2])
        set_raid_weekdays(GUILD_ID, ONYXIA, [2])
        raid_date = get_raid_dates_ahead(GUILD_ID, HYJAL)[0]
        date_iso = raid_date.isoformat()

        data = load_scheduling(GUILD_ID)
        panel = get_panel(data, self.panel_id)
        panel["absences"][date_iso] = {"11": {"name": "Legacy", "reason": "Vacation"}}
        save_scheduling(GUILD_ID, data)
        self.assertTrue(add_absence(
            GUILD_ID, self.panel_id, raid_type=HYJAL, user_id=22,
            display_name="Hyjal player", dates=[date_iso], reason="Work",
        ))
        self.assertTrue(add_absence(
            GUILD_ID, self.panel_id, raid_type=ONYXIA, user_id=22,
            display_name="Onyxia player", dates=[date_iso], reason="Family",
        ))
        create_scheduling_panel(GUILD_ID, 456)

        base_signup = {
            "guild_id": GUILD_ID,
            "start_ts": int(datetime(
                raid_date.year, raid_date.month, raid_date.day, 19, tzinfo=ZoneInfo("Europe/Stockholm"),
            ).timestamp()),
            "raid_team_id": DEFAULT_RAID_TEAM_ID,
            "expected_players": ["11", "22"],
        }
        hyjal = {**base_signup, "raid_type": HYJAL}
        self.assertEqual(apply_scheduled_absences_to_signup(hyjal), 2)
        self.assertEqual(hyjal["users"]["22"]["note"], "Work")

        self.assertEqual(remove_user_absences(GUILD_ID, self.panel_id, user_id=22, raid_type=HYJAL), 1)
        hyjal = {**base_signup, "raid_type": HYJAL}
        onyxia = {**base_signup, "raid_type": ONYXIA}
        self.assertEqual(apply_scheduled_absences_to_signup(hyjal), 1)
        self.assertEqual(apply_scheduled_absences_to_signup(onyxia), 2)
        self.assertEqual(onyxia["users"]["22"]["note"], "Family")

        fields = {field.name: field.value for field in build_scheduling_embed(GUILD_ID, self.panel_id).fields}
        self.assertNotIn("Onyxia player", fields["Hyjal Summit"])
        self.assertIn("Onyxia player", fields[RAID_TYPES[ONYXIA][0]])
        self.assertIn("Legacy", fields["Existing absences for all raids"])

    def test_teams_have_separate_weekdays_channels_and_absences_for_the_same_raid(self):
        first = save_raid_team_name(GUILD_ID, "Thursday Team")
        second = save_raid_team_name(GUILD_ID, "Weekend Team")
        set_scheduling_channel_id(GUILD_ID, 456)
        set_team_scheduling_channel_id(GUILD_ID, first, 789)
        set_raid_weekdays(GUILD_ID, HYJAL, [3], first)
        set_raid_weekdays(GUILD_ID, HYJAL, [3, 6], second)

        self.assertEqual(get_team_scheduling_channel_id(GUILD_ID, first), 789)
        self.assertEqual(get_team_scheduling_channel_id(GUILD_ID, second), 456)
        self.assertEqual({day.weekday() for day in get_raid_dates_ahead(GUILD_ID, HYJAL, team_id=first)}, {3})
        self.assertEqual({day.weekday() for day in get_raid_dates_ahead(GUILD_ID, HYJAL, team_id=second)}, {3, 6})
        self.assertEqual(len(get_team_scheduling_panels(GUILD_ID)), 1)

        first_panel = create_scheduling_panel(GUILD_ID, 789, first)
        second_panel = create_scheduling_panel(GUILD_ID, 456, second)
        raid_date = get_raid_dates_ahead(GUILD_ID, HYJAL, team_id=first)[0]
        self.assertTrue(add_absence(
            GUILD_ID, first_panel, raid_type=HYJAL, user_id=22,
            display_name="Raider", dates=[raid_date.isoformat()], reason="Work",
        ))

        base_signup = {
            "guild_id": GUILD_ID,
            "start_ts": int(datetime.combine(
                raid_date, datetime.min.time(), tzinfo=ZoneInfo("Europe/Stockholm"),
            ).timestamp()),
            "raid_type": HYJAL,
            "expected_players": ["22"],
        }
        self.assertEqual(apply_scheduled_absences_to_signup({**base_signup, "raid_team_id": first}), 1)
        self.assertEqual(apply_scheduled_absences_to_signup({**base_signup, "raid_team_id": second}), 0)
        self.assertNotIn("Work", str(build_scheduling_embed(GUILD_ID, second_panel).to_dict()))

        set_team_scheduling_channel_id(GUILD_ID, first, None)
        self.assertEqual(get_team_scheduling_channel_id(GUILD_ID, first), 456)


class RaidSchedulingViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_member_without_admin_reports_an_absence_in_their_team_and_updates_existing_raid(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        team = save_raid_team_name(GUILD_ID, "Thursday Team")
        other = save_raid_team_name(GUILD_ID, "Weekend Team")
        update_raid_team_members(GUILD_ID, team, [22], remove=False)
        set_scheduling_channel_id(GUILD_ID, 456)
        central_id = create_scheduling_panel(GUILD_ID, 456)
        set_panel_message_id(GUILD_ID, central_id, 111)
        team_panel_id = create_scheduling_panel(GUILD_ID, 456, team)
        create_scheduling_panel(GUILD_ID, 456, other)
        start = datetime.now(ZoneInfo("Europe/Stockholm")) + timedelta(days=1)
        date_iso = start.date().isoformat()
        original = {"status": "sign", "name": "Raider", "note": "Original note", "class": "Druid", "spec": "Balance"}
        raid = {"guild_id": GUILD_ID, "channel_id": 456, "start_ts": int(start.timestamp()),
                "raid_type": HYJAL, "expected_players": ["22"], "users": {"22": original}}
        save_signups({"200": {**raid, "raid_team_id": team}, "201": {**raid, "raid_team_id": other}}, GUILD_ID)
        member = SimpleNamespace(id=22, display_name="Raider", guild_permissions=discord.Permissions.none())
        interaction = SimpleNamespace(
            guild_id=GUILD_ID, user=member, message=SimpleNamespace(id=111), client=Mock(),
            response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
            edit_original_response=AsyncMock(),
        )
        with (
            patch("views.scheduling.scheduling_message_view._schedule_close"),
            patch("views.scheduling.scheduling_message_view.refresh_scheduling_message",
                  new=AsyncMock(return_value=(True, "Updated"))),
            patch("services.scheduling.scheduling_signup_sync_service.refresh_signup_message_by_id", new=AsyncMock()),
        ):
            await AbsentButton(central_id).callback(interaction)
            picker = interaction.response.send_message.await_args.kwargs["view"]
            self.assertIsInstance(picker, AbsenceRaidView)
            self.assertEqual(picker.panel_id, team_panel_id)
            self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
            modal = SchedulingReasonModal(picker.panel_id, HYJAL, [date_iso])
            with patch.object(type(modal.reason), "value", new_callable=PropertyMock, return_value="Working late"):
                await modal.on_submit(interaction)

            signups = load_signups(GUILD_ID)
            self.assertEqual(signups["200"]["users"]["22"]["status"], "absence")
            self.assertEqual(signups["200"]["users"]["22"]["note"], "Working late")
            self.assertEqual(signups["201"]["users"]["22"]["status"], "sign")
            overview = build_scheduling_overview(GUILD_ID, 456)
            matching, unrelated = overview.fields[1:]
            self.assertIn("Working late", matching.value)
            self.assertNotIn("Working late", unrelated.value)

            remove_user_absences(GUILD_ID, team_panel_id, user_id=22, raid_type=HYJAL)
            await sync_member_scheduling(interaction.client, GUILD_ID, team, 22)
            restored = load_signups(GUILD_ID)["200"]["users"]["22"]
            self.assertEqual((restored["status"], restored["note"]), ("sign", "Original note"))

    async def test_date_selection_updates_the_panel_before_opening_the_reason_form(self):
        options = [discord.SelectOption(label="W.51 Wed 16/12", value="2026-12-16")]
        with patch("views.scheduling.scheduling_message_view.build_absence_options", return_value=options):
            view = AbsenceView(str(GUILD_ID), GUILD_ID, 22, HYJAL)
        select = next(item for item in view.children if isinstance(item, AbsenceDateSelect))
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock(), send_modal=AsyncMock()))

        self.assertTrue(view.confirm_dates.disabled)
        with patch.object(AbsenceDateSelect, "values", new_callable=PropertyMock, return_value=["2026-12-16"]):
            await select.callback(interaction)
        interaction.response.edit_message.assert_awaited_once()
        interaction.response.send_modal.assert_not_called()
        self.assertIn(options[0].label, view.prompt)
        self.assertTrue(select.options[0].default)
        self.assertFalse(view.confirm_dates.disabled)

        await view.confirm_dates.callback(interaction)
        modal = interaction.response.send_modal.call_args.args[0]
        self.assertIsInstance(modal, SchedulingReasonModal)
        self.assertEqual((modal.raid_type, modal.dates), (HYJAL, ["2026-12-16"]))

    async def test_setup_opens_the_selected_team_and_preserves_its_scope(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        team = save_raid_team_name(GUILD_ID, "Thursday Team")
        set_scheduling_channel_id(GUILD_ID, 456)
        set_raid_weekdays(GUILD_ID, HYJAL, [2])
        set_raid_weekdays(GUILD_ID, HYJAL, [3], team)
        interaction = SimpleNamespace(
            guild_id=GUILD_ID, guild=SimpleNamespace(id=GUILD_ID), client=None, message=None,
            response=SimpleNamespace(defer=AsyncMock()),
        )

        with (
            patch("views.guild_admin.guild_admin_manage_views.edit_setup_panel", new_callable=AsyncMock) as edit,
            patch("services.scheduling.scheduling_panel_service.ensure_scheduling_panel_for_team",
                  new_callable=AsyncMock, return_value=(True, "Scheduling panel updated.")) as refresh,
        ):
            await SchedulingSetupButton().callback(interaction)
            picker = edit.call_args.kwargs["view"]
            self.assertIsInstance(picker, SchedulingTeamPicker)
            self.assertEqual({option.value for option in picker.team_select.options}, {DEFAULT_RAID_TEAM_ID, team})
            self.assertIn("<#456>", edit.call_args.kwargs["content"])

            with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=[team]):
                await picker.team_select.callback(interaction)
            settings = edit.call_args.kwargs["view"]
            self.assertIsInstance(settings, SchedulingChannelManageView)
            self.assertIn("Thursday Team", edit.call_args.kwargs["content"])

            channel_select = next(item for item in settings.children if isinstance(item, SchedulingChannelSelect))
            with patch.object(SchedulingChannelSelect, "values", new_callable=PropertyMock,
                              return_value=[SimpleNamespace(id=789)]):
                await channel_select.callback(interaction)
            self.assertEqual(get_team_scheduling_channel_id(GUILD_ID, team), 789)
            self.assertEqual(get_team_scheduling_channel_id(GUILD_ID, DEFAULT_RAID_TEAM_ID), 456)

            settings = edit.call_args.kwargs["view"]
            raid_select = next(item for item in settings.children if isinstance(item, RaidWeekdaysTypeSelect))
            self.assertEqual({option.value for option in raid_select.options}, {"barrow_deeps", HYJAL, ONYXIA})
            with patch.object(RaidWeekdaysTypeSelect, "values", new_callable=PropertyMock, return_value=[HYJAL]):
                await raid_select.callback(interaction)
            weekdays = edit.call_args.kwargs["view"]
            self.assertEqual(weekdays.selected_weekdays, [3])
            weekdays.selected_weekdays = [6]
            await weekdays.confirm.callback(interaction)
            refresh.assert_awaited_with(None, interaction.guild, team)
            self.assertEqual(get_raid_weekdays_by_type(GUILD_ID, team)[HYJAL], [6])
            self.assertEqual(get_raid_weekdays_by_type(GUILD_ID)[HYJAL], [2])

            await edit.call_args.kwargs["view"].back.callback(interaction)
            picker = edit.call_args.kwargs["view"]
            self.assertIsInstance(picker, SchedulingTeamPicker)
            self.assertEqual([option.value for option in picker.team_select.options if option.default], [team])

            await RaidTeamDetailView(team, "Thursday Team").scheduling.callback(interaction)
            settings = edit.call_args.kwargs["view"]
            with patch("views.guild_admin.raid_team_views.open_raid_team", new_callable=AsyncMock) as open_team:
                await settings.back.callback(interaction)
            open_team.assert_awaited_once_with(interaction, team)

    async def test_empty_calendar_still_opens(self):
        with patch("views.scheduling.scheduling_message_view.build_absence_options", return_value=[]):
            empty = AbsenceView(str(GUILD_ID), GUILD_ID, 22, ONYXIA)
        self.assertIn("No dates are available", empty.prompt)
        self.assertTrue(all(hasattr(item, "label") for item in empty.children))

    async def test_moving_a_team_panel_retires_its_old_message(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))
        team = save_raid_team_name(GUILD_ID, "Thursday Team")
        panel_id = create_scheduling_panel(GUILD_ID, 789, team)
        set_panel_message_id(GUILD_ID, panel_id, 111)
        set_team_scheduling_channel_id(GUILD_ID, team, 456)

        old_message = SimpleNamespace(edit=AsyncMock())
        old_channel = SimpleNamespace(id=789, fetch_message=AsyncMock(return_value=old_message))
        new_channel = SimpleNamespace(
            id=456, fetch_message=AsyncMock(), send=AsyncMock(return_value=SimpleNamespace(id=222)),
        )
        guild = SimpleNamespace(id=GUILD_ID, get_channel=Mock(side_effect={789: old_channel, 456: new_channel}.get))

        ok, message = await ensure_scheduling_panel_for_team(None, guild, team)
        self.assertTrue(ok, message)
        old_message.edit.assert_awaited_once()
        self.assertIsNone(old_message.edit.call_args.kwargs["embed"])
        new_channel.send.assert_awaited_once()
        self.assertEqual(get_panel(load_scheduling(GUILD_ID), panel_id)["message_id"], "222")
