"""
Scraper for the Teragram Ballroom (downtown LA music venue).
Source: https://teragramballroom.com/

The home page is a WordPress site with the TicketWeb plugin. Each show is a
``div.tw-section`` holding the name, "w/ ..." support acts, a year-less date
("Fri, December 4"), a "Doors: 7:00pm" time, an age line and a ticket button
(which reads "sold out" when it is). Only the doors time is printed, so it is
the stored start time and the description says so. Year-less dates go through
``yearless.py``.

This is outside the Westside box, so REGION opts it into the "beyond" tab.
"""
import re
from datetime import datetime
from typing import List

from .base import BaseScraper
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event


class TeragramBallroomScraper(BaseScraper):
    """Scraper for the Teragram Ballroom's upcoming shows."""

    REGION = 'beyond'

    BASE_URL = 'https://teragramballroom.com'
    LISTING_URL = 'https://teragramballroom.com/'

    VENUE_NAME = 'Teragram Ballroom'
    VENUE_ADDRESS = '1234 W 7th St, Los Angeles, CA 90017'
    VENUE_LAT = 34.0516899
    VENUE_LNG = -118.2671329

    def __init__(self):
        super().__init__('Teragram Ballroom')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of the Teragram Ballroom...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Teragram Ballroom page")
            return events

        sections = self.parse_html(html).select('div.tw-section')
        self.log(f"Found {len(sections)} listed show(s)")

        now = la_now()
        seen = set()
        for section in sections:
            name_el = section.select_one('.tw-name')
            title = self.clean_text(name_el.get_text(' ')) if name_el else ''
            if not title:
                continue

            date_el = section.select_one('.tw-event-date')
            day = parse_yearless_date(date_el.get_text(' ') if date_el else '')
            if not day:
                self.log(f"  - skipping '{title}': no usable date")
                continue

            time_el = section.select_one('.tw-event-time')
            parsed = parse_time_range(time_el.get_text(' ') if time_el else '', default_pm=False)
            if not parsed:
                self.log(f"  - skipping '{title}': no doors time")
                continue
            when = datetime.combine(day, parsed[0])
            if when < now:
                continue

            info = section.select_one('a.tw-more-info-btn[href]')
            url = info['href'].strip() if info else ''
            if not url:
                self.log(f"  - skipping '{title}': no event page link")
                continue
            if url in seen:
                continue
            seen.add(url)

            parts = []
            attractions = section.select_one('.tw-attractions')
            if attractions and self.clean_text(attractions.get_text(' ')):
                parts.append(re.sub(r'\s+,', ',', self.clean_text(attractions.get_text(' '))))
            parts.append(f"Doors {time_el.get_text(' ').strip()}")
            age = section.select_one('.tw-age-restriction')
            if age and self.clean_text(age.get_text(' ')):
                parts.append(self.clean_text(age.get_text(' ')))

            buy = section.select_one('a.tw-buy-tix-btn')
            sold_out = bool(buy and 'sold out' in buy.get_text(' ').lower())
            img = section.select_one('.tw-image img')

            event = self.create_event(
                title=title,
                description='. '.join(parts),
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=when,
                url=url,
                image_url=img['src'] if img and img.get('src') else '',
                category='Music',
                price=None,
                price_note='Sold out' if sold_out else '',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)
                self.log(f"  ✓ {when:%Y-%m-%d %H:%M} {title}")

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events
