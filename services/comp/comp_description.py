GENERATED_SIGNUP_GUIDANCE = (
    "Come prepared. If your plans change, update your signup and let an officer or raid leader know."
)
LEGACY_SIGNUP_GUIDANCE = GENERATED_SIGNUP_GUIDANCE.replace("your signup", "your attendance")
DEFAULT_COMP_DESCRIPTION = (
    "Bring the consumables you’ll need and double-check the raid date and time. "
    "If you can't make it, update your signup and let an officer or raid leader know."
)


def comp_description(signup: dict) -> str:
    description = (signup.get("description") or "").strip()
    if not description or description.casefold() == "raid signup":
        return DEFAULT_COMP_DESCRIPTION
    if description.startswith(("Sign up with **", "Sign up for **")) and description.endswith(
        (GENERATED_SIGNUP_GUIDANCE, LEGACY_SIGNUP_GUIDANCE)
    ):
        return DEFAULT_COMP_DESCRIPTION
    return description
