from collections.abc import Awaitable, Callable

import discord

from utils.localization import LocalizedView, tr

PAGE_SIZE = 25
TeamCallback = Callable[[discord.Interaction, str], Awaitable[None]]


class RaidTeamPicker(LocalizedView):
    def __init__(
        self,
        options: list[discord.SelectOption],
        on_select: TeamCallback,
        *,
        selected_id: str | None = None,
        timeout: float = 120,
    ):
        super().__init__(timeout=timeout)
        self.options = options
        self.on_select = on_select
        self.offset = next(
            (index // PAGE_SIZE * PAGE_SIZE for index, option in enumerate(options)
             if option.value == selected_id),
            0,
        )
        self.team_select = discord.ui.Select(placeholder=tr("Select a raid team…"), row=0)
        self.team_select.callback = self.select_team
        self.add_item(self.team_select)

        self.previous = discord.ui.Button(label=tr("Previous Teams"), row=1)
        self.previous.callback = self.previous_page
        self.next = discord.ui.Button(label=tr("Next Teams"), row=1)
        self.next.callback = self.next_page
        if len(options) > PAGE_SIZE:
            self.add_item(self.previous)
            self.add_item(self.next)
        self._update_page()

    def _update_page(self) -> None:
        self.team_select.options = self.options[self.offset:self.offset + PAGE_SIZE]
        self.previous.disabled = self.offset == 0
        self.next.disabled = self.offset + PAGE_SIZE >= len(self.options)

    async def select_team(self, interaction: discord.Interaction):
        await self.on_select(interaction, self.team_select.values[0])

    async def previous_page(self, interaction: discord.Interaction):
        self.offset = max(0, self.offset - PAGE_SIZE)
        self._update_page()
        await self.edit_page(interaction)

    async def next_page(self, interaction: discord.Interaction):
        if self.offset + PAGE_SIZE < len(self.options):
            self.offset += PAGE_SIZE
        self._update_page()
        await self.edit_page(interaction)

    async def edit_page(self, interaction: discord.Interaction):
        await interaction.response.edit_message(view=self)


def raid_team_options(teams: dict, selected_id: str | None = None) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=team["name"],
            value=team_id,
            description=tr("{0} members", len(team['member_ids'])),
            default=team_id == selected_id,
        )
        for team_id, team in sorted(teams.items(), key=lambda item: item[1]["name"].casefold())
    ]
