"""
Scraper for the Autry Museum of the American West (Griffith Park).
Source: https://theautry.org/events/calendar

Drupal server HTML in two-week windows (``/events/calendar`` for the window
starting today, then ``/events/calendar/YYYY-MM-DD``). Under each day heading
are the programs for that day, but most rows are standing programs repeated on
every day ("Family Play Space", "Weekend Museum Tours", exhibition runs). A row
is kept only when its own date line states one date and a clock time
("Friday, December 4, 2026, 10-11 a.m."); the rest are recurrences the page does
not date and are dropped. A row whose only category is "Member Events" is
members-only and dropped too.

Reads at most MAX_PAGES windows. The Autry is in Griffith Park, outside the
Westside box, so REGION puts it in the beyond tab.
"""
import re
from datetime import date, timedelta
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://theautry.org/exhibitions',),
    card='article.node-type--exhibition', title='h3', date='.event-date',
    venue=('Autry Museum of the American West', '4700 Western Heritage Way, Los Angeles, CA 90027', 34.1486, -118.2813),
))
class AutryScraper(MuseumScraper):
    """Scraper for the Autry's dated events."""

    REGION = 'beyond'

    BASE_URL = 'https://theautry.org'
    CALENDAR_URL = 'https://theautry.org/events/calendar'
    MAX_PAGES = 3
    WINDOW_DAYS = 14

    VENUE_NAME = 'Autry Museum of the American West'
    VENUE_ADDRESS = '4700 Western Heritage Way, Los Angeles, CA 90027'
    VENUE_LAT = 34.1486
    VENUE_LNG = -118.2813

    def __init__(self):
        super().__init__('The Autry')

    def _page_urls(self) -> List[str]:
        today = date.today()
        return [self.CALENDAR_URL] + [
            f"{self.CALENDAR_URL}/{today + timedelta(days=self.WINDOW_DAYS * n):%Y-%m-%d}"
            for n in range(1, self.MAX_PAGES)
        ]

    def scrape(self) -> List[Event]:
        self.log("Starting Autry scrape...")
        self._start_budget()
        events: List[Event] = []
        seen = set()
        dropped = {'undated': 0, 'members': 0, 'past': 0}
        rows = pages = 0
        for url in self._page_urls():
            if self._over_budget():
                self.log("Time budget spent; stopping paging")
                break
            html = self.fetch_page(url, retry=1)
            if not html:
                continue
            pages += 1
            for article in self.parse_html(html).select('.view-content article'):
                rows += 1
                event = self._parse_article(article, dropped)
                if event and event.url not in seen:
                    seen.add(event.url)
                    events.append(event)

        self.log(f"{pages} page(s), {rows} row(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_article(self, article, dropped: dict):
        link = article.select_one('.event-title a')
        date_el = article.select_one('.autry-field-date')
        title = self.clean_text(link.get_text(' ')) if link else ''
        text = self.clean_text(date_el.get_text(' ')) if date_el else ''
        dates = parse_dates(text)
        # After the year there must be a clock time and nothing like a date
        # range, otherwise this is a standing program the page does not date.
        remainder = re.sub(r'^.*?\d{4},?', '', text, count=1)
        clock, end_clock = parse_times(remainder)
        if not title or not dates or dates[1] or not clock:
            dropped['undated'] += 1
            return None

        category_el = article.select_one('.event-category')
        categories = [c.strip() for c in (category_el.get_text(' ') if category_el else '').split(',') if c.strip()]
        if categories == ['Member Events']:
            dropped['members'] += 1
            return None

        start = self.combine(dates[0], clock)
        end = self.combine(dates[0], end_clock) if end_clock else None
        if not self.is_upcoming(start):
            dropped['past'] += 1
            return None

        img = article.select_one('.media img')
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=f"{self.normalize_url(link['href'], self.BASE_URL)}#{start:%Y-%m-%d}",
            description=', '.join(categories),
            image_url=self.normalize_url(img['src'], self.BASE_URL) if img and img.get('src') else '',
        )
