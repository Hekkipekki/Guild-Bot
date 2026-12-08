from collections.abc import Awaitable, Callable

import discord

from constants.raid_types import raid_type_label
from services.guild.raid_team_service import MAX_TEAM_DESCRIPTION_LENGTH, get_signup_raid_team
from services.raid.raid_template_service import save_template
from utils.panel_helpers import send_panel_error
from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import MAX_TITLE_LENGTH, RaidDraft, raid_description, raid_title, raid_title_suffix
from views.raid_builder.raid_builder_steps import RaidStep, save_step_value


class RaidTextModal(discord.ui.Modal):
    def __init__(
        self, title: str, text: discord.ui.TextInput,
        on_value: Callable[[discord.Interaction, str], Awaitable[None]],
    ):
        super().__init__(title=title, timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.text = text
        self.on_value = on_value
        self.add_item(text)

    async def on_submit(self, interaction: discord.Interaction):
        await self.on_value(interaction, self.text.value.strip())


async def show_manual_step(
    interaction: discord.Interaction, draft: RaidDraft, step: RaidStep, *, editing: bool,
):
    if step == RaidStep.DATE:
        title = "Enter Raid Date"
        text = discord.ui.TextInput(
            label="Raid Date", placeholder="YYYY-MM-DD", max_length=10,
            default=draft.data.get("date") or None,
        )
    elif step == RaidStep.TIME:
        title = "Enter Raid Time"
        text = discord.ui.TextInput(
            label="Start time in Stockholm", placeholder="HH:MM", max_length=5,
            default=draft.data.get("time") or None,
        )
    else:
        title = "Custom Repeat Interval"
        interval = draft.data.get("recurring_interval_days")
        text = discord.ui.TextInput(
            label="Repeat every X days", placeholder="1 to 999 days", max_length=3,
            default=str(interval) if interval else None,
        )

    async def save(interaction: discord.Interaction, value: str):
        await save_step_value(interaction, draft, step, value, editing=editing)

    await interaction.response.send_modal(RaidTextModal(title, text, save))


async def show_raid_text_edit(interaction: discord.Interaction, draft: RaidDraft, field: str):
    value = draft.data.get(field) or ""
    if field == "title":
        raid_type = draft.data.get("raid_type")
        base = raid_type_label(raid_type)
        title = "Edit Raid Title"
        text = discord.ui.TextInput(
            label="Text after the raid name and size", required=False,
            default=raid_title_suffix(raid_type, value) or None,
            placeholder="Optional, for example Alt Run",
            max_length=MAX_TITLE_LENGTH - len(base) - len(" — "),
        )
    elif field == "description":
        title = "Edit Raid Description"
        team = get_signup_raid_team(draft.guild_id, draft.data.get("raid_team_id"))
        value = raid_description(draft.data, team)
        text = discord.ui.TextInput(
            label="Description", style=discord.TextStyle.paragraph, required=False,
            default=value[:MAX_TEAM_DESCRIPTION_LENGTH] or None, max_length=MAX_TEAM_DESCRIPTION_LENGTH,
        )
    else:
        title = "Edit Raid Leader"
        text = discord.ui.TextInput(label="Raid Leader", default=value or None, max_length=100)

    async def save(interaction: discord.Interaction, value: str):
        from views.raid_builder.raid_builder_view import show_raid_overview

        if field == "leader" and not value:
            await send_panel_error(interaction, "Enter a raid leader.")
            return
        draft.data[field] = value
        if field == "title":
            draft.data["title"] = raid_title(draft.data)
        await show_raid_overview(interaction, draft)

    await interaction.response.send_modal(RaidTextModal(title, text, save))


async def show_save_template(interaction: discord.Interaction, draft: RaidDraft):
    async def save(interaction: discord.Interaction, name: str):
        from views.raid_builder.raid_builder_view import show_raid_overview

        if not name:
            await send_panel_error(interaction, "Enter a template name.")
            return
        if save_template(draft.guild_id, name, draft.data):
            await show_raid_overview(interaction, draft, content="Template saved.")
        else:
            await show_raid_overview(
                interaction, draft, content=f"A template named **{discord.utils.escape_markdown(name)}** already exists.",
                existing_template_name=name,
            )

    text = discord.ui.TextInput(label="Template Name", placeholder="Example: Sunday Hyjal", max_length=50)
    await interaction.response.send_modal(RaidTextModal("Save Raid Template", text, save))
