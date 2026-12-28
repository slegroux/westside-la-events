"""
Scrapers for the two Natural History Museums of LA County sites that share one
Drupal calendar: the Natural History Museum (nhm.org/calendar) and the La Brea
Tar Pits (tarpits.org/calendar).

The calendar is a day-grouped list. Each ``.events-main-list-day`` block holds a
weekday, month and day number (the year is only implied) and one card per
program on that day, with a frequency label ("daily", "weekly", "monthly on
Monday"), an optional "through MM/DD/YY" bound, the start times and a short
note. A page covers about a day; nhm.org has some 200 pages, so only the first
MAX_PAGES are read. Because NHM repeats its standing attractions every day, a
card is kept by these rules (everything else is logged as dropped):

- exhibitions ("Special Exhibitions"), closure notices and programs for
  school groups (labelled for educators and students only): dropped;
- no frequency (a one-off program): one event per start time;
- "weekly" with a "through" bound (a dated tour series): one event per
  start time on each day the page lists it;
- any other frequency with a "through" bound (a nightly run, a monthly day):
  one event for the series, starting on the first day the page lists it and
  ending on the "through" date, as a show that runs across a date range;
- any other recurring card (daily or weekly with no end, such as films and live
  animal shows): dropped, since the page gives no end to the schedule.

Years are inferred as the next occurrence of the month/day, which the forward
calendar makes unambiguous.
"""
import re
from datetime import date
from typing import Dict, List, Optional

from .museum_common import MuseumScraper, next_occurrence, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event
from src.utils.geo_filter import is_in_coverage_area

_MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july',
           'august', 'september', 'october', 'november', 'december')
_THROUGH_RE = re.compile(r'through\s+(\d{1,2})/(\d{1,2})/(\d{2,4})', re.I)
_CLOSURE_RE = re.compile(r'\b(closed|closure)\b', re.I)


class NHMLACCalendarScraper(MuseumScraper):
    """Parser for the shared NHMLAC calendar; subclasses name the museum."""

    BASE_URL = ''
    CALENDAR_URL = ''
    # The calendar tags each card with its museum ("nhm", "LBTP", ...).
    SOURCE_TAG = ''
    MAX_PAGES = 12

    def scrape(self) -> List[Event]:
        self.log(f"Starting {self.source_name} scrape...")
        self._start_budget()
        events: List[Event] = []
        seen = set()
        series_seen = set()
        dropped = {'exhibition': 0, 'closure': 0, 'school': 0, 'recurring': 0,
                   'other_museum': 0, 'undated': 0, 'past': 0}
        cards = pages = 0
        for page in range(self.MAX_PAGES):
            if self._over_budget():
                self.log(f"Time budget spent before page {page}; keeping {len(events)} events")
                break
            html = self.fetch_page(f"{self.CALENDAR_URL}?page={page}", retry=1)
            if not html:
                continue
            days = self.parse_html(html).select('.events-main-list-day')
            if not days:
                break
            pages += 1
            for day_block in days:
                day = self._block_day(day_block)
                if not day:
                    dropped['undated'] += 1
                    continue
                for card in day_block.select('.bc-c-callout-sm-horz--calendar'):
                    cards += 1
                    for event in self._parse_card(card, day, series_seen, dropped):
                        if event.url not in seen:
                            seen.add(event.url)
                            events.append(event)

        self.log(f"{pages} page(s), {cards} card(s): kept {len(events)}, dropped {dropped}")
        return events

    @staticmethod
    def _block_day(day_block) -> Optional[date]:
        month_el = day_block.select_one('[data-month]')
        number_el = day_block.select_one('.events-main-list-day__date .bc-f-display')
        if not month_el or not number_el:
            return None
        name = month_el.get_text(strip=True).lower()
        digits = re.sub(r'\D', '', number_el.get_text())
        if name not in _MONTHS or not digits:
            return None
        return next_occurrence(_MONTHS.index(name) + 1, int(digits))

    def _parse_card(self, card, day: date, series_seen: set, dropped: Dict[str, int]) -> List[Event]:
        def text(selector: str) -> str:
            el = card.select_one(selector)
            return self.clean_text(el.get_text(' ')) if el else ''

        tag = text('.bc-u-tag')
        if self.SOURCE_TAG and tag.lower() != self.SOURCE_TAG.lower():
            dropped['other_museum'] += 1
            return []
        # The title is <h3><p>Title</p></h3>, which the HTML parser splits into
        # an empty h3 followed by the p.
        heading = card.select_one('h3.bc-f-teaser-title')
        title = self.clean_text(heading.get_text(' ')) if heading else ''
        if heading and not title and heading.find_next_sibling('p'):
            title = self.clean_text(heading.find_next_sibling('p').get_text(' '))
        link = card.select_one('a.bc-c-callout-sm-horz__block-link')
        if not title or not link:
            return []
        labels = [self.clean_text(el.get_text(' ')) for el in card.select('.bc-u-callout-label')]
        if 'Special Exhibitions' in labels:
            dropped['exhibition'] += 1
            return []
        if _CLOSURE_RE.search(title):
            dropped['closure'] += 1
            return []
        if 'Educators & Students' in labels and 'Adults' not in labels:
            dropped['school'] += 1
            return []

        freq = text('.bc-f-cal-freq').lower()
        through = self._through(text('.bc-f-cal-sub-title'))
        if freq and not through:
            dropped['recurring'] += 1
            return []

        url = self.normalize_url(link['href'], self.BASE_URL)
        clocks = [parse_times(li.get_text(' '))[0] for li in card.select('.bc-time-lower--container li')]
        clocks = [c for c in clocks if c] or [None]
        description = text('.bc-u-mg-btm--s p')
        series = bool(freq) and not freq.startswith('weekly')
        if series:
            if url in series_seen:
                return []
            series_seen.add(url)
            clocks = clocks[:1]
            notes = text('.bc-f-special-notes-description')
            description = ' '.join(p for p in (description, notes) if p)

        img = card.select_one('img[src]')
        events = []
        for clock in clocks:
            start = self.combine(day, clock)
            end = self.combine(through, None) if series else None
            if not self.is_upcoming(start, end, has_time=clock is not None):
                dropped['past'] += 1
                continue
            stamp = f"{start:%Y-%m-%dT%H%M}" if clock else f"{start:%Y-%m-%d}"
            event = self.make_event(
                title=title,
                start=start,
                end=end,
                url=f"{url}#{stamp}",
                description=description,
                image_url=self.normalize_url(img['src'], self.BASE_URL) if img else '',
            )
            if event:
                events.append(event)
        return events

    @staticmethod
    def _through(text: str) -> Optional[date]:
        m = _THROUGH_RE.search(text)
        if not m:
            return None
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(2000 + year if year < 100 else year, month, day)
        except ValueError:
            return None


@with_exhibitions(Exhibitions(
    urls=('https://nhm.org/experience-nhm/exhibitions-natural-history-museum',),
    card='a.bc-c-teaser-card', title='h3', date='.bc-f-h6', detail='main',
    venue=('Natural History Museum', '900 Exposition Blvd, Los Angeles, CA 90007', 34.0171, -118.2887),
))
class NaturalHistoryMuseumScraper(NHMLACCalendarScraper):
    """Natural History Museum (Exposition Park)."""

    REGION = 'beyond'

    BASE_URL = 'https://nhm.org'
    CALENDAR_URL = 'https://nhm.org/calendar'
    SOURCE_TAG = 'nhm'
    MAX_PAGES = 16

    VENUE_NAME = 'Natural History Museum of Los Angeles County'
    VENUE_ADDRESS = '900 Exposition Blvd, Los Angeles, CA 90007'
    VENUE_LAT = 34.0171
    VENUE_LNG = -118.2887

    def __init__(self):
        super().__init__('Natural History Museum')


class LaBreaTarPitsScraper(NHMLACCalendarScraper):
    """La Brea Tar Pits (Miracle Mile). Closed for construction, its calendar
    holds a weekly tour series."""

    BASE_URL = 'https://tarpits.org'
    CALENDAR_URL = 'https://tarpits.org/calendar'
    SOURCE_TAG = 'LBTP'
    MAX_PAGES = 3

    VENUE_NAME = 'La Brea Tar Pits'
    VENUE_ADDRESS = '5801 Wilshire Blvd, Los Angeles, CA 90036'
    VENUE_LAT = 34.0638
    VENUE_LNG = -118.3557

    # Whatever the coverage check says: the Westside tab when inside it, else beyond.
    REGION = 'westside' if is_in_coverage_area(VENUE_LAT, VENUE_LNG) else 'beyond'

    def __init__(self):
        super().__init__('La Brea Tar Pits')
