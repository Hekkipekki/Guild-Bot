from __future__ import annotations

import asyncio
from datetime import time
from zoneinfo import ZoneInfo

import discord

from utils.localization import activate_language, tr
from utils.permissions import can_manage_raid_tools
from discord.ext import commands, tasks
from data.guild_backups import create_guild_backup

from services.scheduling.scheduling_panel_service import ensure_scheduling_panel_for_guild
from services.guild.guild_settings_service import set_scheduling_channel_id


SWEDEN_TZ = ZoneInfo("Europe/Stockholm")
# Run after both Swedish and UTC midnight so date.today()-based scheduling data
# has rolled over on PebbleHost regardless of daylight-saving time.
SCHEDULING_REFRESH_TIME = time(hour=3, minute=5, tzinfo=SWEDEN_TZ)


class SchedulingCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.daily_scheduling_refresh.start()

    def cog_unload(self):
        self.daily_scheduling_refresh.cancel()

    @commands.command()
    @commands.guild_only()
    @commands.check(lambda ctx: can_manage_raid_tools(ctx.author))
    async def scheduling(self, ctx: commands.Context):
        activate_language(getattr(ctx.guild, "id", None))
        if ctx.guild is None:
            return

        try:
            await ctx.message.delete()
        except Exception:
            pass

        set_scheduling_channel_id(ctx.guild.id, ctx.channel.id)
        ok, message = await ensure_scheduling_panel_for_guild(self.bot, ctx.guild)
        if not ok:
            await ctx.send(message)

    @tasks.loop(time=SCHEDULING_REFRESH_TIME)
    async def daily_scheduling_refresh(self):
        await self._backup_guilds()
        for guild in self.bot.guilds:
            try:
                ok, message = await ensure_scheduling_panel_for_guild(self.bot, guild)
                if ok:
                    print(f"[Scheduling] {guild.name}: daily rollover refresh complete.")
                elif message != tr("No Scheduling channel configured."):
                    print(f"[Scheduling] {guild.name}: daily rollover refresh skipped - {message}")
            except Exception as exc:
                print(f"[Scheduling] {guild.name}: daily rollover refresh failed - {exc}")

    @daily_scheduling_refresh.before_loop
    async def before_daily_scheduling_refresh(self):
        await self.bot.wait_until_ready()
        await self._backup_guilds()

    async def _backup_guilds(self):
        try:
            _, count = await asyncio.to_thread(create_guild_backup)
            if count:
                print(f"[Guild Backup] Verified snapshot of {count} guild data files.")
        except OSError as exc:
            print(f"[Guild Backup] Snapshot failed: {exc}")


async def setup(bot):
    await bot.add_cog(SchedulingCommands(bot))
