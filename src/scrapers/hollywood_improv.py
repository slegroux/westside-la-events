"""
Scraper for the Hollywood Improv (8162 Melrose Ave).
Source: https://improv.com/hollywood/calendar/

The calendar is WordPress server HTML: one ``a.item.wtimes`` per show carrying
the month, day and weekday, the start time, the room ("@ The Lab") and a status
("Buy Now" / "Wait List", the latter recorded as sold out). The page lists the
next ~5 months and has no years, so the year is resolved from the stated
weekday. Most shows link to their own page (``/hollywood/event/<slug>/<id>/``);
those listed under a comedian's page share one link, so the item's event id is
added as a fragment. The listing page is read once; detail pages are not fetched.
"""
import re
from datetime import datetime
from typing import List

from .comedy_clubs import ComedyClubScraper, month_number, parse_clock, resolve_date
from src.data.models import Event


class HollywoodImprovScraper(ComedyClubScraper):
    """Scraper for the Hollywood Improv calendar."""

    VENUE_NAME = 'Hollywood Improv'
    VENUE_ADDRESS = '8162 Melrose Ave, Los Angeles, CA 90046'
    VENUE_LAT = 34.083733
    VENUE_LNG = -118.3696098

    BASE_URL = 'https://improv.com'
    LISTING_URL = 'https://improv.com/hollywood/calendar/'

    def __init__(self):
        super().__init__('Hollywood Improv')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Hollywood Improv...")
        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Hollywood Improv calendar")
            return []

        items = self.parse_html(html).select('a.item.wtimes')
        self.log(f"Found {len(items)} listed show(s)")

        events: List[Event] = []
        seen = set()
        skipped = 0
        now = datetime.now()
        for item in items:
            start = self._start(item)
            h3 = item.select_one('h3')
            title = self.clean_text(h3.get_text(' ', strip=True)) if h3 else ''
            href = item.get('href', '')
            if not (start and title and href):
                skipped += 1
                continue
            if start < now:
                continue
            url = self.normalize_url(href, self.BASE_URL)
            if '/event/' not in href and item.get('id'):
                # Shows listed under a comedian's page ("/hollywood/comic/<name>/")
                # share one link; the item's event id keeps each URL unique.
                url = f"{url}#{item['id']}"
            if url in seen:
                continue
            seen.add(url)

            room = item.select_one('.city')
            room = self.clean_text(room.get_text(' ', strip=True)).lstrip('@ ').strip() if room else ''
            status = item.select_one('.status')
            sold_out = bool(status) and 'wait list' in status.get_text(strip=True).lower()
            img = item.select_one('.img')
            event = self.make_show(
                title=title,
                start=start,
                url=url,
                description=f"Live comedy at the Hollywood Improv ({room})." if room else '',
                image_url=(img.get('data-src') or '') if img else '',
                sold_out=sold_out,
            )
            if event:
                events.append(event)

        if skipped:
            self.log(f"Skipped {skipped} show(s) with no usable date, time or link")
        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _start(self, item):
        """Show start from the item's month/day/weekday and time, else None."""
        dt, dd = item.select_one('dt'), item.select_one('dd')
        times = item.select_one('.times')
        if not (dt and dd and times):
            return None
        month = month_number(dt.get_text(strip=True))
        m = re.match(r'(\d{1,2})\s*([A-Za-z]+)?', dd.get_text(' ', strip=True))
        clock = parse_clock(times.get_text(' ', strip=True))
        if not (month and m and clock):
            return None
        day = resolve_date(month, int(m.group(1)), m.group(2))
        return datetime.combine(day, clock) if day else None
