import asyncio
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import discord

from cogs.reminders import ReminderCog
from data.guild_settings_store import get_guild_settings, update_guild_settings
from data.signup_store import load_signups, save_signups
from logic.embed.signup_embed import build_signup_embed
from services.comp.comp_description import automatic_signup_description
from utils.localization import activate_language, guild_language, tr
from views.guild_admin.guild_admin_view import GuildSetupView, LanguageButton, LanguageView
from views.help.help_view import build_help_home_embed
from views.raid_builder.raid_builder_steps import RaidDraft, RaidStep, build_raid_step


class GuildLocalizationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", root))
        self.addCleanup(activate_language, None)

    async def test_admin_can_switch_language_and_only_their_guild_changes(self):
        member = SimpleNamespace(guild_permissions=discord.Permissions(administrator=True))
        guild = SimpleNamespace(id=1, name="Test Guild")
        interaction = SimpleNamespace(guild=guild, guild_id=1, user=member, client=Mock())
        with (
            patch("views.guild_admin.guild_admin_view.edit_setup_panel", new_callable=AsyncMock) as edit,
            patch("services.bot.localized_panel_service.refresh_localized_panels", new_callable=AsyncMock) as refresh,
        ):
            await LanguageButton().callback(interaction)
            picker = edit.call_args.kwargs["view"]
            self.assertIsInstance(picker, LanguageView)
            self.assertEqual([option.label for option in picker.selector.options], ["English", "Svenska"])
            with patch.object(discord.ui.Select, "values", new_callable=PropertyMock, return_value=["sv"]):
                await picker.select(interaction)
            await asyncio.sleep(0)
            refresh.assert_awaited_once()
            self.assertEqual(get_guild_settings(1)["language"], "sv")
            self.assertEqual(guild_language(2), "en")
            self.assertIn("Språk", [item.label for item in edit.call_args.kwargs["view"].children])
            self.assertEqual(build_help_home_embed().title, "Hjälp för Guild Bot")
            text, _ = build_raid_step(RaidDraft(1, 100), RaidStep.RAID)
            self.assertIn("Välj en raid", text)
            activate_language(2)
            self.assertIn("Language", [item.label for item in GuildSetupView().children])
            self.assertEqual(build_help_home_embed().title, "Guild Bot Help")

    async def test_localizes_old_generated_signup_copy_and_preserves_a_custom_description(self):
        update_guild_settings(1, {"language": "sv"})
        activate_language(None)
        generated = automatic_signup_description("Barrow Deeps (10 players)", None, "20:00")
        activate_language(1)
        signup = {"raid_type": "barrow_deeps", "raid_team_id": "open", "raid_team_name": "Open signup", "users": {}}
        embed = build_signup_embed("Barrow Deeps (10 players)", generated, signup)
        self.assertIn("Anmäl dig till", embed.description)
        self.assertEqual(embed.title, "Barrow Deeps (10 spelare)")
        custom = build_signup_embed("Team Alpha", "Bring your favourite snacks.", signup)
        self.assertEqual(custom.title, "Team Alpha")
        self.assertIn("Bring your favourite snacks.", custom.description)

    async def test_one_hour_reminder_is_translated_after_the_comp_and_sent_only_once(self):
        update_guild_settings(1, {"language": "sv"})
        start = int(time.time()) + 59 * 60
        signup = {
            "title": "Barrow Deeps", "start_ts": start, "channel_id": 456, "raid_team_id": "default",
            "users": {"123": {"status": "sign"}, "124": {"status": "absence"}}, "comp_message_id": 300,
            "reminders_disabled": True, "reminders_disabled_reason": "comp_posted",
        }
        save_signups({"100": signup}, 1)
        channel = SimpleNamespace(fetch_message=AsyncMock(), send=AsyncMock(return_value=SimpleNamespace(id=200)))
        guild = SimpleNamespace(get_channel=Mock(return_value=channel))
        cog = object.__new__(ReminderCog)
        cog.bot = SimpleNamespace(get_guild=Mock(return_value=guild))
        await ReminderCog.reminder_loop.coro(cog)
        await ReminderCog.reminder_loop.coro(cog)
        channel.send.assert_awaited_once()
        body = channel.send.call_args.args[0]
        self.assertIn("Raiden börjar", body)
        self.assertIn("förbrukningsvaror", body)
        self.assertIn("<@123>", body)
        self.assertNotIn("<@124>", body)
        self.assertNotIn("bonus rolls", body)
        self.assertEqual(load_signups(1)["100"]["signed_reminder_message_id"], 200)
        self.assertEqual(tr("Check your consumables and gear before the raid starts.", language="en"),
                         "Check your consumables and gear before the raid starts.")
