import time
import discord
from discord.ext import commands, tasks

from data.signup_store import load_signups, save_signups
from services.guild.raid_team_service import OPEN_RAID_TEAM_ID
from services.reminder.reminder_service import (
    ensure_missing_signup_reminder_state,
    ensure_signed_player_reminder_state,
    get_signup_title,
    get_missing_players,
    get_signed_players,
    find_missing_signup_threshold_to_send,
    find_signed_player_threshold_to_send,
    build_missing_signup_reminder_message,
    build_signed_player_reminder_message,
)
from utils.localization import activate_language


INACTIVE_SIGNUP_STATUSES = {
    "cancelled",
    "canceled",
    "closed",
    "inactive",
    "paused",
    "pause",
    "archived",
    "deleted",
}


def _is_falsey_flag(value) -> bool:
    return value is False or str(value).lower() in {"false", "0", "no", "off"}


def _is_truthy_flag(value) -> bool:
    return value is True or str(value).lower() in {"true", "1", "yes", "on"}


def _is_signup_marked_inactive(signup: dict) -> bool:
    """
    Defensive guard for the different ways a raid can be made inactive.
    Existing data may use either explicit booleans or a status/state string.
    """
    if _is_falsey_flag(signup.get("is_active")):
        return True

    if _is_falsey_flag(signup.get("active")):
        return True

    if _is_falsey_flag(signup.get("reminders_enabled")):
        return True

    for key in ("is_cancelled", "is_canceled", "cancelled", "canceled"):
        if _is_truthy_flag(signup.get(key)):
            return True

    status = str(signup.get("status") or signup.get("state") or "").lower()
    return status in INACTIVE_SIGNUP_STATUSES


def _is_signup_paused(signup: dict, now_ts: int) -> bool:
    pause_until_ts = signup.get("recurring_pause_until_ts")

    if not isinstance(pause_until_ts, int):
        return False

    return now_ts < pause_until_ts


def _is_signup_eligible_for_reminders(signup: dict, now_ts: int, *, signed: bool = False) -> bool:
    if signup.get("raid_team_id") == OPEN_RAID_TEAM_ID:
        return False

    disabled = _is_truthy_flag(signup.get("reminders_disabled")) and not (
        signed and signup.get("reminders_disabled_reason") == "comp_posted"
    )
    if disabled or _is_signup_marked_inactive(signup) or (not signed and signup.get("comp_message_id")):
        return False

    if _is_signup_paused(signup, now_ts):
        return False

    return True


async def _fetch_channel(bot, channel_id: int):
    channel = bot.get_channel(channel_id)
    if channel is not None:
        return channel

    try:
        return await bot.fetch_channel(channel_id)
    except Exception:
        return None


async def _fetch_message(channel, message_id: int | str | None):
    if not message_id:
        return None

    try:
        return await channel.fetch_message(int(message_id))
    except Exception:
        return None


async def _delete_message_if_exists(channel, message_id: int | str | None) -> bool:
    msg = await _fetch_message(channel, message_id)
    if msg is None:
        return False

    try:
        await msg.delete()
        return True
    except Exception:
        return False


class ReminderCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.reminder_loop.start()

    def cog_unload(self):
        self.reminder_loop.cancel()

    @tasks.loop(minutes=1)
    async def reminder_loop(self):
        now = int(time.time())
        for raid_id, signup in load_signups().items():
            guild_id = signup.get("guild_id")
            channel_id = signup.get("channel_id")
            start = signup.get("start_ts")
            if not guild_id or not channel_id or not isinstance(start, int) or start <= now:
                continue
            try:
                guild = self.bot.get_guild(int(guild_id))
                channel_id = int(channel_id)
            except (TypeError, ValueError):
                continue
            if guild is None:
                continue
            channel = await _fetch_channel(guild, channel_id)
            if channel is None:
                continue

            original = await _fetch_message(channel, raid_id)
            current = load_signups(guild_id).get(raid_id)
            if current is None or str(current.get("channel_id")) != str(channel_id):
                continue
            if original is None or not _is_signup_eligible_for_reminders(current, now, signed=True):
                await self._clear_reminders(channel, guild_id, raid_id, current)
                continue
            start = current.get("start_ts")
            if not isinstance(start, int) or start <= now:
                continue
            minutes_left = (start - now + 59) // 60
            signed = minutes_left <= 60
            recipients = get_signed_players(current) if signed else get_missing_players(current)
            eligible = _is_signup_eligible_for_reminders(current, now, signed=signed)
            if not eligible or not recipients or signed:
                await self._clear_reminders(channel, guild_id, raid_id, current, fields=("missing_reminder_message_id",))
            if not eligible or not recipients:
                continue
            if signed:
                field = "signed_reminder_message_id"
                threshold = find_signed_player_threshold_to_send(
                    minutes_left, current.get("signed_player_reminders_sent") or {},
                )
                record = ensure_signed_player_reminder_state
                build_message = build_signed_player_reminder_message
            else:
                field = "missing_reminder_message_id"
                threshold = find_missing_signup_threshold_to_send(
                    minutes_left, current.get("missing_signup_reminders_sent") or {},
                )
                record = ensure_missing_signup_reminder_state
                build_message = build_missing_signup_reminder_message
            if threshold is None:
                continue

            key, label = threshold
            previous_id = current.get(field)
            activate_language(guild_id)
            content = build_message(
                title=discord.utils.escape_mentions(get_signup_title(current)),
                label=label, start_ts=start, user_ids=recipients,
            )
            try:
                reminder = await channel.send(content, allowed_mentions=discord.AllowedMentions(
                    everyone=False, roles=False, users=True, replied_user=False,
                ))
            except discord.HTTPException:
                continue

            fresh = load_signups(guild_id)
            live = fresh.get(raid_id)
            if (live is None or live.get("start_ts") != start or str(live.get("channel_id")) != str(channel_id)
                    or not _is_signup_eligible_for_reminders(live, now, signed=signed)):
                await _delete_message_if_exists(channel, reminder.id)
                continue
            live[field] = reminder.id
            record(live)[key] = True
            save_signups(fresh, guild_id)
            await _delete_message_if_exists(channel, previous_id)

    async def _clear_reminders(
        self, channel, guild_id, raid_id, current,
        *, fields=("missing_reminder_message_id", "signed_reminder_message_id"),
    ):
        ids = {key: current[key] for key in fields if current.get(key)}
        for message_id in ids.values():
            await _delete_message_if_exists(channel, message_id)
        if not ids:
            return
        fresh = load_signups(guild_id)
        live = fresh.get(raid_id)
        if live is None:
            return
        changed = False
        for key, message_id in ids.items():
            if live.get(key) == message_id:
                live[key] = None
                changed = True
        if changed:
            save_signups(fresh, guild_id)

    @reminder_loop.before_loop
    async def before_reminder_loop(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(ReminderCog(bot))
