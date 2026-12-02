"""
Scraper for 1720 (Arts District, downtown LA music venue).
Source: https://1720.la/

The home page lists upcoming shows as Rockhouse Partners cards
(``div.rhpSingleEvent``): image, a year-less date ("Fri, Dec 04"), a title, an
optional sub-header (support acts), an age line and a clock time. The venue
prints the door time there (the show pages say "9PM Door"), so that is the
stored start time and the description says so. Because the card already has
date and time, no detail pages are fetched. Year-less dates go through
``yearless.py``.

The CTA span carries the show's status as a class (``on-sale``, ``sold-out``,
``free``, ``canceled`` ...): cancelled shows are dropped, sold-out ones are
flagged and free ones marked free.

This is outside the Westside box, so REGION opts it into the "beyond" tab.
"""
from datetime import datetime
from typing import List

from .base import BaseScraper
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event


class Rockhouse1720Scraper(BaseScraper):
    """Scraper for 1720's upcoming shows."""

    REGION = 'beyond'

    BASE_URL = 'https://1720.la'
    LISTING_URL = 'https://1720.la/'

    VENUE_NAME = '1720'
    VENUE_ADDRESS = '1720 E 16th St, Los Angeles, CA 90021'
    VENUE_LAT = 34.0230272
    VENUE_LNG = -118.2416767

    def __init__(self):
        super().__init__('1720')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of 1720...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the 1720 page")
            return events

        cards = self.parse_html(html).select('div.rhpSingleEvent')
        self.log(f"Found {len(cards)} listed show(s)")

        now = la_now()
        seen = set()
        for card in cards:
            title_el = card.select_one('.rhp-event__title--grid') or card.select_one('#eventTitle')
            title = self.clean_text(title_el.get_text(' ')) if title_el else ''
            link = card.select_one('a.url[href]')
            if not title or not link:
                continue
            url = self.normalize_url(link['href'], self.BASE_URL)
            if url in seen:
                continue

            statuses = {c.lower() for el in card.select('.rhp-event-cta') for c in el.get('class', [])}
            if statuses & {'canceled', 'cancelled'}:
                self.log(f"  - skipping '{title}': cancelled")
                continue

            date_el = card.select_one('.singleEventDate')
            day = parse_yearless_date(date_el.get_text(' ') if date_el else '')
            if not day:
                self.log(f"  - skipping '{title}': no usable date")
                continue

            time_el = card.select_one('.eventDoorStartDate span')
            time_text = self.clean_text(time_el.get_text(' ')) if time_el else ''
            parsed = parse_time_range(time_text, default_pm=False)
            if not parsed:
                self.log(f"  - skipping '{title}': no time")
                continue
            when = datetime.combine(day, parsed[0])
            if when < now:
                continue
            seen.add(url)

            parts = []
            sub = card.select_one('.eventSubHeader')
            if sub and self.clean_text(sub.get_text(' ')):
                parts.append(self.clean_text(sub.get_text(' ')))
            parts.append(f"Doors {time_text}")
            age = card.select_one('.eventAgeRestriction')
            if age and self.clean_text(age.get_text(' ')):
                parts.append(self.clean_text(age.get_text(' ')))

            img = card.select_one('.rhp-events-event-image img')
            sold_out = 'sold-out' in statuses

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
                is_free='free' in statuses,
                price_note='Sold out' if sold_out else '',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)
                self.log(f"  ✓ {when:%Y-%m-%d %H:%M} {title}")

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events
