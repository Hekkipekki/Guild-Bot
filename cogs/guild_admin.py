import asyncio

import discord

from utils.localization import activate_language, tr
from discord import app_commands
from discord.ext import commands
from data.guild_data import ensure_guild_files
from services.professions.profession_service import bump_profession_overview, overview_channel_id

from utils.discord_utils import send_ephemeral_error
from utils.ui_timing import ERROR_MESSAGE_AUTO_DELETE_SECONDS
from views.guild_admin.guild_admin_helpers import build_guild_config_embed
from views.guild_admin.guild_admin_view import GuildSetupView
from views.guild_admin.setup_panel import start_setup_timer


OVERVIEW_BUMP_DELAY_SECONDS = 5


def _is_guild_admin(interaction: discord.Interaction) -> bool:
    user = interaction.user
    return getattr(user.guild_permissions, "administrator", False)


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

    async def _deny_if_not_admin(self, interaction: discord.Interaction) -> bool:
        if _is_guild_admin(interaction):
            return False

        await send_ephemeral_error(
            interaction,
            tr("⛔ You must be a server administrator to use this command."),
            delete_after=ERROR_MESSAGE_AUTO_DELETE_SECONDS,
        )
        return True

    async def _get_guild_or_fail(
        self,
        interaction: discord.Interaction,
    ) -> discord.Guild | None:
        guild = interaction.guild
        if guild is None:
            await send_ephemeral_error(
                interaction,
                tr("⚠ This command can only be used in a server."),
                delete_after=ERROR_MESSAGE_AUTO_DELETE_SECONDS,
            )
            return None
        return guild

    @app_commands.command(name="setup", description="Open the server setup panel.")
    async def setup_panel(self, interaction: discord.Interaction):
        activate_language(interaction.guild_id)
        if await self._deny_if_not_admin(interaction):
            return

        guild = await self._get_guild_or_fail(interaction)
        if guild is None:
            return

        ensure_guild_files(guild.id)

        await interaction.response.send_message(
            embed=build_guild_config_embed(guild),
            view=GuildSetupView(),
            ephemeral=True,
        )
        await start_setup_timer(interaction)


async def setup(bot):
    await bot.add_cog(GuildAdminCommands(bot))
