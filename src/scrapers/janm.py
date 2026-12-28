"""
Scraper for the Japanese American National Museum (Little Tokyo).
Source: https://www.janm.org/events

Drupal server HTML: each ``li.event-cal__row`` has a type label ("Lectures &
Discussions", "Members Only", ...), a date line ("Thursday, Dec 03, 2026") and,
for most rows, a time line ("7:00 PM - 9:00 PM"). Rows typed "Members Only" are
dropped; a multi-day row keeps its first day as the start and its last as the
end.

JANM is downtown, outside the Westside box, so REGION puts it in the beyond tab.
"""
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://www.janm.org/exhibitions',),
    card='.event-cal__row', title='.events-block__home-title', date='.events-block__home-dates',
    # "Ongoing" shows can't be visited while the building is closed, and the page
    # doesn't say when each returns, so only dated ones count.
    keep=lambda text: text.startswith(('Upcoming', 'Current')) and 'Ongoing' not in text,
    venue=('Japanese American National Museum', '100 N Central Ave, Los Angeles, CA 90012', 34.0496, -118.2386),
))
class JANMScraper(MuseumScraper):
    """Scraper for JANM events."""

    REGION = 'beyond'

    BASE_URL = 'https://www.janm.org'
    EVENTS_URL = 'https://www.janm.org/events'

    VENUE_NAME = 'Japanese American National Museum'
    VENUE_ADDRESS = '100 N Central Ave, Los Angeles, CA 90012'
    VENUE_LAT = 34.0496
    VENUE_LNG = -118.2386

    def __init__(self):
        super().__init__('Japanese American National Museum')

    def scrape(self) -> List[Event]:
        self.log("Starting JANM scrape...")
        self._start_budget()
        html = self.fetch_page(self.EVENTS_URL, retry=2)
        if not html:
            self.log("Failed to fetch the JANM events page")
            return []

        rows = self.parse_html(html).select('li.event-cal__row')
        events: List[Event] = []
        seen = set()
        dropped = {'members': 0, 'past': 0, 'undated': 0}
        for row in rows:
            event = self._parse_row(row, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)

        self.log(f"{len(rows)} row(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_row(self, row, dropped: dict):
        link = row.select_one('.events-block__home-title a')
        title = self.clean_text(link.get_text(' ')) if link else ''
        if not title:
            return None
        kind_el = row.select_one('.events-block__home-event-type')
        kind = self.clean_text(kind_el.get_text(' ')) if kind_el else ''
        if 'member' in kind.lower():
            dropped['members'] += 1
            return None

        lines = [self.clean_text(p.get_text(' ')) for p in row.select('.events-block__home-dates p')]
        dates = parse_dates(lines[0]) if lines else None
        if not dates:
            dropped['undated'] += 1
            self.log(f"Skipping '{title}': no parseable date {lines!r}")
            return None
        clock, _ = parse_times(lines[1]) if len(lines) > 1 else (None, None)
        start = self.combine(dates[0], clock)
        end = self.combine(dates[1], None) if dates[1] else None
        if not self.is_upcoming(start, end, has_time=clock is not None):
            dropped['past'] += 1
            return None

        img = row.select_one('img')
        image_src = (img.get('data-src') or img.get('src') or '') if img else ''
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=self.normalize_url(link['href'], self.BASE_URL),
            description=kind,
            image_url=self.normalize_url(image_src, self.BASE_URL),
        )
