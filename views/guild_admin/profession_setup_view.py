import discord

from utils.localization import LocalizedView, activate_language, tr

from services.professions.profession_service import OVERVIEW, PANEL_NAMES, configure_profession, load_professions
from utils.panel_helpers import send_panel_error
from utils.ui_timing import SETUP_PANEL_IDLE_SECONDS
from views.guild_admin.setup_panel import edit_setup_panel


async def require_server_admin(interaction: discord.Interaction) -> bool:
    if interaction.guild and getattr(interaction.user.guild_permissions, "administrator", False):
        return True
    await send_panel_error(interaction, tr("Only server administrators can configure profession channels."))
    return False


async def open_profession_setup(interaction: discord.Interaction, key: str | None = None, status: str = ""):
    panels = load_professions(interaction.guild_id)["panels"]
    lines = [tr("Choose **Professions Overview** to put the directory and its controls in one channel. "
             "Individual profession channels are optional.")]
    if key:
        lines.append(tr("**Editing {0}**", tr(PANEL_NAMES[key])))
    if status:
        lines.append(status)
    if panels:
        lines.extend(["", *(
            f"**{tr(label)}** · <#{panels[name]['channel_id']}>"
            for name, label in PANEL_NAMES.items() if name in panels
        )])
    await edit_setup_panel(
        interaction, content="\n".join(lines), view=ProfessionSetupView(key, panels),
    )


class ProfessionSetupView(LocalizedView):
    def __init__(self, key: str | None, panels: dict):
        super().__init__(timeout=SETUP_PANEL_IDLE_SECONDS)
        self.key = key
        self.profession = discord.ui.Select(
            placeholder=tr("Choose a profession or the overview"), row=0,
            options=[discord.SelectOption(label=tr(label), value=name, default=name == key)
                     for name, label in PANEL_NAMES.items()],
        )
        self.profession.callback = self.choose_profession
        self.add_item(self.profession)
        if key:
            channel_id = panels.get(key, {}).get("channel_id")
            self.channel = discord.ui.ChannelSelect(
                channel_types=[discord.ChannelType.text], placeholder=tr("Select a text channel"), row=1,
                default_values=[discord.SelectDefaultValue(
                    id=channel_id, type=discord.SelectDefaultValueType.channel,
                )] if channel_id else [],
            )
            self.channel.callback = self.choose_channel
            self.add_item(self.channel)
            self.clear.disabled = not channel_id
        else:
            self.remove_item(self.clear)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        activate_language(interaction.guild_id)
        return await require_server_admin(interaction)

    async def choose_profession(self, interaction: discord.Interaction):
        await open_profession_setup(interaction, self.profession.values[0])

    async def choose_channel(self, interaction: discord.Interaction):
        await interaction.response.defer()
        channel_id = self.channel.values[0].id
        guild = interaction.guild
        try:
            channel = guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)
        except discord.HTTPException:
            await open_profession_setup(interaction, self.key, tr("That channel could not be found."))
            return
        if not isinstance(channel, discord.TextChannel):
            await open_profession_setup(interaction, self.key, tr("Choose a text channel."))
            return
        permissions = channel.permissions_for(guild.me)
        if not all((permissions.view_channel, permissions.send_messages, permissions.read_message_history)):
            await open_profession_setup(
                interaction, self.key, tr("The bot needs View Channel, Send Messages and Read Message History."),
            )
            return
        if self.key != OVERVIEW and not permissions.embed_links:
            await open_profession_setup(
                interaction, self.key, tr("The bot needs Embed Links in this profession channel."),
            )
            return
        result = await configure_profession(interaction.client, guild, self.key, channel_id)
        await open_profession_setup(interaction, self.key, result)

    @discord.ui.button(label="Back", row=2)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        from views.guild_admin.guild_admin_helpers import build_guild_config_embed
        from views.guild_admin.guild_admin_view import GuildSetupView

        await edit_setup_panel(interaction, embed=build_guild_config_embed(interaction.guild), view=GuildSetupView())

    @discord.ui.button(label="Clear Channel", style=discord.ButtonStyle.danger, row=2)
    async def clear(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        result = await configure_profession(interaction.client, interaction.guild, self.key, None)
        await open_profession_setup(interaction, self.key, result)
