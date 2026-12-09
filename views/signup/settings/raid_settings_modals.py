import asyncio
import discord

from utils.localization import LocalizedModal, tr

from services.raid.raid_admin_service import (
    update_raid_title,
    update_raid_description,
    update_raid_leader,
    update_raid_time_only,
    update_raid_date_only,
)

from services.comp.comp_message_service import refresh_existing_comp_message
from services.signup.signup_refresh_service import refresh_signup_message_by_id

from utils.discord_utils import delete_interaction_after
from utils.panel_helpers import safe_panel_edit
from utils.ui_timing import (
    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
    RAID_CONTROL_AUTO_DELETE_SECONDS,
)


async def _refresh_signup_or_fail(
    interaction: discord.Interaction,
    raid_id: int,
) -> tuple[bool, str | None]:
    try:
        refreshed = await refresh_signup_message_by_id(
            interaction.channel,
            raid_id,
        )

        if not refreshed:
            return False, tr("Raid updated, but the signup message no longer exists.")

        return True, None

    except Exception as e:
        return False, tr("Raid updated, but failed to refresh signup: {0}", e)


async def _refresh_comp_safely(
    interaction: discord.Interaction,
    raid_id: int,
) -> None:
    try:
        await refresh_existing_comp_message(
            interaction.channel,
            raid_id,
        )
    except Exception:
        pass


class EditRaidTitleModal(LocalizedModal, title="Edit Raid Title"):
    new_title = discord.ui.TextInput(
        label="Raid Title",
        placeholder="Enter new raid title",
        max_length=100,
    )

    def __init__(self, raid_id: int):
        super().__init__()
        self.raid_id = raid_id

    async def on_submit(self, interaction: discord.Interaction):
        ok = update_raid_title(
            self.raid_id,
            str(self.new_title).strip(),
        )

        if not ok:
            await interaction.response.send_message(
                tr("⚠ Raid signup not found."),
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        refreshed_ok, error_message = await _refresh_signup_or_fail(
            interaction,
            self.raid_id,
        )
        await _refresh_comp_safely(interaction, self.raid_id)

        from views.signup.settings.raid_settings_view import RaidSettingsView

        if not refreshed_ok:
            await safe_panel_edit(
                interaction,
                content=f"⚠ {error_message}",
                view=RaidSettingsView(str(self.raid_id)),
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid title updated."),
            view=RaidSettingsView(str(self.raid_id)),
        )
        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class EditRaidDescriptionModal(LocalizedModal, title="Edit Raid Description"):
    new_description = discord.ui.TextInput(
        label="Raid Description",
        placeholder="Enter new description",
        style=discord.TextStyle.paragraph,
        max_length=300,
        required=False,
    )

    def __init__(self, raid_id: int):
        super().__init__()
        self.raid_id = raid_id

    async def on_submit(self, interaction: discord.Interaction):
        ok = update_raid_description(
            self.raid_id,
            str(self.new_description).strip(),
        )

        if not ok:
            await interaction.response.send_message(
                tr("⚠ Raid signup not found."),
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        refreshed_ok, error_message = await _refresh_signup_or_fail(
            interaction,
            self.raid_id,
        )
        await _refresh_comp_safely(interaction, self.raid_id)

        from views.signup.settings.raid_settings_view import RaidSettingsView

        if not refreshed_ok:
            await safe_panel_edit(
                interaction,
                content=f"⚠ {error_message}",
                view=RaidSettingsView(str(self.raid_id)),
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid description updated."),
            view=RaidSettingsView(str(self.raid_id)),
        )
        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class EditRaidLeaderModal(LocalizedModal, title="Edit Raid Leader"):
    new_leader = discord.ui.TextInput(
        label="Raid Leader",
        placeholder="Enter new raid leader text",
        max_length=100,
    )

    def __init__(self, raid_id: int):
        super().__init__()
        self.raid_id = raid_id

    async def on_submit(self, interaction: discord.Interaction):
        ok = update_raid_leader(
            self.raid_id,
            str(self.new_leader).strip(),
        )

        if not ok:
            await interaction.response.send_message(
                tr("⚠ Raid signup not found."),
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        refreshed_ok, error_message = await _refresh_signup_or_fail(
            interaction,
            self.raid_id,
        )
        await _refresh_comp_safely(interaction, self.raid_id)

        from views.signup.settings.raid_settings_view import RaidSettingsView

        if not refreshed_ok:
            await safe_panel_edit(
                interaction,
                content=f"⚠ {error_message}",
                view=RaidSettingsView(str(self.raid_id)),
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid leader updated."),
            view=RaidSettingsView(str(self.raid_id)),
        )
        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class EditRaidDateModal(LocalizedModal, title="Edit Raid Date"):
    new_date = discord.ui.TextInput(
        label="Raid Date",
        placeholder="YYYY-MM-DD",
        max_length=10,
    )

    def __init__(self, raid_id: int):
        super().__init__()
        self.raid_id = raid_id

    async def on_submit(self, interaction: discord.Interaction):
        ok, updated_ts, error_message = update_raid_date_only(
            self.raid_id,
            str(self.new_date).strip(),
        )

        if not ok:
            await interaction.response.send_message(
                f"⚠ {error_message}",
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        refreshed_ok, refresh_error = await _refresh_signup_or_fail(
            interaction,
            self.raid_id,
        )
        await _refresh_comp_safely(interaction, self.raid_id)

        from views.signup.settings.raid_settings_view import RaidSettingsView

        if not refreshed_ok:
            await safe_panel_edit(
                interaction,
                content=f"⚠ {refresh_error}",
                view=RaidSettingsView(str(self.raid_id)),
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid date updated to <t:{0}:D>.", updated_ts),
            view=RaidSettingsView(str(self.raid_id)),
        )
        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )


class EditRaidTimeModal(LocalizedModal, title="Edit Raid Time"):
    new_time = discord.ui.TextInput(
        label="Raid Time",
        placeholder="HH:MM",
        max_length=5,
    )

    def __init__(self, raid_id: int):
        super().__init__()
        self.raid_id = raid_id

    async def on_submit(self, interaction: discord.Interaction):
        ok, updated_ts, error_message = update_raid_time_only(
            self.raid_id,
            str(self.new_time).strip(),
        )

        if not ok:
            await interaction.response.send_message(
                f"⚠ {error_message}",
                ephemeral=True,
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        refreshed_ok, refresh_error = await _refresh_signup_or_fail(
            interaction,
            self.raid_id,
        )
        await _refresh_comp_safely(interaction, self.raid_id)

        from views.signup.settings.raid_settings_view import RaidSettingsView

        if not refreshed_ok:
            await safe_panel_edit(
                interaction,
                content=f"⚠ {refresh_error}",
                view=RaidSettingsView(str(self.raid_id)),
            )
            asyncio.create_task(
                delete_interaction_after(
                    interaction,
                    ERROR_MESSAGE_AUTO_DELETE_SECONDS,
                )
            )
            return

        await safe_panel_edit(
            interaction,
            content=tr("Raid time updated to <t:{0}:t>.", updated_ts),
            view=RaidSettingsView(str(self.raid_id)),
        )
        asyncio.create_task(
            delete_interaction_after(
                interaction,
                RAID_CONTROL_AUTO_DELETE_SECONDS,
            )
        )