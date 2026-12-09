import asyncio

import discord

from discord import app_commands
from discord.ext import commands
from data.guild_data import ensure_guild_files
from services.professions.profession_service import bump_profession_overview, overview_channel_id

from views.guild_admin.guild_admin_helpers import build_guild_config_embed
from views.guild_admin.guild_admin_view import GuildSetupView
from views.guild_admin.setup_panel import require_setup_admin, start_setup_timer


OVERVIEW_BUMP_DELAY_SECONDS = 5


class GuildAdminCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._overview_bumps: dict[int, asyncio.TimerHandle] = {}

    def cog_unload(self):
        for handle in self._overview_bumps.values():
            handle.cancel()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        guild = message.guild
        if guild is None or message.author.bot or message.webhook_id is not None:
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return
        channel_id = message.channel.id
        if overview_channel_id(guild.id) != channel_id:
            return
        previous = self._overview_bumps.get(guild.id)
        if previous is not None:
            previous.cancel()
        self._overview_bumps[guild.id] = asyncio.get_running_loop().call_later(
            OVERVIEW_BUMP_DELAY_SECONDS, self._start_overview_bump, guild, channel_id,
        )

    def _start_overview_bump(self, guild: discord.Guild, channel_id: int):
        self._overview_bumps.pop(guild.id, None)
        asyncio.create_task(bump_profession_overview(guild, channel_id))

    @app_commands.command(name="setup", description="Open the server setup panel.")
    @app_commands.guild_only()
    async def setup_panel(self, interaction: discord.Interaction):
        if not await require_setup_admin(interaction):
            return

        guild = interaction.guild
        ensure_guild_files(guild.id)

        await interaction.response.send_message(
            embed=build_guild_config_embed(guild),
            view=GuildSetupView(),
            ephemeral=True,
        )
        await start_setup_timer(interaction)


async def setup(bot):
    await bot.add_cog(GuildAdminCommands(bot))
