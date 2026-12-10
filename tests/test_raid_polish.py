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
from data.signup_store import load_signups, save_signups
from services.comp.comp_control_service import cancel_posted_comp
from services.comp.raidforge_export import build_raidforge_comp_url, posted_raidforge_url
from services.comp.raidforge_sync import apply_raidforge_groups, arrange_raidforge_groups, get_admin_edit_link
from services.raid.raid_message_cleanup import reconcile_deleted_raid_messages
from services.signup.signup_template_service import build_fake_users
from views.raid_builder.raid_builder_helpers import raid_description


class RaidMessagePolishTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", Path(directory)))

    async def test_nuke_removes_only_deleted_records(self):
        future = int(time.time()) + 1800
        signup = {"channel_id": 45, "start_ts": future, "guild_id": 123}
        save_signups({
            "11": {**signup, "comp_message_id": 12},
            "21": {**signup, "start_ts": 1000, "comp_message_id": 22},
            "31": {**signup, "comp_message_id": 32, "last_comp_data": {"group_1": []},
                   "reminders_disabled_reason": "comp_posted"},
            "41": {**signup, "channel_id": 65},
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

    async def test_manual_deletion_and_cancel_comp_write_last_empty_record(self):
        save_signups({"1": {"channel_id": 45, "guild_id": 123}}, 123)
        await SignupCommands(None).on_raw_message_delete(SimpleNamespace(guild_id=123, channel_id=45, message_id=1))
        self.assertEqual(load_signups(123), {})
        save_signups({"2": {"channel_id": 45, "comp_message_id": 9, "guild_id": 123}}, 123)
        message = SimpleNamespace(delete=AsyncMock())
        channel = SimpleNamespace(guild=SimpleNamespace(id=123), fetch_message=AsyncMock(return_value=message))
        ok, reason = await cancel_posted_comp(channel=channel, raid_id=2)
        self.assertTrue(ok, reason)
        self.assertIsNone(load_signups(123)["2"]["comp_message_id"])
        reconcile_deleted_raid_messages(123, 45, [9])
        self.assertIsNone(load_signups(123)["2"]["comp_message_id"])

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


    async def test_admin_sync_updates_post_and_keeps_original_comp_link(self):
        comp = {
            "raid_type": "barrow_deeps",
            "group_1": [["801", {"class": "Druid", "spec": "RestorationDruid", "role": "Healer", "name": "Herb"}]],
            "group_2": [["802", {"class": "Warrior", "spec": "ProtectionWarrior", "role": "Tank", "name": "Guard"}]],
        }
        save_signups({"10": {"channel_id": 45, "comp_message_id": 90, "users": {"801": {"name": "Herb"}},
                             "last_comp_data": comp}}, 123)
        public_url = build_raidforge_comp_url({**comp, "raid_id": "10"})
        private_url = get_admin_edit_link(123, "10")
        self.assertTrue(private_url.startswith(public_url + "&discord="))
        signup = load_signups(123)["10"]
        message = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(guild=SimpleNamespace(id=123), fetch_message=AsyncMock(return_value=message))
        bot = SimpleNamespace(get_channel=lambda channel_id: channel)
        tank = {"id": "protection_warrior", "name": "Guard", "role": "tank"}
        healer = {"id": "restoration_druid", "name": "Herb", "role": "heal"}
        roster = {"v": 2, "size": 10, "slots": [tank, None, None, None, None, healer, None, None, None, None]}

        invalid = {**roster, "slots": [None, *roster["slots"][1:]]}
        self.assertEqual(await apply_raidforge_groups(bot, "10", signup, invalid), "changed")
        message.edit.assert_not_awaited()
        self.assertEqual(await apply_raidforge_groups(bot, "10", signup, roster), "updated")
        message.edit.assert_awaited_once()
        edit = message.edit.await_args.kwargs
        self.assertTrue(next(field.value for field in edit["embed"].fields if field.name == "Group 1").endswith("Guard"))
        self.assertEqual([item.url for item in edit["view"].children if item.url], [public_url])
        saved = load_signups(123)["10"]
        self.assertEqual(saved["last_comp_data"]["group_1"][0][0], "802")
        self.assertEqual(saved["users"], signup["users"])


class RaidPolishTests(unittest.TestCase):
    def test_survival_exports_as_melee_and_keeps_existing_shared_comp_links(self):
        survival = {"name": "Hunter", "class": "Hunter", "spec": "Survival", "role": "Ranged"}
        comp = {"raid_type": "barrow_deeps", "raid_id": "1", "group_1": [["10", survival]]}
        encoded = build_raidforge_comp_url(comp).split("#comp=")[1]
        payload = json.loads(gzip.decompress(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))))
        self.assertEqual(payload["groups"][0], [["survival_hunter", "m", "Hunter"]])

        legacy_link = build_raidforge_comp_url(comp, legacy_survival=True)
        self.assertEqual(posted_raidforge_url("1", comp), legacy_link)
        for damage_role in ("melee", "ranged"):
            member = {"id": "survival_hunter", "name": "Hunter", "role": "dps", "damageRole": damage_role}
            roster = {"v": 2, "size": 10, "slots": [None] * 5 + [member] + [None] * 4}
            reordered = arrange_raidforge_groups(comp, roster)
            self.assertEqual(reordered["group_2"], comp["group_1"])
        reordered["raidforge_original_url"] = legacy_link
        reordered["raidforge_synced_roster"] = build_raidforge_comp_url(reordered, legacy_survival=True)
        self.assertEqual(posted_raidforge_url("1", reordered), legacy_link)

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
