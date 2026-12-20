"""Shared constants. Parameter meanings are explained in the README."""

from __future__ import annotations

from datetime import time, timedelta

APP_ID = "cosc329-study-planner"
PROP_APP = "studyPlannerApp"
PROP_EXAM = "studyPlannerExam"
PROP_DATE = "studyPlannerLocalDate"
PROP_ACTION = "studyPlannerAction"

# FreeBusy query accepts calendar.freebusy. Event list/insert/patch/delete accept
# calendar.events. One scope does not cover both operations.
GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/calendar.freebusy",
    "https://www.googleapis.com/auth/calendar.events",
)

ACTIONS = ("intensive", "light", "rest")
# Equal expected utility: prefer the smaller study commitment.
TIE_BREAK_ORDER = ("rest", "light", "intensive")
EU_TIE_DECIMALS = 6

ACTION_LABELS = {
    "intensive": "Intensive study",
    "light": "Light review",
    "rest": "Rest",
}
DURATIONS = {
    "intensive": timedelta(hours=5),
    "light": timedelta(hours=1),
}

# U(outcome) = UTILITY_SUCCESS * I(exam success) - UTILITY_STRESS_PENALTY * I(high post-action stress)
UTILITY_SUCCESS = 100
UTILITY_STRESS_PENALTY = 40

# Local calendar days from the planning day to the exam day.
# 0, 1, or 2 -> near. 3 or more -> later.
NEAR_DAY_LIMIT = 3

# Practice percentage at or above this value is high mastery. Below it is low.
PRACTICE_HIGH_AT = 70
# Self-assessment is an integer 1–5. 4–5 high, 1–2 low, 3 unobserved.
SELF_HIGH_AT = 4
SELF_LOW_AT = 2
# A 0–10 stress number is high when it is at least this value.
STRESS_HIGH_AT = 6

DEFAULT_TIMEZONE = "America/Denver"
DEFAULT_STUDY_START = time(9, 0)
DEFAULT_STUDY_END = time(22, 0)

P_MASTERY_HIGH = {"easy": 0.80, "hard": 0.25}
