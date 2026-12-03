"""
Shared helpers for small-theater scrapers whose sites state a run as text.

Small stages rarely publish structured data. A show page says "Nov 13 - Dec 12,
2026" and "Fri & Sat at 8pm, Sat & Sun at 2pm", or lists dated performances
("Sunday, December 6th - 7:00pm"). This module turns that text into events,
following the batch rule for recurring runs:

1. dated performances the page lists are used as they are;
2. otherwise performances are generated from an *explicit* weekly schedule,
   inside the run, for at most MAX_WEEKS weeks from today, minus any stated
   "dark" dates;
3. otherwise one event spans the run (event_date = opening, end_date = closing).

Every performance gets its own URL fragment so consecutive dates don't merge.
TheaterScraper is the base the per-theater scrapers subclass.
"""
import re
import string
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

from .base import BaseScraper
from src.data.models import Event

LA_TZ = ZoneInfo('America/Los_Angeles')

MAX_WEEKS = 8

_MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}
_WEEKDAYS = {'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6}

_MONTH = (r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|'
          r'aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?')
_WEEKDAY = r'(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?\b\.?'
_DAY = r'(\d{1,2})(?:st|nd|rd|th)?'
_TIME = r'\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?'
_DASH = r'(?:-|–|—|to)'

_TIME_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?', re.I)
_RANGE_RE = re.compile(
    rf'\b({_MONTH})\s*{_DAY}(?:,?\s*(\d{{4}}))?\s*{_DASH}\s*'
    rf'(?:({_MONTH})\s*)?{_DAY}(?!\d|:\d|\s*(?::\d{{2}})?\s*[ap]\.?m)(?:[,.]?\s*(\d{{4}}))?',
    re.I,
)
_DATED_RE = re.compile(
    rf'(?:({_WEEKDAY}),?\s+)?\b({_MONTH})\s*{_DAY}(?:\s*(?:&|and)\s*{_DAY})?'
    rf'(?:,?\s*(\d{{4}}))?\s*(?:,|–|—|-|\||at|@)?\s*(?:at\s+)?({_TIME})',
    re.I,
)
_WEEKLY_RE = re.compile(
    rf'\b({_WEEKDAY}(?:\s*(?:,|&|and|/|-|–|—|to|through|thru)\s*{_WEEKDAY})*)\s*(?:evenings?\s*)?(?:at|@)\s*'
    rf'({_TIME}(?:\s*(?:,|&|and)\s*{_TIME})*)',
    re.I,
)
_DARK_RE = re.compile(r'\(\s*(?:dark|no\s+(?:performances?|shows?))\b([^()]{0,70})\)', re.I)
_MONTH_DAY_RE = re.compile(rf'\b({_MONTH})\s*{_DAY}(?!\d)', re.I)
_DAY_RANGE_SEP_RE = re.compile(r'^\s*(?:-|–|—|to|through|thru)\s*$', re.I)


def fix_caps(title: str) -> str:
    """Title-case a title the site shouts in capitals; leave other casing alone."""
    if not title.isupper():
        return title
    small = {'a', 'an', 'and', 'at', 'for', 'in', 'of', 'on', 'or', 'the', 'to'}
    words = string.capwords(title.lower()).split(' ')
    return ' '.join(w.lower() if n and w.lower() in small else w for n, w in enumerate(words))


def month_number(name: str) -> int:
    return _MONTHS[name.lower()[:3]]


def clock(match: 're.Match') -> Tuple[int, int]:
    """(hour, minute) from a _TIME_RE match, 24-hour."""
    hour = int(match.group(1)) % 12
    if match.group(3).lower() == 'p':
        hour += 12
    return hour, int(match.group(2) or 0)


def parse_clock(text: str) -> Optional[Tuple[int, int]]:
    """The first clock time in the text ("7pm", "7:30 PM", "7:15 P.M.")."""
    m = _TIME_RE.search(text or '')
    return clock(m) if m else None


def now_la() -> datetime:
    """Naive LA-local 'now' (the project stores naive LA-local datetimes)."""
    return datetime.now(LA_TZ).replace(tzinfo=None)


def resolve_date(month: int, day: int, year: Optional[int], today: date,
                 lo: Optional[date] = None, hi: Optional[date] = None) -> Optional[date]:
    """A date from a month/day that may lack its year.

    With a run (lo..hi) the year is whichever puts the date in the run (a week
    of slack before it, for previews). Without one, it is the next occurrence
    on or after yesterday, and nothing more than 10 months ahead.
    """
    try:
        if year:
            return date(year, month, day)
        if lo and hi:
            for y in sorted({lo.year, hi.year}):
                d = date(y, month, day)
                if lo - timedelta(days=7) <= d <= hi:
                    return d
            return None
        d = date(today.year, month, day)
        if d < today - timedelta(days=1):
            d = date(today.year + 1, month, day)
        return d if d <= today + timedelta(days=300) else None
    except ValueError:
        return None


def parse_date_range(text: str, today: date,
                     ref: Optional[date] = None) -> Optional[Tuple[date, date]]:
    """First date range in the text: "Nov 13 - Dec 12, 2026", "Nov 6, 2026 - Jan 17, 2027",
    "November 12-December 13, 2026", "JAN 14-FEB14", "Dec 15, 2026 - Dec 15, 2026".

    A range without a year is placed relative to ``ref`` (default today).
    """
    ref = ref or today
    for m in _RANGE_RE.finditer(text or ''):
        m1, d1, y1, m2, d2, y2 = m.groups()
        sm = month_number(m1)
        em = month_number(m2) if m2 else sm
        sd, ed = int(d1), int(d2)
        y1 = int(y1) if y1 else None
        y2 = int(y2) if y2 else None
        try:
            if y1 or y2:
                ey = y2 or y1
                sy = y1 or (ey - 1 if (em, ed) < (sm, sd) else ey)
            else:
                # No year: the earliest year whose end is on or after yesterday,
                # trying last year first so a range that crosses New Year is
                # still running in January.
                cross = (em, ed) < (sm, sd)
                for sy in (ref.year - 1, ref.year, ref.year + 1):
                    ey = sy + 1 if cross else sy
                    if date(ey, em, ed) >= ref - timedelta(days=1):
                        break
                else:
                    continue
                if date(sy, sm, sd) > ref + timedelta(days=300):
                    continue
            start, end = date(sy, sm, sd), date(ey, em, ed)
        except ValueError:
            continue
        if end >= start:
            return start, end
    return None


def parse_weekly_schedule(text: str) -> Dict[int, List[Tuple[int, int]]]:
    """{weekday: [(hour, minute)]} from explicit "<days> at <times>" phrases.

    "Fri & Sat at 8pm, Sat & Sun at 2pm" and "Saturdays at 2:00 PM & 7:00 PM"
    qualify. "Saturday, November 7 at 8pm" does not (it names a date), and a
    bare "Evenings 7:30 PM" does not (it names no days).
    """
    schedule: Dict[int, List[Tuple[int, int]]] = {}
    for m in _WEEKLY_RE.finditer(text or ''):
        names = list(re.finditer(_WEEKDAY, m.group(1), re.I))
        days = {_WEEKDAYS[n.group(0).lower()[:3]] for n in names}
        for a, b in zip(names, names[1:]):
            # "Thu-Sat" names every day between, wrapping past Sunday.
            if _DAY_RANGE_SEP_RE.match(m.group(1)[a.end():b.start()]):
                day = _WEEKDAYS[a.group(0).lower()[:3]]
                last = _WEEKDAYS[b.group(0).lower()[:3]]
                while day != last:
                    days.add(day)
                    day = (day + 1) % 7
        times = [clock(t) for t in _TIME_RE.finditer(m.group(2))]
        for d in days:
            schedule.setdefault(d, [])
            schedule[d].extend(t for t in times if t not in schedule[d])
    return {d: sorted(ts) for d, ts in schedule.items()}


def parse_dark_dates(text: str, ref: date) -> Set[date]:
    """Dates named in a "(Dark Thanksgiving Weekend, Nov 27 - Nov 29)" note.

    Also "(Dark Dec 25)", "(Dark, Dec 25)", "(No performance Dec 24 - Dec 26)"
    and "(no show Dec 25th)": a single date or a range inside the parentheses.
    """
    dark: Set[date] = set()
    for m in _DARK_RE.finditer(text or ''):
        rng = parse_date_range(m.group(1), ref, ref)
        if rng:
            day = rng[0]
            while day <= rng[1]:
                dark.add(day)
                day += timedelta(days=1)
            continue
        for md in _MONTH_DAY_RE.finditer(m.group(1)):
            for year in (ref.year, ref.year + 1):
                try:
                    d = date(year, month_number(md.group(1)), int(md.group(2)))
                except ValueError:
                    break
                if d >= ref - timedelta(days=7):
                    dark.add(d)
                    break
    return dark


def parse_dated_performances(text: str, today: date, lo: Optional[date] = None,
                             hi: Optional[date] = None) -> List[datetime]:
    """Dated performances with a time: "Sunday, December 6th - 7:00pm",
    "December 18th & 19th - 8pm", "Thu, Nov 12th at 8:00 pm". Dates that fit
    no year inside the run (lo..hi) are dropped.
    """
    found: List[datetime] = []
    for m in _DATED_RE.finditer(text or ''):
        weekday = _WEEKDAYS[m.group(1).lower()[:3]] if m.group(1) else None
        month = month_number(m.group(2))
        year = int(m.group(5)) if m.group(5) else None
        t = _TIME_RE.search(m.group(6))
        hour, minute = clock(t)
        for n, day in enumerate((m.group(3), m.group(4))):
            if not day:
                continue
            d = resolve_date(month, int(day), year, today, lo, hi)
            # The weekday belongs to the first date; one that disagrees means a
            # typo or a past date rolled into another year.
            if d and n == 0 and weekday is not None and d.weekday() != weekday:
                break
            if d:
                dt = datetime(d.year, d.month, d.day, hour, minute)
                if dt not in found:
                    found.append(dt)
    return sorted(found)


def expand_weekly(start: date, end: date, schedule: Dict[int, List[Tuple[int, int]]],
                  today: date, dark: Iterable[date] = (),
                  max_weeks: int = MAX_WEEKS) -> List[datetime]:
    """Performances on the schedule inside the run, from today, up to max_weeks."""
    dark = set(dark)
    first = max(start, today)
    last = min(end, first + timedelta(weeks=max_weeks) - timedelta(days=1))
    out: List[datetime] = []
    day = first
    while day <= last:
        if day not in dark:
            for hour, minute in schedule.get(day.weekday(), []):
                out.append(datetime(day.year, day.month, day.day, hour, minute))
        day += timedelta(days=1)
    return out


class TheaterScraper(BaseScraper):
    """Base for a single-stage theater whose runs are read from page text."""

    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT: Optional[float] = None
    VENUE_LNG: Optional[float] = None
    CATEGORY = 'Theater'

    def run_events(self, title: str, url: str, start: date, end: date,
                   description: str = '', performances: Optional[List[datetime]] = None,
                   schedule: Optional[Dict[int, List[Tuple[int, int]]]] = None,
                   dark: Iterable[date] = (), single_time: Optional[Tuple[int, int]] = None,
                   price: Optional[float] = None, price_note: str = '',
                   is_free: bool = False, image_url: str = '', category: str = '',
                   venue_name: str = '', address: str = '',
                   latitude: Optional[float] = None, longitude: Optional[float] = None,
                   price_note_by_weekday: Optional[Dict[int, str]] = None,
                   ) -> List[Event]:
        """Events for one run, by the three-step rule in the module docstring.

        ``single_time`` gives a one-night run its showtime; without it a
        one-night run is listed as a date only. ``price_note_by_weekday``
        ({weekday: note}) overrides ``price_note`` for performances on that day.
        """
        now = now_la()
        today = now.date()
        if end < today:
            self.log(f"  - run already over: {title}")
            return []

        times = list(performances or [])
        how = 'listed'
        if schedule:
            how = 'weekly'
            times += [t for t in expand_weekly(start, end, schedule, today, dark)
                      if t not in times]
        if not times and single_time and start == end:
            times = [datetime(start.year, start.month, start.day, *single_time)]
        if not times and not performances and not schedule:
            how = 'run'

        common = dict(
            title=title, description=description,
            venue_name=venue_name or self.VENUE_NAME, address=address or self.VENUE_ADDRESS,
            image_url=image_url, category=category or self.CATEGORY,
            price=price, price_note=price_note, is_free=is_free,
            latitude=self.VENUE_LAT if latitude is None else latitude,
            longitude=self.VENUE_LNG if longitude is None else longitude,
        )
        events: List[Event] = []
        if how == 'run':
            event = self.create_event(
                event_date=datetime(start.year, start.month, start.day),
                end_date=datetime(end.year, end.month, end.day) if end > start else None,
                url=f"{url}#run-{start:%Y-%m-%d}", **common,
            )
            return [event] if event else []

        for dt in times:
            if dt < now - timedelta(hours=2):
                continue
            fields = dict(common)
            if price_note_by_weekday and dt.weekday() in price_note_by_weekday:
                fields['price_note'] = price_note_by_weekday[dt.weekday()]
            event = self.create_event(
                event_date=dt, url=f"{url}#{dt:%Y-%m-%dT%H:%M}", **fields,
            )
            if event:
                events.append(event)
        if not events:
            self.log(f"  - no upcoming performances ({how}): {title}")
        return events
