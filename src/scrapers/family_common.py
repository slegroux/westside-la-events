"""
Shared helpers for the family, shopping-centre and outdoors sources
(Santa Monica Place, Runway Playa Vista, The Grove, Westfield Century City,
LA Audubon, TreePeople, Macaroni Kid).

These sources are mostly *runs* ("Nov 20 - Dec 24") rather than single
performances, and they often print no clock time at all, so the rule for turning
a start/end pair into stored datetimes lives here once:

* a run that spans several days is stored date-only: the start date at midnight
  and the end date at 23:59, so it stays listed through its last day;
* a single day with a stated clock keeps it; with none it is date-only.
"""
import re
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

from .base import LA_TZ

# Retail housekeeping, not events: sales, store openings, hours notices.
PROMO_RE = re.compile(
    r'\b(?:sale|grand\s+(?:re-?)?opening|re-?opening|now\s+open|store\s+opening|'
    r'holiday\s+hours|opening\s+hours|gift\s+with\s+purchase|shopping\s+experience|'
    r'gifting|engraving|takeover|gamefest|pop-?\s?up\s+shop|giveaway|% off)\b',
    re.I,
)

# A run longer than this is a standing offer or programme, not a listed event.
MAX_RUN_DAYS = 120


def span(start_day: date, end_day: Optional[date],
         start_clock: Optional[Tuple[int, int]] = None,
         end_clock: Optional[Tuple[int, int]] = None
         ) -> Tuple[datetime, Optional[datetime]]:
    """Naive LA-local (start, end) for a run or a single day (see module doc)."""
    if end_day is not None and end_day > start_day:
        return (datetime(start_day.year, start_day.month, start_day.day),
                datetime(end_day.year, end_day.month, end_day.day, 23, 59))
    if start_clock is None:
        return datetime(start_day.year, start_day.month, start_day.day), None
    start = datetime(start_day.year, start_day.month, start_day.day, *start_clock)
    end = (datetime(start_day.year, start_day.month, start_day.day, *end_clock)
           if end_clock and end_clock > start_clock else None)
    return start, end


def is_over(start: datetime, end: Optional[datetime], has_time: bool,
            now: Optional[datetime] = None) -> bool:
    """True once a run has ended, a timed event started, or a date-only day passed."""
    now = now or datetime.now(LA_TZ).replace(tzinfo=None)
    if end is not None:
        return end < now
    return start < now if has_time else start.date() < now.date()


def squarespace_ms(dt: datetime) -> int:
    """Epoch milliseconds of a naive LA-local datetime (Squarespace's format)."""
    return int(dt.replace(tzinfo=LA_TZ).timestamp() * 1000)


def retimed(item: dict, start: datetime, end: Optional[datetime]) -> dict:
    """Copy of a Squarespace item with its start/end replaced (naive LA-local)."""
    out = dict(item)
    out['startDate'] = squarespace_ms(start)
    out['endDate'] = squarespace_ms(end) if end else None
    return out


def la_naive_from_iso(iso: str) -> Optional[datetime]:
    """Naive LA-local datetime from an ISO instant ('2026-12-12T05:00:00.000Z')."""
    try:
        aware = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    except (ValueError, AttributeError):
        return None
    if aware.tzinfo is None:
        return aware
    return aware.astimezone(LA_TZ).replace(tzinfo=None)


def too_long(start_day: date, end_day: Optional[date]) -> bool:
    return bool(end_day) and (end_day - start_day) > timedelta(days=MAX_RUN_DAYS)
