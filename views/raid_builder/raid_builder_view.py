import discord

from utils.localization import LocalizedView, tr

from services.raid.raid_template_service import overwrite_template
from utils.emoji_helpers import parse_button_emoji
from utils.panel_helpers import safe_panel_edit, send_panel_error
from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_buttons import cancel_raid_builder, post_raid
from views.raid_builder.raid_builder_helpers import RaidDraft, build_preview_embed
from views.raid_builder.raid_builder_modals import show_raid_text_edit, show_save_template
from views.raid_builder.raid_builder_selects import RaidTemplateSelect
from views.raid_builder.raid_builder_steps import RaidStep, show_raid_step


class RaidTemplateView(LocalizedView):
    def __init__(self, draft: RaidDraft, *, deleting: bool = False):
        super().__init__(timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.draft = draft
        self.deleting = deleting
        self.add_item(RaidTemplateSelect(draft, deleting=deleting))
        if deleting:
            self.remove_item(self.delete_template)

    @discord.ui.button(label="Delete a Template", row=1)
    async def delete_template(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await safe_panel_edit(
            interaction, content=tr("Select a template to delete."), view=RaidTemplateView(self.draft, deleting=True),
        )

    @discord.ui.button(label="Back", row=1)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        if self.deleting:
            await safe_panel_edit(
                interaction, content=tr("Select a saved raid template."), view=RaidTemplateView(self.draft),
            )
        else:
            await show_raid_step(interaction, self.draft, RaidStep.RAID)


async def show_raid_overview(
    interaction: discord.Interaction, draft: RaidDraft, *, content: str | None = None,
    existing_template_name: str | None = None,
):
    await safe_panel_edit(
        interaction, content=content, embed=build_preview_embed(interaction.guild, draft.data),
        view=RaidBuilderView(draft, existing_template_name=existing_template_name),
    )


class RaidBuilderView(LocalizedView):
    def __init__(self, draft: RaidDraft, *, existing_template_name: str | None = None):
        super().__init__(timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.draft = draft
        self.existing_template_name = existing_template_name
        if existing_template_name:
            self.overwrite.label = tr("Overwrite: {0}", existing_template_name[:40])
        else:
            self.remove_item(self.overwrite)

    @discord.ui.button(label="Edit Title", row=0)
    async def edit_title(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_text_edit(interaction, self.draft, "title")

    @discord.ui.button(label="Edit Description", row=0)
    async def edit_description(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_text_edit(interaction, self.draft, "description")

    @discord.ui.button(label="Edit Leader", row=0)
    async def edit_leader(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_text_edit(interaction, self.draft, "leader")

    @discord.ui.button(label="Raid Team", row=0)
    async def raid_team(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_step(interaction, self.draft, RaidStep.TEAM, editing=True)

    @discord.ui.button(label="Date", row=1)
    async def edit_date(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_step(interaction, self.draft, RaidStep.DATE, editing=True)

    @discord.ui.button(label="Time", row=1)
    async def edit_time(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_step(interaction, self.draft, RaidStep.TIME, editing=True)

    @discord.ui.button(label="Recurring Raid", row=1)
    async def recurring(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_step(interaction, self.draft, RaidStep.RECURRING, editing=True)

    @discord.ui.button(label="Save Template", emoji=parse_button_emoji("create_template"), row=2)
    async def save_template(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_save_template(interaction, self.draft)

    @discord.ui.button(label="Post Raid", style=discord.ButtonStyle.success, row=2)
    async def post(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await post_raid(interaction, self.draft)

    @discord.ui.button(label="Back", row=2)
    async def back(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await show_raid_step(interaction, self.draft, RaidStep.RECURRING)

    @discord.ui.button(label="Cancel", row=2)
    async def cancel(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await cancel_raid_builder(interaction)

    @discord.ui.button(label="Overwrite Template", row=3)
    async def overwrite(self, interaction: discord.Interaction, _button: discord.ui.Button):
        name = self.existing_template_name
        if not name or not overwrite_template(self.draft.guild_id, name, self.draft.data):
            await send_panel_error(interaction, tr("This template could not be overwritten."))
            return
        await show_raid_overview(interaction, self.draft, content=tr("Template overwritten."))