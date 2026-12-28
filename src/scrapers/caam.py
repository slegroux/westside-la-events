"""
Scraper for the California African American Museum (Exposition Park).
Source: https://caamuseum.org/programs

The programs page is a Vue app that loads its own public JSON,
``/sirvy/programs?service=programs`` (no key). Its ``week`` list is a rolling
window of about three weeks. Each item has ``content.date`` ("Thursday,
December 3, 2026"), a ``start_time`` that usually omits am/pm ("7:00") and an
``end_time`` that carries it ("9:00 p.m."), a category and the text. Admission
and programs are free, so every event is marked free.

CAAM is in Exposition Park, outside the Westside box, so REGION puts it in the
beyond tab.
"""
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://caamuseum.org/exhibitions',), js=True, free=True,
    card='.screen a[href*="/exhibitions/"]', title='h2.h-xl', date='h2.h-l',
    keep=lambda text: 'Art + Practice' not in text,  # shown at another venue
    venue=('California African American Museum', '600 State Dr, Los Angeles, CA 90037', 34.0160, -118.2835),
))
class CAAMScraper(MuseumScraper):
    """Scraper for CAAM programs."""

    REGION = 'beyond'

    BASE_URL = 'https://caamuseum.org'
    API_URL = 'https://caamuseum.org/sirvy/programs?service=programs'

    VENUE_NAME = 'California African American Museum'
    VENUE_ADDRESS = '600 State Dr, Los Angeles, CA 90037'
    VENUE_LAT = 34.0160
    VENUE_LNG = -118.2835

    def __init__(self):
        super().__init__('California African American Museum')

    def scrape(self) -> List[Event]:
        self.log("Starting CAAM scrape...")
        self._start_budget()
        data = self.fetch_json(self.API_URL, method='GET')
        items = (data or {}).get('week') if isinstance(data, dict) else None
        if not items:
            self.log("CAAM programs feed had no 'week' list")
            return []

        events: List[Event] = []
        seen = set()
        dropped = {'virtual': 0, 'past': 0, 'undated': 0}
        for item in items:
            event = self._parse_item(item, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)

        self.log(f"{len(items)} item(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_item(self, item: dict, dropped: dict):
        content = item.get('content') or {}
        title = self.clean_text(content.get('title') or item.get('title') or '')
        if not title:
            return None
        if str(content.get('virtual', '0')) == '1':
            dropped['virtual'] += 1
            return None

        dates = parse_dates(content.get('date') or '')
        if not dates:
            dropped['undated'] += 1
            self.log(f"Skipping '{title}': no parseable date {content.get('date')!r}")
            return None
        start_time = (content.get('start_time') or '').strip()
        end_time = (content.get('end_time') or '').strip()
        # "7:00" + "9:00 p.m." reads as the range "7:00 - 9:00 p.m.".
        # With no start time the item is date-only: an end time alone is not a start.
        clock, end_clock = (parse_times(f"{start_time} - {end_time}" if end_time else start_time)
                            if start_time else (None, None))
        start = self.combine(dates[0], clock)
        end = self.combine(dates[0], end_clock) if clock and end_clock else None
        if not self.is_upcoming(start, has_time=clock is not None):
            dropped['past'] += 1
            return None

        files = item.get('files') or []
        image_url = next((f['url'] for f in files if f.get('type') == 'image' and f.get('url')), '')
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=item.get('url') or f"{self.BASE_URL}/programs",
            description=self.clean_text((content.get('text') or '').replace('*', '')),
            image_url=image_url,
            is_free=True,
        )
