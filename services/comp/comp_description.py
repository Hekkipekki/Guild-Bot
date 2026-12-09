from utils.localization import tr


GENERATED_SIGNUP_GUIDANCE = (
    "Come prepared. If your plans change, update your signup and let an officer or raid leader know."
)
LEGACY_SIGNUP_GUIDANCE = GENERATED_SIGNUP_GUIDANCE.replace("your signup", "your attendance")
DEFAULT_COMP_DESCRIPTION = (
    "Bring the consumables you’ll need and double-check the raid date and time. "
    "If you can't make it, update your signup and let an officer or raid leader know."
)


def is_generated_signup_description(description: str) -> bool:
    return description.startswith(("Sign up with **", "Sign up for **", "Anmäl dig med **", "Anmäl dig till **")) and description.endswith(
        (GENERATED_SIGNUP_GUIDANCE, LEGACY_SIGNUP_GUIDANCE, tr(GENERATED_SIGNUP_GUIDANCE, language="sv"))
    )


def automatic_signup_description(raid: str, team_name: str | None, start: str | None) -> str:
    when = tr(" at **{0} Stockholm time**", start) if start else ""
    guidance = tr(GENERATED_SIGNUP_GUIDANCE)
    if team_name:
        return tr("Sign up with **{0}** for **{1}**{2}. {3}", team_name, raid, when, guidance)
    return tr("Sign up for **{0}**{1}. {2}", raid, when, guidance)


def comp_description(signup: dict) -> str:
    description = (signup.get("description") or "").strip()
    if not description or description.casefold() in {"raid signup", "raidanmälan"} or is_generated_signup_description(description):
        return tr(DEFAULT_COMP_DESCRIPTION)
    return description
