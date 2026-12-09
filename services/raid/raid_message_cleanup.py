from data.signup_store import load_signups, save_signups


REMINDER_MESSAGE_FIELDS = ("missing_reminder_message_id", "signed_reminder_message_id")


def clear_posted_comp(signup: dict) -> None:
    signup["comp_message_id"] = None
    signup.pop("last_comp_data", None)
    signup.pop("raidforge_edit", None)
    if signup.get("reminders_disabled_reason") == "comp_posted":
        signup.pop("reminders_disabled", None)
        signup.pop("reminders_disabled_reason", None)


def reconcile_deleted_raid_messages(guild_id: int, channel_id: int, message_ids) -> None:
    """Remove active records for Discord messages that are no longer available."""
    deleted = {str(message_id) for message_id in message_ids}
    if not deleted:
        return
    signups = load_signups(guild_id)
    signup_changed = False

    for raid_id, signup in list(signups.items()):
        if str(signup.get("channel_id")) != str(channel_id):
            continue
        removed_signup = raid_id in deleted
        removed_comp = str(signup.get("comp_message_id")) in deleted
        if removed_signup:
            signups.pop(raid_id)
            signup_changed = True
        elif removed_comp:
            clear_posted_comp(signup)
            signup_changed = True

        if not removed_signup:
            for field in REMINDER_MESSAGE_FIELDS:
                if str(signup.get(field)) in deleted:
                    signup[field] = None
                    signup_changed = True

    if signup_changed:
        save_signups(signups, guild_id)
