"""Shared date / month / year filtering used by every list and report screen.

Query parameters understood everywhere:
    from=YYYY-MM-DD   to=YYYY-MM-DD   month=YYYY-MM   year=YYYY   (calendar year)
`month` and `year` are shortcuts that expand to a date range; `from` / `to` then narrow or override it.
"""
import calendar
from datetime import date, datetime

from rest_framework.exceptions import ValidationError


def _d(value, name):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({name: "Use YYYY-MM-DD."})


def window(params):
    """Return (start, end) dates (either may be None) from request.query_params."""
    start = end = None
    year = (params.get("year") or "").strip()
    month = (params.get("month") or "").strip()
    if year:
        if not year.isdigit() or len(year) != 4:
            raise ValidationError({"year": "Use a 4-digit year, e.g. 2026."})
        start, end = date(int(year), 1, 1), date(int(year), 12, 31)
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
        except (ValueError, TypeError):
            raise ValidationError({"month": "Use YYYY-MM, e.g. 2026-11."})
    if (params.get("from") or "").strip():
        start = _d(params["from"].strip(), "from")
    if (params.get("to") or "").strip():
        end = _d(params["to"].strip(), "to")
    if start and end and start > end:
        raise ValidationError("'from' date is after 'to' date.")
    return start, end


def as_date(value):
    """date or datetime (or None) -> date (or None)."""
    if value is None:
        return None
    return value.date() if isinstance(value, datetime) else value


def in_window(value, win):
    d = as_date(value)
    start, end = win
    if d is None:
        return not (start or end)
    return (start is None or d >= start) and (end is None or d <= end)


def filter_qs(qs, field, win, is_datetime=False):
    """Apply the window to a queryset on `field` (a DateField, or a DateTimeField when is_datetime=True)."""
    start, end = win
    suffix = "__date" if is_datetime else ""
    if start:
        qs = qs.filter(**{f"{field}{suffix}__gte": start})
    if end:
        qs = qs.filter(**{f"{field}{suffix}__lte": end})
    return qs
