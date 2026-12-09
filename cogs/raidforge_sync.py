import asyncio
import logging
from time import time

import aiohttp
import discord
from discord.ext import commands, tasks

from data.signup_store import load_signups
from services.comp.raidforge_sync import sync_pending_raidforge_comp


logger = logging.getLogger(__name__)


class RaidForgeSyncCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.sync_comps.start()

    def cog_unload(self):
        self.sync_comps.cancel()

    @tasks.loop(seconds=15)
    async def sync_comps(self):
        now = time()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            for raid_id, signup in load_signups().items():
                edit = signup.get("raidforge_edit")
                if not edit or edit["expires"] <= now or not signup.get("comp_message_id"):
                    continue
                try:
                    await sync_pending_raidforge_comp(self.bot, session, raid_id, signup)
                except (aiohttp.ClientError, asyncio.TimeoutError, discord.HTTPException) as error:
                    logger.warning("RaidForge sync failed for raid %s (%s)", raid_id, type(error).__name__)

    @sync_comps.before_loop
    async def before_sync_comps(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(RaidForgeSyncCog(bot))
