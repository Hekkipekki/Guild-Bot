import discord
from logic.player_specializations import canonical_spec
from utils.emoji_helpers import get_spec_emoji_text
from views.spec_select import spec_label

from utils.ui_timing import SIGNUP_OPTIONS_AUTO_DELETE_SECONDS
from utils.localization import tr


STATUS_TITLES = {
    "sign": "✅ You are signed up for the event!",
    "late": "🕒 You are marked as late.",
    "bench": "🪑 You are marked as benched.",
    "tentative": "❔ You are marked as tentative.",
    "absence": "🚫 You are marked as absent.",
}


def _build_status_title(entry: dict) -> str:
    status = (entry.get("status") or "sign").strip()
    return tr(STATUS_TITLES.get(status, "✅ Your signup has been updated!"))


def build_signup_options_embed(entry: dict) -> discord.Embed:
    spec_name = canonical_spec(entry.get("spec") or "-")
    class_name = entry.get("class", "-")
    char_name = entry.get("name", "-")
    note = entry.get("note", "")
    spec_emoji = get_spec_emoji_text(spec_name)
    spec_text = spec_label(spec_name, entry.get("role") or "")

    embed = discord.Embed(
        title=_build_status_title(entry),
        description=tr("## ⚙ Sign-Up Options"),
        color=discord.Color.purple(),
    )

    embed.add_field(name=tr("Name"), value=char_name or "-", inline=False)
    embed.add_field(name=tr("Class"), value=class_name or "-", inline=True)
    embed.add_field(
        name="Spec",
        value=f"{spec_emoji} {spec_text}".strip() or "-",
        inline=True,
    )
    embed.add_field(name=tr("Note"), value=note or "-", inline=False)
    embed.set_footer(
        text=tr("This panel closes automatically after {0} seconds.", SIGNUP_OPTIONS_AUTO_DELETE_SECONDS)
    )

    return embed
