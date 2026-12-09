import discord

from utils.localization import LocalizedView, tr

from utils.panel_helpers import close_panel
from views.signup.comp.comp_bench_view import continue_comp_build


class BuildCompOptionButton(discord.ui.Button):
    def __init__(self, label: str, comp_data: dict):
        super().__init__(label=tr("Build {0}", label), style=discord.ButtonStyle.success, row=0)
        self.comp_data = comp_data

    async def callback(self, interaction: discord.Interaction):
        await continue_comp_build(interaction, self.comp_data)


class CompChoiceView(LocalizedView):
    def __init__(self, option_226: dict, option_235: dict):
        super().__init__(timeout=120)
        self.add_item(BuildCompOptionButton("2/2/6", option_226))
        self.add_item(BuildCompOptionButton("2/3/5", option_235))

    @discord.ui.button(label="Cancel", row=1)
    async def cancel(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await close_panel(interaction, message=tr("Comp build cancelled."))