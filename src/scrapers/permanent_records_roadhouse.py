"""
Scraper for Permanent Records Roadhouse (Cypress Park, Los Angeles).
Source: http://roadhouse.permanentrecordsla.com/

The home page is a hand-written static HTML table, one ``<tr>`` per show:

    <td> flyer image
    <td> <i>Wednesday, December 2nd - 9:30</i><BR><BR> Headliner<BR>Support...
    <td> $10 ADVANCE<BR>$15 DOS ... <a href="ticket link">Buy tickets!</a>

Dates have no year and go through ``yearless.py``; the weekday the venue prints
is checked against the date, so a typo'd row is skipped (and logged) rather
than moved. The time is the door time and may lack am/pm ("9:30"), which is
read as evening. Rows with no time ("Friday, December 4th": a closure or
private event) are skipped; nothing is made up for them.

Prices: one amount sets ``price``; two or more ("$10 ADVANCE $15 DOS") set
``price`` to the lowest and ``price_note`` to the range. "FREE" is free.

This is outside the Westside box, so REGION opts it into the "beyond" tab.
"""
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event


# Held dates with no lineup yet ("Details coming soon...", "TBA").
_PLACEHOLDER_RE = re.compile(r'\b(coming soon|tba|tbd|to be announced)\b', re.IGNORECASE)

class PermanentRecordsRoadhouseScraper(BaseScraper):
    """Scraper for Permanent Records Roadhouse's show table."""

    REGION = 'beyond'

    BASE_URL = 'http://roadhouse.permanentrecordsla.com/'
    LISTING_URL = 'http://roadhouse.permanentrecordsla.com/'

    VENUE_NAME = 'Permanent Records Roadhouse'
    VENUE_ADDRESS = '2911 Cypress Ave, Los Angeles, CA 90065'
    VENUE_LAT = 34.0965212
    VENUE_LNG = -118.2298647

    _AMOUNT_RE = re.compile(r'\$\s*(\d+(?:\.\d{1,2})?)')

    def __init__(self):
        super().__init__('Permanent Records Roadhouse')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Permanent Records Roadhouse...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Roadhouse page")
            return events

        rows = [tr for tr in self.parse_html(html).find_all('tr') if len(tr.find_all('td', recursive=False)) >= 3]
        self.log(f"Found {len(rows)} listed row(s)")

        now = la_now()
        seen = set()
        for row in rows:
            try:
                event = self._parse_row(row, now)
            except Exception as e:  # one malformed row must not lose the rest
                self.log(f"  - skipping a row: {e}")
                continue
            if not event:
                continue
            key = (event.title.lower(), event.event_date)
            if key in seen:
                continue
            seen.add(key)
            events.append(event)
            self.log(f"  ✓ {event.event_date:%Y-%m-%d %H:%M} {event.title}")

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _parse_row(self, row, now: datetime) -> Optional[Event]:
        image_td, info_td, price_td = row.find_all('td', recursive=False)[:3]

        date_el = info_td.find('i')
        date_text = self.clean_text(date_el.get_text(' ')) if date_el else ''
        if not date_text:
            return None
        day = parse_yearless_date(date_text)
        if not day:
            self.log(f"  - skipping row '{date_text}': date not usable (past, too far ahead or weekday mismatch)")
            return None

        time_text = date_text.split(' - ', 1)[1] if ' - ' in date_text else ''
        parsed = parse_time_range(time_text, default_pm=True)
        if not parsed:
            self.log(f"  - skipping row '{date_text}': no time listed")
            return None
        when = datetime.combine(day, parsed[0])
        if when < now:
            return None

        date_el.extract()
        for br in info_td.find_all('br'):
            br.replace_with('\n')
        lines = [self.clean_text(line) for line in info_td.get_text().split('\n')]
        lines = [line for line in lines if line]
        if not lines:
            return None
        title = lines[0]
        if _PLACEHOLDER_RE.search(title):
            self.log(f"  - skipping '{title}' on {day}: no lineup yet")
            return None
        description = []
        if len(lines) > 1:
            description.append(f"With {', '.join(lines[1:])}")
        description.append(f"Doors {when.strftime('%I:%M %p').lstrip('0')}")

        price, price_note, is_free = self._price(price_td.get_text(' '))
        link = price_td.find('a', href=True)
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
        url = link['href'].strip() if link else f"{self.LISTING_URL}#{when:%Y-%m-%dT%H:%M}-{slug}"

        img = image_td.find('img', src=True)
        lowered = title.lower()
        category = 'Comedy' if 'comedy' in lowered else 'Community' if 'trivia' in lowered else 'Music'

        return self.create_event(
            title=title,
            description='. '.join(description),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=when,
            url=url,
            image_url=self.normalize_url(img['src'], self.BASE_URL) if img else '',
            category=category,
            price=price,
            is_free=is_free,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _price(self, text: str):
        """(price, price_note, is_free) from the price cell's text."""
        amounts = sorted({float(a) for a in self._AMOUNT_RE.findall(text)})
        if amounts:
            note = ''
            if len(amounts) > 1:
                note = f"${amounts[0]:g}–${amounts[-1]:g}"
            return amounts[0], note, False
        if re.search(r'\bfree\b', text, re.I):
            return None, '', True
        return None, '', False
