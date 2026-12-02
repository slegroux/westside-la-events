"""
Scraper for the Laband Art Gallery at Loyola Marymount University (Westchester).
Sources (university CMS, static HTML, one ``div.feature`` card per item):
  https://cfa.lmu.edu/labandgallery/exhibitions/current/  and  .../future/
      shows, dated "Sept. 24 - Dec. 5, 2026" (the year is stated)
  https://cfa.lmu.edu/labandgallery/events/
      openings, tours, walkthroughs, dated "Sat. Sep. 26 / 1-3 p.m." (NO year)

Shows are built by ArtlogicGalleryScraper (a date range, kept while on view;
the receptions come from the events page, so show pages are not fetched).

The events page gives no year. The year is inferred as the next occurrence of
that month/day on or after yesterday, and an event that would land more than
MAX_MONTHS_AHEAD months out is rejected and logged instead of guessed. That
limit is 6, tighter than the 10 months used for music venues: this page keeps
a semester's finished events listed, and a past "Sep. 26" read in December
would otherwise reappear as a phantom event next September. An event with no
clock time is skipped, never given one.
"""
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from .artlogic import ArtlogicGalleryScraper
from .weekly import la_now
from src.data.models import Event

_MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}
# "Sat. Sep. 26", "Wednesday, October 28", "Nov. 14"
_DAY_RE = re.compile(
    r'\b(?P<month>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?P<day>\d{1,2})\b',
    re.I,
)
_CLOCK = r'(\d{1,2})(?::(\d{2}))?'
_MERIDIEM = r'([ap])\.?m\.?'
# "1-3 p.m.", "11 a.m. - 1 p.m.", "10:30-11:30 am"
_RANGE_RE = re.compile(
    rf'{_CLOCK}\s*(?:{_MERIDIEM})?\s*[-–—]\s*{_CLOCK}\s*{_MERIDIEM}', re.I)
_SINGLE_RE = re.compile(rf'{_CLOCK}\s*{_MERIDIEM}', re.I)


def _hm(hour: int, minute: Optional[str], meridiem: str) -> tuple:
    return hour % 12 + (12 if meridiem.lower() == 'p' else 0), int(minute or 0)


def parse_clock_range(text: str) -> Optional[tuple]:
    """((h, m), (h, m) or None) from "1-3 p.m." / "6 p.m.", or None."""
    rng = _RANGE_RE.search(text)
    if rng:
        sh, sm, smer, eh, em, emer = rng.groups()
        if not smer:
            smer = emer
            # "11 - 1 pm" starts in the morning
            if emer.lower() == 'p' and int(sh) % 12 > int(eh) % 12:
                smer = 'a'
        return _hm(int(sh), sm, smer), _hm(int(eh), em, emer)
    single = _SINGLE_RE.search(text)
    if single:
        hour, minute, meridiem = single.groups()
        return _hm(int(hour), minute, meridiem), None
    return None


class LabandGalleryScraper(ArtlogicGalleryScraper):
    """Laband Art Gallery, LMU."""

    SOURCE_NAME = 'Laband Art Gallery'
    BASE_URL = 'https://cfa.lmu.edu'
    VENUE_NAME = 'Laband Art Gallery (LMU)'
    VENUE_ADDRESS = '1 LMU Dr, Los Angeles, CA 90045'
    VENUE_LAT = 33.9706135
    VENUE_LNG = -118.419012

    SHOW_PAGES = ('/labandgallery/exhibitions/current/', '/labandgallery/exhibitions/future/')
    EVENTS_URL = 'https://cfa.lmu.edu/labandgallery/events/'
    # Longest lead for a year-less event date (see the module docstring).
    MAX_MONTHS_AHEAD = 6

    # ------------------------------------------------------------------ shows

    def _cards(self, html: str) -> List[Dict[str, Any]]:
        """Each ``div.feature`` card as its title, blurb, heading lines, link, image."""
        cards = []
        for card in self.parse_html(html).find_all('div', class_='feature'):
            title_el = card.find(class_='feature__title')
            heading_el = card.find(class_='feature__heading')
            if not (title_el and heading_el):
                continue
            blurb = card.find(class_='feature__preheading')
            link = card.select_one('.feature__cta a[href]')
            image = card.find('img')
            heading_lines = [self.clean_text(line) for line in heading_el.get_text('\n').split('\n')]
            cards.append({
                'title': self.clean_text(title_el.get_text(' ')),
                'blurb': self.clean_text(blurb.get_text(' ')) if blurb else '',
                'lines': [line for line in heading_lines if line],
                'href': link['href'].strip() if link else '',
                'image_url': (self.normalize_url(image['src'], self.BASE_URL)
                              if image and image.get('src') else ''),
            })
        return cards

    def _collect_items(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for path in self.SHOW_PAGES:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            if not html:
                self.log(f"Failed to fetch {path}")
                continue
            for card in self._cards(html):
                items.append({
                    'title': card['title'],
                    'date_text': ' '.join(card['lines']),
                    'location': '',
                    'description': card['blurb'][:1500],
                    'href': card['href'],
                    'image_url': card['image_url'],
                    'fetch_detail': False,
                })
        return items

    # ----------------------------------------------------------------- events

    def scrape(self) -> List[Event]:
        events = super().scrape()
        events.extend(self._scrape_events())
        return events

    def _infer_date(self, month: int, day: int, today: date) -> Optional[date]:
        """Next month/day on or after yesterday, within MAX_MONTHS_AHEAD."""
        floor = today - timedelta(days=1)
        for year in (floor.year, floor.year + 1, floor.year + 2):
            try:
                found = date(year, month, day)
            except ValueError:
                continue  # Feb 29 in a common year
            if found >= floor:
                limit_month = today.month - 1 + self.MAX_MONTHS_AHEAD
                limit = date(today.year + limit_month // 12, limit_month % 12 + 1,
                             min(today.day, 28))
                return found if found <= limit else None
        return None

    def _scrape_events(self) -> List[Event]:
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        now = la_now()
        events: List[Event] = []
        seen = set()
        for card in self._cards(html):
            text = ' '.join(card['lines'])
            day = _DAY_RE.search(text)
            if not day:
                self.log(f"  - no date on event, skipping: {card['title']}")
                continue
            when = self._infer_date(_MONTHS[day.group('month')[:3].lower()],
                                    int(day.group('day')), now.date())
            if when is None:
                self.log(f"  - {day.group(0)} is past or too far ahead for a year-less date, "
                         f"skipping: {card['title']}")
                continue
            clock = parse_clock_range(text[day.end():])
            if not clock:
                self.log(f"  - no clock time on event, skipping: {card['title']}")
                continue
            (sh, sm), end_clock = clock
            start = datetime(when.year, when.month, when.day, sh, sm)
            end = datetime(when.year, when.month, when.day, *end_clock) if end_clock else None
            if end is not None and end <= start:
                end = None
            if (end or start) < now:
                continue
            url = card['href'] or self.EVENTS_URL
            if url in seen:
                continue
            seen.add(url)
            event = self.create_event(
                title=f"{card['title']} at Laband Art Gallery",
                description=card['blurb'],
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=start,
                end_date=end,
                url=url,
                image_url=card['image_url'],
                category='Art',
                is_free=True,
                price_note='Free admission',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)
                self.log(f"  + {start:%Y-%m-%d %H:%M} {event.title}")
        self.log(f"Scraped {len(events)} event(s)")
        return events
