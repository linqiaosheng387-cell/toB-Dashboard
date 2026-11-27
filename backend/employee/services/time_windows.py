"""Time window boundaries shared by list and metrics (natural month / today)."""
from datetime import datetime, timedelta


def month_start(now: datetime | None = None) -> datetime:
    """First day of the current natural month at 00:00:00."""
    now = now or datetime.now()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_window(month: str | None) -> tuple[datetime, datetime]:
    """Return the half-open window ``[start, next_start)`` for ``YYYY-MM``.

    A missing/empty value means the current natural month. The value is expected
    to be pre-validated by the route (regex), so ``strptime`` is guaranteed to
    succeed here.
    """
    start = (
        month_start()
        if not month
        else datetime.strptime(month, "%Y-%m")
    )
    # Adding 32 days always lands in the next calendar month; reset to day 1.
    next_start = (start + timedelta(days=32)).replace(day=1)
    return start, next_start


def previous_month_start(month_begin: datetime) -> datetime:
    """First day (00:00) of the month immediately before ``month_begin``."""
    last_of_prev = month_begin.replace(day=1) - timedelta(days=1)
    return last_of_prev.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )


def comparison_windows(
    month: str | None, now: datetime | None = None
) -> tuple[tuple[datetime, datetime], tuple[datetime, datetime]]:
    """Return ``(current_window, previous_window)`` with equal elapsed length.

    For a finished historical month both windows are full calendar months.
    For the current, still-running month the two sides are cut to the same
    month-to-date elapsed time (like-for-like), so a partial month is never
    compared against a whole month. Each window is a half-open ``[start, end)``.
    """
    now = now or datetime.now()
    begin, end = month_window(month)
    prev_begin = previous_month_start(begin)

    if now < end:  # current month in progress: align both to the same MTD point
        current_window = (begin, now)
        # Never cross into the current month even if it has more days.
        prev_cut = min(prev_begin + (now - begin), begin)
        previous_window = (prev_begin, prev_cut)
    else:  # historical month: two complete calendar months
        current_window = (begin, end)
        previous_window = (prev_begin, begin)
    return current_window, previous_window


def today_start(now: datetime | None = None) -> datetime:
    """Start of today at 00:00:00."""
    now = now or datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)
