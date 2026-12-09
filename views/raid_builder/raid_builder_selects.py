import discord

from services.raid.raid_template_service import build_raid_data_from_template, delete_template, list_templates
from utils.panel_helpers import safe_panel_edit, send_panel_error
from views.raid_builder.raid_builder_helpers import RaidDraft
from views.raid_builder.raid_builder_steps import RaidStep, show_raid_step
from utils.localization import tr


class RaidTemplateSelect(discord.ui.Select):
    def __init__(self, draft: RaidDraft, *, deleting: bool):
        self.draft = draft
        self.deleting = deleting
        templates = list_templates(draft.guild_id)
        super().__init__(
            placeholder=tr("Select a template to delete") if deleting else tr("Select a saved template"),
            options=[
                discord.SelectOption(
                    label=template["name"][:100], value=template["name"],
                    description=(template.get("title") or "Raid template")[:100],
                )
                for template in templates[:25]
            ] or [discord.SelectOption(label=tr("No saved templates"), value="none")],
            disabled=not templates,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        name = self.values[0]
        if self.deleting:
            from views.raid_builder.raid_builder_view import RaidTemplateView

            if not delete_template(self.draft.guild_id, name):
                await send_panel_error(interaction, tr("This template could not be found."))
                return
            await safe_panel_edit(
                interaction, content=tr("Deleted template **{0}**.", discord.utils.escape_markdown(name)),
                view=RaidTemplateView(self.draft),
            )
            return

        data = build_raid_data_from_template(self.draft.guild_id, self.draft.origin_channel_id, name, "")
        if data is None:
            await send_panel_error(interaction, tr("This template could not be found."))
            return
        draft = RaidDraft(self.draft.guild_id, self.draft.origin_channel_id, data, template_name=name)
        await show_raid_step(interaction, draft, RaidStep.RAID)