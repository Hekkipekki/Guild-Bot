import asyncio
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zipfile import ZipFile

import discord

from cogs.reminders import ReminderCog
from data.guild_backups import create_guild_backup
from data.guild_data import read_json, write_json
from data.signup_store import load_signups, save_signups
from utils.discord_utils import _panel_timers, delete_interaction_after, extend_ephemeral_panel


class RuntimeReliabilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.guilds = self.root / "guilds"
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", self.guilds))

    def test_backup_covers_runtime_files_and_keeps_last_readable_data(self):
        path = self.guilds / "123" / "signups.json"
        write_json(path, {"100": {"start_ts": 100}})
        write_json(path, {"101": {"start_ts": 101}})
        for name in ("guild_settings", "characters", "scheduling", "raid_templates", "professions"):
            write_json(path.with_name(name + ".json"), {"sample": name})
        snapshot, files = create_guild_backup()
        self.assertEqual(files, 6)
        with ZipFile(snapshot) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(json.loads(archive.read("guilds/123/signups.json")), {"101": {"start_ts": 101}})
            self.assertEqual(json.loads(archive.read("guilds/123/characters.json")), {"sample": "characters"})
        path.write_text("invalid JSON", encoding="utf-8")
        self.assertEqual(read_json(path, {}), {"100": {"start_ts": 100}})
        self.assertEqual(create_guild_backup(), (snapshot, 0))

    async def test_reminder_preserves_a_signup_changed_while_discord_was_sending(self):
        start = int(time.time()) + 48 * 3600 - 20
        signup = {"start_ts": start, "channel_id": 456, "expected_players": ["123"], "users": {}}
        save_signups({"100": signup}, 1)

        async def send_reminder(*args, **kwargs):
            live = load_signups(1)
            live["100"]["users"]["123"] = {"status": "sign"}
            save_signups(live, 1)
            return SimpleNamespace(id=200)

        channel = SimpleNamespace(fetch_message=AsyncMock(), send=AsyncMock(side_effect=send_reminder))
        guild = SimpleNamespace(get_channel=Mock(return_value=channel))
        cog = SimpleNamespace(bot=SimpleNamespace(get_guild=Mock(return_value=guild)))
        await ReminderCog.reminder_loop.coro(cog)
        live = load_signups(1)["100"]
        self.assertEqual(live["users"]["123"]["status"], "sign")
        self.assertEqual(live["missing_reminder_message_id"], 200)
        self.assertTrue(live["missing_signup_reminders_sent"]["2880"])

    async def test_activity_extends_the_message_idle_timer(self):
        source = SimpleNamespace(id=83, flags=SimpleNamespace(ephemeral=True))
        original = SimpleNamespace(original_response=AsyncMock(return_value=source),
                                   delete_original_response=AsyncMock())
        edited = SimpleNamespace(
            message=source, response=SimpleNamespace(type=discord.InteractionResponseType.message_update),
            delete_original_response=AsyncMock(),
        )
        task = asyncio.create_task(delete_interaction_after(original, 0.02))
        await asyncio.sleep(0)
        _panel_timers[source.id].deadline -= 0.01
        prior = _panel_timers[source.id].deadline
        extend_ephemeral_panel(edited)
        self.assertGreater(_panel_timers[source.id].deadline, prior)
        await task
        edited.delete_original_response.assert_awaited_once()
        original.delete_original_response.assert_not_awaited()
