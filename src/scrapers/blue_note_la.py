"""
Scraper for Blue Note Los Angeles (6372 W Sunset Blvd, Hollywood).
Source: https://www.bluenotejazz.com/la/shows/

The shows page has a server-rendered month grid (``?calendar_view&month=M&yr=YYYY``).
Each day cell holds one ``div.day-wrap`` per show:

    <div class='day'>4</div>
    <div class='day-wrap'>
      <h3><a href='.../la/tm-event/<slug>/'>Title</a></h3>
      <div class='showtimes'><a><time>7:00 PM</time> & <time>9:30 PM</time></a>
        <div class='venue'>Blue Note Los Angeles</div></div>

We read the current and next month only (two fetches). A show usually has two
sets; we emit ONE event per listing at its first set and name every set in the
description. A residency reuses one ``/tm-event/`` URL on every night, so each
event URL gets a ``#<iso-minute>`` fragment (otherwise consecutive nights would
merge in ``Database.insert_event``). The grid carries no prices, so price is
left unknown.

Hollywood is outside the Westside box, so REGION opts into the "beyond" tab.
"""
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


class BlueNoteLAScraper(BaseScraper):
    """Scraper for Blue Note Los Angeles shows."""

    REGION = 'beyond'

    BASE_URL = 'https://www.bluenotejazz.com'
    MONTH_URL = BASE_URL + '/la/shows/?calendar_view&month={month}&yr={year}'

    VENUE_NAME = 'Blue Note Los Angeles'
    VENUE_ADDRESS = '6372 W Sunset Blvd, Los Angeles, CA 90028'
    VENUE_LAT = 34.0979084
    VENUE_LNG = -118.328384

    MONTHS_AHEAD = 2  # current + next month

    def __init__(self):
        super().__init__(self.VENUE_NAME)
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Blue Note Los Angeles...")
        events: List[Event] = []
        now = la_now()
        seen = set()

        for offset in range(self.MONTHS_AHEAD):
            index = now.month - 1 + offset
            year, month = now.year + index // 12, index % 12 + 1
            html = self.fetch_page(self.MONTH_URL.format(month=month, year=year))
            if not html:
                self.log(f"Failed to fetch {year}-{month:02d} calendar")
                continue

            soup = self.parse_html(html)
            for cell in soup.select('.mini_calendar td'):
                day_el = cell.select_one('.day')
                if not day_el or not day_el.get_text(strip=True).isdigit():
                    continue
                day = int(day_el.get_text(strip=True))
                for wrap in cell.select('.day-wrap'):
                    try:
                        event = self._parse_show(wrap, year, month, day, now)
                    except Exception as e:
                        self.log(f"  ✗ error parsing show on {year}-{month:02d}-{day:02d}: {e}")
                        continue
                    if not event or event.url in seen:
                        continue
                    seen.add(event.url)
                    events.append(event)

        if not events:
            self.log("No upcoming shows found")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_show(self, wrap, year: int, month: int, day: int,
                    now: datetime) -> Optional[Event]:
        heading = wrap.find('h3')
        title = self.clean_text(heading.get_text(' ', strip=True)) if heading else ''
        times = [self._parse_time(t.get_text()) for t in wrap.select('.showtimes time')]
        times = [t for t in times if t]
        if not title or not times:
            self.log(f"  - skipping show without title/time on {year}-{month:02d}-{day:02d}")
            return None

        starts = [datetime(year, month, day, h, m) for h, m in times]
        if starts[-1] < now:  # last set already over
            return None
        start = starts[0]

        link = wrap.find('a', href=True)
        href = link['href'].strip() if link else ''
        url = f"{href or self.BASE_URL + '/la/shows/'}#{start:%Y-%m-%dT%H:%M}"

        venue_el = wrap.select_one('.venue')
        room = self.clean_text(venue_el.get_text(' ', strip=True)) if venue_el else ''
        sets = ' & '.join(f"{s:%-I:%M %p}" for s in starts)
        description = f"Sets at {sets}."
        if room and room != self.VENUE_NAME:
            description = f"{room}. {description}"

        img = wrap.select_one('.the-image')
        image_url = img.get('data-src', '').strip() if img else ''

        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=image_url,
            category='Music',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    @staticmethod
    def _parse_time(text: str) -> Optional[tuple]:
        m = re.search(r'(\d{1,2})(?::(\d{2}))?\s*([AP]M)', text or '', re.I)
        if not m:
            return None
        hour = int(m.group(1)) % 12 + (12 if m.group(3).upper() == 'PM' else 0)
        return hour, int(m.group(2) or 0)
