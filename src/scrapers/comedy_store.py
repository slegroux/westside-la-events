"""
Scraper for The Comedy Store (8433 Sunset Blvd, Sunset Strip).
Source: https://thecomedystore.com/calendar

Server HTML with one page per day (``/calendar/day/YYYY-MM-DD``, ~5 shows a
night across the Main, Original and Belly rooms). The month view repeats only
the first few days, so the next DAYS_AHEAD day pages are read, which also bounds
the fetches. Each ``.show-item`` carries the title, "Wednesday, December 2",
the start time, the room and the lineup. The show link
(``/calendar/show/<id>/<iso-date>-<slug>``) gives the year and keeps every show's
URL unique. The displayed time is used; the link's own time can differ from it.

The club sits north of the Westside box (lat 34.09), so it is a 'beyond' source.
"""
import re
from datetime import datetime, timedelta
from typing import List

from .comedy_clubs import ComedyClubScraper, month_number, parse_clock
from src.data.models import Event


class ComedyStoreScraper(ComedyClubScraper):
    """Scraper for The Comedy Store's daily calendar pages."""

    REGION = 'beyond'

    VENUE_NAME = 'The Comedy Store'
    VENUE_ADDRESS = '8433 Sunset Blvd, West Hollywood, CA 90069'
    VENUE_LAT = 34.0905
    VENUE_LNG = -118.3728

    BASE_URL = 'https://thecomedystore.com'
    DAY_URL = 'https://thecomedystore.com/calendar/day/{day}'
    DAYS_AHEAD = 14

    # "/calendar/show/4436/2026-12-02t200000-0800-andy-haynes"
    _SHOW_DATE_RE = re.compile(r'/calendar/show/\d+/(\d{4})-(\d{2})-(\d{2})t')
    # "Wednesday, December 2"
    _DISPLAY_DATE_RE = re.compile(r'([A-Za-z]+),\s+([A-Za-z]+)\s+(\d{1,2})')

    def __init__(self):
        super().__init__('The Comedy Store')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Comedy Store...")
        today = datetime.now().date()
        urls = [self.DAY_URL.format(day=today + timedelta(days=i)) for i in range(self.DAYS_AHEAD)]
        self.prefetch_pages(urls, max_concurrent=3)

        events: List[Event] = []
        seen = set()
        skipped = 0
        now = datetime.now()
        for url in urls:
            html = self.fetch_page(url)
            if not html:
                self.log(f"No page for {url}")
                continue
            for item in self.parse_html(html).select('.show-item'):
                event = self._parse_item(item)
                if not event:
                    skipped += 1
                    continue
                if event.event_date < now or event.url in seen:
                    continue
                seen.add(event.url)
                events.append(event)

        if skipped:
            self.log(f"Skipped {skipped} show(s) with no usable date or time")
        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _parse_item(self, item):
        link = item.select_one('h2.show-title a[href]')
        if not link:
            return None
        title = self.clean_text(link.get_text(' ', strip=True))
        href = link['href']
        m = self._SHOW_DATE_RE.search(href)
        shown = self._DISPLAY_DATE_RE.search(item.get_text(' ', strip=True))
        clock = parse_clock(item.select_one('.fa-clock').parent.get_text(' ', strip=True)) \
            if item.select_one('.fa-clock') else None
        if not (title and m and shown and clock):
            return None
        year, month, day = (int(g) for g in m.groups())
        # The shown month/day must agree with the link's date, else the page is
        # inconsistent and the date can't be trusted.
        if (month_number(shown.group(2)), int(shown.group(3))) != (month, day):
            return None

        room = item.select_one('h3.text-white')
        room = self.clean_text(room.get_text(' ', strip=True)) if room else ''
        room = re.sub(r'^[A-Z]{2}\s+', '', room)
        names = [self.clean_text(a.get_text(' ', strip=True)) for a in item.select('.lineup-item a')]
        names = [n for n in names if n]
        parts = [f"The Comedy Store, {room}." if room else '']
        if names:
            parts.append('Lineup: ' + ', '.join(names) + '.')
        image = item.select_one('.show_image img')
        image_url = image.get('src', '') if image else ''
        if image_url.startswith('//'):
            image_url = 'https:' + image_url
        return self.make_show(
            title=title,
            start=datetime(year, month, day, clock.hour, clock.minute),
            url=self.normalize_url(href, self.BASE_URL),
            description=' '.join(p for p in parts if p),
            image_url=image_url,
        )
