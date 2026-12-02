"""
Shared pieces for the art galleries and art spaces outside the Westside
(ICA LA, Armory Center for the Arts, Charlie James, ONE Archives, LACE, Corey
Helford). All are `REGION = 'beyond'` venues with a fixed address.

The mixin builds events the way artlogic.py does: a show is one event from its
opening date to its closing date, kept while it is on view; an opening or
closing reception whose date AND time the page states becomes its own event
with a fragment URL. Reception times are never guessed. The date and
reception parsers are artlogic's own.
"""
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from .artlogic import _TIME_RANGE_RE, _TIME_RE, _to_24h, parse_receptions
from src.data.models import Event

# A year-less date this far ahead is more likely a misread than an event.
MAX_MONTHS_AHEAD = 10


def next_occurrence(month: int, day: int, today: Optional[date] = None) -> Optional[date]:
    """First month/day on or after yesterday, or None if it is more than
    MAX_MONTHS_AHEAD months away (or not a real date)."""
    today = today or datetime.now().date()
    floor = today - timedelta(days=1)
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found >= floor:
            return found if found <= today + timedelta(days=MAX_MONTHS_AHEAD * 31) else None
    return None


def apply_clock(day: datetime, text: str) -> Tuple[datetime, Optional[datetime], bool]:
    """(start, end or None, found) for `day` at the clock time in `text`:
    "7 PM", "7 PM - 8:30 PM" or "2-5 PM". With no time, `day` is returned as is."""
    rng = _TIME_RANGE_RE.search(text or '')
    if rng:
        sh, sm, smer, eh, em, emer = rng.groups()
        if not smer:
            # "11 - 1 pm" starts in the morning
            pm_end = emer.lower().startswith('p')
            smer = 'am' if pm_end and int(sh) % 12 > int(eh) % 12 else emer
        hour, minute = _to_24h(int(sh), sm, smer)
        start = day.replace(hour=hour, minute=minute)
        hour, minute = _to_24h(int(eh), em, emer)
        end = day.replace(hour=hour, minute=minute)
        return start, (end if end > start else None), True
    single = _TIME_RE.search(text or '')
    if single:
        hour, minute = _to_24h(int(single.group(1)), single.group(2), single.group(3))
        return day.replace(hour=hour, minute=minute), None, True
    return day, None, False


class BeyondGalleryMixin:
    """Put before BaseScraper in the bases; subclasses set the VENUE_* constants."""

    REGION = 'beyond'

    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT = 0.0
    VENUE_LNG = 0.0

    def gallery_event(self, **kwargs) -> Optional[Event]:
        """An Art event at this venue (fixed coordinates, so no geocoding unless a
        caller passes latitude=None for an off-site event)."""
        kwargs.setdefault('venue_name', self.VENUE_NAME)
        kwargs.setdefault('address', self.VENUE_ADDRESS)
        kwargs.setdefault('latitude', self.VENUE_LAT)
        kwargs.setdefault('longitude', self.VENUE_LNG)
        return self.create_event(category='Art', **kwargs)

    def show_events(self, title: str, description: str, start: date, end: date,
                    url: str, image_url: str = '', reception_text: str = '') -> List[Event]:
        """The show (start to end, free admission) plus one event per upcoming
        reception that `reception_text` gives a date and a time for."""
        if end < datetime.now().date():
            return []
        events = [self.gallery_event(
            title=title,
            description=description,
            event_date=datetime(start.year, start.month, start.day),
            end_date=datetime(end.year, end.month, end.day),
            url=url,
            image_url=image_url,
            is_free=True,
            price_note='Free admission',
        )]
        now = datetime.now()
        for when, kind in parse_receptions(reception_text, start, end):
            if when < now:
                continue  # already happened; the show itself is what's left
            label = f'{kind} Reception' if kind else 'Reception'
            joiner = '-' if '#' in url else '#'
            slug = label.lower().replace(' ', '-')
            events.append(self.gallery_event(
                title=f'{label}: {title}',
                description=f"{label} for {title} at {self.VENUE_NAME}, "
                            f"{when:%A, %B %-d, %-I:%M %p}. {description}".strip(),
                event_date=when,
                url=f'{url}{joiner}{slug}-{when:%Y-%m-%dT%H%M}',
                image_url=image_url,
                is_free=True,
                price_note='Free admission',
            ))
        return [e for e in events if e]
