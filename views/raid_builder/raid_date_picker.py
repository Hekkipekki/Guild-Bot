from datetime import date, datetime, timedelta

import discord

from utils.localization import LocalizedView, local_date, tr

from utils.ui_timing import RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS
from views.raid_builder.raid_builder_helpers import RaidDraft, SWEDEN_TZ
from views.raid_builder.raid_builder_steps import RaidStep, add_step_navigation, save_step_value


class RaidWeekSelect(discord.ui.Select):
    def __init__(self, week_start: date, first_available: date, selected: str | None, row: int):
        end = week_start + timedelta(days=6)
        dates = [first_available + timedelta(days=offset) for offset in range((end - first_available).days + 1)]
        super().__init__(
            placeholder=tr("Week {0} · {1} – {2}", week_start.isocalendar().week,
                           local_date(first_available, "%d %b"), local_date(end, "%d %b")),
            options=[
                discord.SelectOption(label=local_date(day, "%A %d %B"), value=day.isoformat(),
                                     default=day.isoformat() == selected)
                for day in dates
            ],
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await save_step_value(
            interaction, self.view.draft, RaidStep.DATE, self.values[0], editing=self.view.editing,
        )


class RaidDatePickerView(LocalizedView):
    def __init__(self, draft: RaidDraft, *, editing: bool):
        super().__init__(timeout=RAID_BUILDER_PANEL_AUTO_DELETE_SECONDS)
        self.draft = draft
        self.editing = editing
        today = datetime.now(SWEDEN_TZ).date()
        monday = today - timedelta(days=today.weekday())
        next_monday = monday + timedelta(days=7)
        self.date_range = f"{local_date(today, '%d %b')} – {local_date(monday + timedelta(days=13), '%d %b %Y')}"
        selected = draft.data.get("date")
        self.add_item(RaidWeekSelect(monday, today, selected, row=0))
        self.add_item(discord.ui.Button(label="────────────────────", disabled=True, row=1))
        self.add_item(RaidWeekSelect(next_monday, next_monday, selected, row=2))
        add_step_navigation(self, draft, RaidStep.DATE, editing=editing, row=3)

    @discord.ui.button(label="Enter Date Manually", row=3)
    async def manual(self, interaction: discord.Interaction, _button: discord.ui.Button):
        from views.raid_builder.raid_builder_modals import show_manual_step

        await show_manual_step(interaction, self.draft, RaidStep.DATE, editing=self.editing)
