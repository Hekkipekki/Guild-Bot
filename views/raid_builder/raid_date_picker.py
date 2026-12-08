from datetime import date, datetime, timedelta

import discord

from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import RaidDraft, SWEDEN_TZ
from views.raid_builder.raid_builder_steps import RaidStep, add_step_navigation, save_step_value


class RaidDateButton(discord.ui.Button):
    def __init__(self, raid_date: date, selected: str | None, row: int):
        self.raid_date = raid_date.isoformat()
        super().__init__(
            label=f"{raid_date:%a %d %b}",
            style=discord.ButtonStyle.primary if self.raid_date == selected else discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await save_step_value(
            interaction, self.view.draft, RaidStep.DATE, self.raid_date, editing=self.view.editing,
        )


class RaidDatePickerView(discord.ui.View):
    def __init__(self, draft: RaidDraft, *, editing: bool):
        super().__init__(timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.draft = draft
        self.editing = editing
        today = datetime.now(SWEDEN_TZ).date()
        self.date_range = f"{today:%d %b} – {today + timedelta(days=13):%d %b %Y}"
        for offset in range(14):
            week, day = divmod(offset, 7)
            row = week * 2 + day // 4
            self.add_item(RaidDateButton(today + timedelta(days=offset), draft.data.get("date"), row))
        add_step_navigation(self, draft, RaidStep.DATE, editing=editing, row=4)

    @discord.ui.button(label="Enter Date Manually", row=4)
    async def manual(self, interaction: discord.Interaction, _button: discord.ui.Button):
        from views.raid_builder.raid_builder_modals import show_manual_step

        await show_manual_step(interaction, self.draft, RaidStep.DATE, editing=self.editing)
