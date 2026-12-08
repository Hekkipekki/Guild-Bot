import base64
import gzip
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from cogs.signup import SignupCommands
from data.attendance_store import load_attendance, save_attendance
from data.signup_store import load_signups, save_signups
from services.comp.comp_control_service import cancel_posted_comp
from services.comp.raidforge_export import build_raidforge_comp_url
from services.raid.raid_message_cleanup import reconcile_deleted_raid_messages
from services.signup.signup_template_service import build_fake_users
from views.raid_builder.raid_builder_helpers import raid_description


class RaidMessagePolishTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))

    async def test_nuke_removes_only_deleted_records_and_keeps_completed_attendance(self):
        future = int(time.time()) + 1800
        signup = {"channel_id": 45, "start_ts": future, "guild_id": 123}
        save_signups({
            "11": {**signup, "comp_message_id": 12},
            "21": {**signup, "start_ts": 1000, "comp_message_id": 22},
            "31": {**signup, "comp_message_id": 32, "last_comp_data": {"group_1": []},
                   "attendance_snapshot_created": True, "reminders_disabled_reason": "comp_posted"},
            "41": {**signup, "channel_id": 65},
        }, 123)
        save_attendance({
            "11": {"channel_id": 45, "comp_message_id": 12},
            "21": {"channel_id": 45, "comp_message_id": 22, "players": {"555": {"attendance_status": "attending"}}},
            "31": {"channel_id": 45, "comp_message_id": 32},
        }, 123)
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            channel=SimpleNamespace(id=45, purge=AsyncMock(
                return_value=[SimpleNamespace(id=value) for value in (11, 12, 21, 22, 32, 41)],
            )),
            message=SimpleNamespace(delete=AsyncMock()),
            send=AsyncMock(return_value=SimpleNamespace(delete=AsyncMock())),
        )
        await SignupCommands.nuke.callback(SignupCommands(None), ctx)
        signups = load_signups(123)
        self.assertEqual(set(signups), {"31", "41"})
        self.assertIsNone(signups["31"]["comp_message_id"])
        self.assertNotIn("last_comp_data", signups["31"])
        self.assertNotIn("reminders_disabled_reason", signups["31"])
        attendance = load_attendance(123)
        self.assertEqual(set(attendance), {"21"})
        self.assertIsNone(attendance["21"]["comp_message_id"])
        self.assertEqual(attendance["21"]["players"]["555"]["attendance_status"], "attending")

    async def test_manual_deletion_and_cancel_comp_write_last_empty_record(self):
        save_signups({"1": {"channel_id": 45, "guild_id": 123}}, 123)
        await SignupCommands(None).on_raw_message_delete(SimpleNamespace(guild_id=123, channel_id=45, message_id=1))
        self.assertEqual(load_signups(123), {})
        save_signups({"2": {"channel_id": 45, "comp_message_id": 9, "guild_id": 123}}, 123)
        save_attendance({"2": {"channel_id": 45, "comp_message_id": 9}}, 123)
        message = SimpleNamespace(delete=AsyncMock())
        channel = SimpleNamespace(guild=SimpleNamespace(id=123), fetch_message=AsyncMock(return_value=message))
        ok, reason = await cancel_posted_comp(channel=channel, raid_id=2)
        self.assertTrue(ok, reason)
        self.assertEqual(load_attendance(123), {})
        self.assertIsNone(load_signups(123)["2"]["comp_message_id"])
        reconcile_deleted_raid_messages(123, 45, [9])
        self.assertEqual(load_attendance(123), {})

    async def test_reply_template_preserves_real_signups(self):
        save_signups({
            "1": {"channel_id": 45, "raid_type": "hyjal_summit", "users": {"100": {"name": "Real"}, "demo_8": {}}},
        }, 123)
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123), channel=SimpleNamespace(id=45),
            message=SimpleNamespace(reference=SimpleNamespace(message_id=1), delete=AsyncMock()),
            send=AsyncMock(return_value=SimpleNamespace(delete=AsyncMock())),
        )
        with patch("cogs.signup.refresh_signup_message_by_id", new_callable=AsyncMock, return_value=True) as refresh:
            await SignupCommands.template.callback(SignupCommands(None), ctx)
        refresh.assert_awaited_once_with(ctx.channel, 1)
        users = load_signups(123)["1"]["users"]
        self.assertEqual(len(users), 26)
        self.assertEqual(users["100"]["name"], "Real")


class RaidPolishTests(unittest.TestCase):
    def test_test_roster_sizes_and_status_coverage(self):
        for size in (10, 20, 40):
            with self.subTest(size=size):
                players = build_fake_users(size)
                self.assertEqual(len(players), size + 5)
                self.assertEqual(sum(player["status"] == "sign" for player in players.values()), size)
                self.assertEqual({player["status"] for player in players.values()},
                                 {"sign", "bench", "late", "tentative", "absence"})

    def test_generated_raid_description_uses_latest_selected_time(self):
        data = {"raid_type": "hyjal_summit", "time": "19:37"}
        text = raid_description(data, {"name": "Team Alpha"})
        self.assertIn("Team Alpha", text)
        self.assertIn("Hyjal Summit", text)
        self.assertIn("19:37", text)
        data["time"] = "20:45"
        self.assertIn("20:45", raid_description(data, {"name": "Team Alpha"}))
        data["description"] = "Custom description"
        self.assertEqual(raid_description(data, {"name": "Team Alpha"}), "Custom description")

    def test_raidforge_payload_keeps_group_index_names_and_feral_role(self):
        comp = {
            "raid_type": "onyxias_lair",
            "group_1": [["12345", {"class": "Druid", "spec": "Feral Druid", "role": "Tank", "name": "Åke"}]],
            "group_8": [["67890", {"class": "Priest", "spec": "Shadow", "role": "Ranged", "name": "ShadowOne"}]],
            "bench_players": [["benched", {"name": "BenchOne"}]],
        }
        url = build_raidforge_comp_url(comp)
        token = url.split("#comp=")[1]
        decoded = gzip.decompress(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
        payload = json.loads(decoded)
        self.assertEqual(payload["size"], 40)
        self.assertEqual(payload["groups"][0], [["feral_druid", "t", "Åke"]])
        self.assertEqual(payload["groups"][7], [["shadow_priest", "r", "ShadowOne"]])
        self.assertNotIn("12345", decoded.decode())
        self.assertNotIn("BenchOne", decoded.decode())