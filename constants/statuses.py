# ================================================
# FILE: constants/statuses.py
# ================================================

SIGNUP_STATUS_SIGN = "sign"
SIGNUP_STATUS_BENCH = "bench"
SIGNUP_STATUS_LATE = "late"
SIGNUP_STATUS_TENTATIVE = "tentative"
SIGNUP_STATUS_ABSENCE = "absence"

SIGNUP_STATUSES = [
    SIGNUP_STATUS_SIGN,
    SIGNUP_STATUS_BENCH,
    SIGNUP_STATUS_LATE,
    SIGNUP_STATUS_TENTATIVE,
    SIGNUP_STATUS_ABSENCE,
]


STATUS_LABELS = {
    SIGNUP_STATUS_SIGN: "Sign",
    SIGNUP_STATUS_BENCH: "Bench",
    SIGNUP_STATUS_LATE: "Late",
    SIGNUP_STATUS_TENTATIVE: "Tentative",
    SIGNUP_STATUS_ABSENCE: "Absence",
}


STATUS_EMOJIS = {
    SIGNUP_STATUS_SIGN: "✅",
    SIGNUP_STATUS_BENCH: "🪑",
    SIGNUP_STATUS_LATE: "⏰",
    SIGNUP_STATUS_TENTATIVE: "❔",
    SIGNUP_STATUS_ABSENCE: "❌",
}