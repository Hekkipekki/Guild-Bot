import time

from data.signup_store import load_signups, save_signups, find_message_signup
from logic.player_specializations import spec_choices, spec_roles
from utils.localization import tr


VALID_STATUSES = {"sign", "late", "bench", "tentative", "absence"}


def get_signup_data(raid_id: str) -> dict | None:
    data = load_signups()
    return find_message_signup(data, raid_id)


def get_players(raid_id: str) -> list[dict]:
    signup = get_signup_data(raid_id)
    if not signup:
        return []

    users = signup.get("users", {})
    players = []

    for user_id, entry in users.items():
        players.append(
            {
                "user_id": str(user_id),
                "name": entry.get("name") or entry.get("display_name") or tr("Unknown"),
                "class": entry.get("class"),
                "spec": entry.get("spec"),
                "role": entry.get("role"),
                "status": entry.get("status"),
                "note": entry.get("note", ""),
            }
        )

    players.sort(key=lambda p: (p.get("name") or "").lower())
    return players


def get_player_entry(raid_id: str, user_id: str) -> dict | None:
    signup = get_signup_data(raid_id)
    if not signup:
        return None

    users = signup.get("users", {})
    return users.get(str(user_id))


def get_player_class(raid_id: str, user_id: str) -> str | None:
    entry = get_player_entry(raid_id, user_id)
    if not entry:
        return None

    selected_class = entry.get("class")
    if not selected_class:
        return None

    return selected_class


def get_valid_specs_for_player(raid_id: str, user_id: str) -> list[tuple[str, str]]:
    selected_class = get_player_class(raid_id, user_id)
    if not selected_class:
        return []

    return spec_choices(selected_class)


def set_player_status(raid_id: str, user_id: str, new_status: str) -> bool:
    if new_status not in VALID_STATUSES:
        return False

    data = load_signups()
    raid = find_message_signup(data, raid_id)
    if not raid:
        return False

    users = raid.get("users", {})
    user_key = str(user_id)

    if user_key not in users:
        return False

    entry = users[user_key]
    entry["status"] = new_status
    entry.pop("source", None)
    entry.pop("before_scheduling", None)
    save_signups(data)
    return True


def remove_player_signup(raid_id: str, user_id: str) -> bool:
    data = load_signups()
    raid = find_message_signup(data, raid_id)
    if not raid:
        return False

    users = raid.get("users", {})
    user_key = str(user_id)

    if user_key not in users:
        return False

    del users[user_key]
    save_signups(data)
    return True


def change_player_spec(
    raid_id: str, user_id: str, new_spec: str, role: str | None = None,
) -> bool:
    """
    Changes spec/role for the CURRENT raid signup entry only.

    This does NOT update the saved character database.
    """
    data = load_signups()
    raid = find_message_signup(data, raid_id)
    if not raid:
        return False

    users = raid.get("users", {})
    user_key = str(user_id)
    entry = users.get(user_key)

    if not entry:
        return False

    selected_class = entry.get("class")
    if not selected_class:
        return False

    roles = spec_roles(selected_class, new_spec)
    if role is None and len(roles) == 1:
        role = roles[0]
    if role not in roles:
        return False

    entry["spec"] = new_spec
    entry["role"] = role

    save_signups(data)
    return True


def toggle_recurring(raid_id: str) -> bool:
    data = load_signups()
    raid = find_message_signup(data, raid_id)

    if not raid:
        return False

    current = raid.get("is_recurring", False)
    raid["is_recurring"] = not current

    save_signups(data)
    return True


def set_recurring_interval(raid_id: str, days: int) -> bool:
    if days < 1:
        return False

    data = load_signups()
    raid = find_message_signup(data, raid_id)

    if not raid:
        return False

    raid["recurring_interval_days"] = days
    raid["is_recurring"] = True

    save_signups(data)
    return True


def set_recurring_pause(raid_id: str, weeks: int) -> bool:
    if weeks < 1:
        return False

    data = load_signups()
    raid = find_message_signup(data, raid_id)

    if not raid:
        return False

    raid["is_recurring"] = True
    raid["recurring_pause_until_ts"] = int(time.time()) + weeks * 7 * 24 * 60 * 60

    save_signups(data)
    return True


def clear_recurring_pause(raid_id: str) -> bool:
    data = load_signups()
    raid = find_message_signup(data, raid_id)

    if not raid:
        return False

    raid.pop("recurring_pause_until_ts", None)

    save_signups(data)
    return True


def get_recurring_settings(raid_id: str) -> dict:
    raid = get_signup_data(raid_id)
    if not raid:
        return {}

    return {
        "enabled": raid.get("is_recurring", False),
        "interval": raid.get("recurring_interval_days", None),
        "pause_until_ts": raid.get("recurring_pause_until_ts"),
    }
