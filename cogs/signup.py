import discord
from discord.ext import commands

from constants.raid_types import RAID_TYPES
from data.signup_store import find_message_signup, load_signups, save_signups
from services.raid.raid_message_cleanup import reconcile_deleted_raid_messages
from services.raid.raid_preset_service import build_template_signup
from services.signup.signup_message_service import send_signup_message
from services.signup.signup_refresh_service import refresh_signup_message_by_id
from services.signup.signup_template_service import build_fake_users, is_fake_signup_user


class SignupCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if payload.guild_id is not None:
            reconcile_deleted_raid_messages(payload.guild_id, payload.channel_id, [payload.message_id])

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        if payload.guild_id is not None:
            reconcile_deleted_raid_messages(payload.guild_id, payload.channel_id, payload.message_ids)

    async def _delete_command_message(self, ctx: commands.Context) -> None:
        try:
            await ctx.message.delete()
        except discord.Forbidden:
            pass
        except discord.NotFound:
            pass

    async def _send_temporary_confirmation(
        self,
        ctx: commands.Context,
        content: str,
        *,
        delete_after: int = 5,
    ) -> None:
        msg = await ctx.send(content)
        try:
            await msg.delete(delay=delete_after)
        except (discord.Forbidden, discord.NotFound):
            pass

    async def _post_signup(self, ctx: commands.Context, signup: dict) -> None:
        await self._delete_command_message(ctx)

        ok = await send_signup_message(ctx, signup)
        if not ok:
            await self._send_temporary_confirmation(
                ctx,
                "⚠ Failed to create signup message.",
            )

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def nuke(self, ctx: commands.Context):
        await self._delete_command_message(ctx)

        deleted_messages = await ctx.channel.purge(limit=1000)
        reconcile_deleted_raid_messages(ctx.guild.id, ctx.channel.id, (msg.id for msg in deleted_messages))

        await self._send_temporary_confirmation(
            ctx,
            f"💣 Deleted {len(deleted_messages)} messages from this channel.",
        )

    @nuke.error
    async def nuke_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, commands.NoPrivateMessage):
            await ctx.send("Use `!nuke` in a server text channel.")
        elif isinstance(error, commands.MissingPermissions):
            await ctx.send("You need the Discord Administrator permission to use `!nuke`.")
        elif isinstance(error, commands.BotMissingPermissions) or isinstance(
            getattr(error, "original", None), discord.Forbidden,
        ):
            await ctx.send("I need Manage Messages and Read Message History in this channel to use `!nuke`.")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def template(self, ctx: commands.Context, size: str | None = None):
        raid_types = {str(capacity): raid_type for raid_type, (_, capacity) in RAID_TYPES.items()}
        reference = ctx.message.reference
        if reference and reference.message_id:
            data = load_signups(ctx.guild.id)
            signup = find_message_signup(data, reference.message_id)
            if not signup or str(signup.get("channel_id")) != str(ctx.channel.id):
                await ctx.send("Reply to an active Guild Bot signup in this channel, or use `!template 10`, `20`, or `40`.")
                return
            if signup.get("comp_message_id"):
                await ctx.send("This raid already has a posted comp. Cancel that comp before seeding its signup.")
                return
            raid_size = RAID_TYPES.get(signup.get("raid_type"), ("", 10))[1]
            if size is not None and size != str(raid_size):
                await ctx.send(f"This signup is for {raid_size} players. Reply with `!template` to use its raid size.")
                return
            users = {user_id: entry for user_id, entry in signup.get("users", {}).items()
                     if not is_fake_signup_user(user_id)}
            signup["users"] = {**users, **build_fake_users(raid_size)}
            save_signups(data, ctx.guild.id)
            refreshed = await refresh_signup_message_by_id(ctx.channel, reference.message_id)
            await self._delete_command_message(ctx)
            message = f"Added {raid_size + 5} fictional signups."
            if not refreshed:
                message += " The roster was saved, but I could not refresh the signup message."
            await self._send_temporary_confirmation(ctx, message)
            return

        raid_type = raid_types.get(size or "10")
        if raid_type is None:
            await ctx.send("Use `!template 10`, `!template 20`, or `!template 40`.")
            return
        signup = build_template_signup(ctx.guild.id, ctx.channel.id, raid_type)
        await self._post_signup(ctx, signup)

async def setup(bot):
    await bot.add_cog(SignupCommands(bot))
