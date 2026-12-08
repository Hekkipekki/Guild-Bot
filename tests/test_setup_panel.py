import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS, SHORT_CONFIRMATION_AUTO_DELETE_SECONDS
from views.guild_admin import setup_panel
from views.guild_admin.guild_admin_view import GuildSetupView
from views.guild_admin.raid_team_views import RaidTeamDetailView, RaidTeamMembersView
from views.guild_admin.setup_validation_view import SetupValidationView


class SetupPanelTests(unittest.IsolatedAsyncioTestCase):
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
