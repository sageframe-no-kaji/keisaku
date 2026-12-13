"""keisaku's clock: the one place the current time is read.

Every stamp keisaku writes (a state file's `generated_at`, a projection's
`generated_at`) and every age it counts (`age_days`, the repository's age on
the Projects page, the future-date check on a state memory) reads the time
here. Normally that is the computer's clock.

`KEISAKU_NOW`, set to an ISO 8601 date-time such as `2026-11-20T09:30:00`,
fixes the clock at that moment instead. It exists so that a demonstration
workspace, and the screenshots taken of it, come out the same on every run
and on every day: the state files are byte-identical, and the ages on the
page do not grow. A value that is not a date-time is refused, naming the
variable, rather than silently ignored.
"""

import os
from datetime import date, datetime

NOW_ENV = "KEISAKU_NOW"


def now() -> datetime:
    """The current local time, without a time zone, or the moment
    `KEISAKU_NOW` names, as written."""
    pinned = os.environ.get(NOW_ENV, "").strip()
    if not pinned:
        return datetime.now()
    try:
        moment = datetime.fromisoformat(pinned)
    except ValueError:
        raise ValueError(
            f"{NOW_ENV} must be an ISO 8601 date-time such as 2026-11-20T09:30:00, not {pinned!r}"
        ) from None
    return moment


def today() -> date:
    """The current date, by the same clock as `now`."""
    return now().date()


def stamp() -> str:
    """The current time as keisaku writes it: ISO 8601 to the second."""
    return now().isoformat(timespec="seconds")
