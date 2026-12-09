import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from cogs.guild_admin import GuildAdminCommands
from services.guild.guild_settings_service import add_raid_control_user, remove_raid_control_user
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS, SHORT_CONFIRMATION_AUTO_DELETE_SECONDS
from views.guild_admin import setup_panel
from views.guild_admin.guild_admin_manage_views import ConfirmUserSelectionView, SchedulingTeamPicker
from views.guild_admin.guild_admin_view import GuildSetupView, LanguageView
from views.guild_admin.profession_setup_view import ProfessionSetupView
from views.guild_admin.raid_team_views import (
    ConfirmRaidTeamRemovalView, RaidTeamDetailView, RaidTeamMembersView, RaidTeamNameModal,
)
from views.guild_admin.setup_validation_view import SetupValidationView


class SetupPanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_delegated_admin_can_open_and_use_setup_only_in_their_guild(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("data.guild_data.GUILDS_ROOT", root))
        denied = self.enterContext(patch.object(setup_panel, "send_panel_error", new_callable=AsyncMock))
        self.enterContext(patch("cogs.guild_admin.start_setup_timer", new_callable=AsyncMock))
        add_raid_control_user(9, 42)
        interaction = Mock(spec=discord.Interaction)
        interaction.guild_id = 9
        interaction.guild = SimpleNamespace(id=9, name="Example Guild")
        interaction.user = SimpleNamespace(id=42, guild_permissions=discord.Permissions.none())
        interaction.response = SimpleNamespace(send_message=AsyncMock())
        cog = GuildAdminCommands(None)
        command = GuildAdminCommands.setup_panel

        self.assertIsNone(command.default_permissions)
        await command.callback(cog, interaction)
        opened = interaction.response.send_message.await_args.kwargs["view"]
        self.assertIsInstance(opened, GuildSetupView)
        stages = (
            opened, ProfessionSetupView("overview", {}), LanguageView("en"),
            SchedulingTeamPicker(9, None), ConfirmUserSelectionView(mode="add"),
            ConfirmRaidTeamRemovalView("team"), RaidTeamNameModal(), SetupValidationView(),
        )
        for stage in stages:
            self.assertTrue(await stage.interaction_check(interaction), type(stage).__name__)

        interaction.guild_id = 10
        interaction.guild = SimpleNamespace(id=10, name="Another Guild")
        await command.callback(cog, interaction)
        interaction.response.send_message.assert_awaited_once()
        denied.assert_awaited_once()

        interaction.guild_id = 9
        interaction.guild = SimpleNamespace(id=9, name="Example Guild")
        remove_raid_control_user(9, 42)
        for stage in stages:
            self.assertFalse(await stage.interaction_check(interaction), type(stage).__name__)

        interaction.user.guild_permissions = discord.Permissions(administrator=True)
        await command.callback(cog, interaction)
        self.assertEqual(interaction.response.send_message.await_count, 2)

    async def test_setup_navigation_replaces_the_pending_deletion(self):
        message = SimpleNamespace(id=123)
        opener = SimpleNamespace(original_response=AsyncMock(return_value=message))
        interaction = SimpleNamespace(message=message)
        wait = asyncio.Event()

        async def hold_until_cleanup(interaction, delay):
            await wait.wait()

        with (
            patch.dict(setup_panel._timers, clear=True),
            patch.object(setup_panel, "safe_panel_edit", new_callable=AsyncMock),
            patch.object(setup_panel, "delete_interaction_after", side_effect=hold_until_cleanup) as delete,
        ):
            try:
                await setup_panel.start_setup_timer(opener)
                await asyncio.sleep(0)
                first_timer = setup_panel._timers[message.id][1]
                delete.assert_awaited_with(opener, SETUP_PANEL_IDLE_SECONDS)

                await setup_panel.edit_setup_panel(interaction, view=RaidTeamDetailView("team", "Team"))
                await asyncio.sleep(0)
                self.assertTrue(first_timer.cancelled())
                current = setup_panel._timers[message.id][1]
                delete.assert_awaited_with(interaction, SETUP_PANEL_IDLE_SECONDS)

                setup_panel.extend_setup_timer(SimpleNamespace(message=message))
                await asyncio.sleep(0)
                self.assertTrue(current.cancelled())
                delete.assert_awaited_with(interaction, SETUP_PANEL_IDLE_SECONDS)

                await setup_panel.edit_setup_panel(interaction, content="Setup closed.")
                await asyncio.sleep(0)
                delete.assert_awaited_with(interaction, SHORT_CONFIRMATION_AUTO_DELETE_SECONDS)
            finally:
                wait.set()
                await asyncio.gather(*(task for _, task in setup_panel._timers.values()))

    async def test_setup_views_allow_five_minutes_between_interactions(self):
        setup = GuildSetupView()
        self.assertNotIn("Signup Theme", [item.label for item in setup.children])
        for view in (setup, RaidTeamMembersView("team", remove=False), SetupValidationView()):
            self.assertEqual(view.timeout, SETUP_PANEL_IDLE_SECONDS)
