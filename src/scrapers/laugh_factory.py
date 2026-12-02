"""
Scraper for the Laugh Factory Hollywood (8001 Sunset Blvd).
Source: https://www.laughfactory.com/clubs/hollywood/shows

Next.js server-rendered HTML, 18 shows per page, paged with ``?page=N`` (about
nine days a page). Each ``article`` holds a ``<time datetime="...Z">`` (UTC),
the show title (with the time repeated at its end), a description and an
Eventbrite link. At most MAX_PAGES pages are read.

The club sits north of the Westside box (lat 34.09), so it is a 'beyond' source.
"""
import re
from datetime import datetime
from typing import List
from urllib.parse import parse_qs, urlparse

from .base import LA_TZ
from .comedy_clubs import ComedyClubScraper
from src.data.models import Event


class LaughFactoryScraper(ComedyClubScraper):
    """Scraper for the Laugh Factory Hollywood shows pages."""

    REGION = 'beyond'

    VENUE_NAME = 'Laugh Factory Hollywood'
    VENUE_ADDRESS = '8001 Sunset Blvd, Los Angeles, CA 90046'
    VENUE_LAT = 34.0979
    VENUE_LNG = -118.3612

    BASE_URL = 'https://www.laughfactory.com'
    LISTING_URL = 'https://www.laughfactory.com/clubs/hollywood/shows'
    MAX_PAGES = 4

    # The site repeats the time at the end of the title: "Monday All-Star Comedy 8:00PM".
    _TRAILING_TIME_RE = re.compile(r'\s*\b\d{1,2}(?::\d{2})?\s*[AP]M\s*$', re.I)

    def __init__(self):
        super().__init__('Laugh Factory Hollywood')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Laugh Factory Hollywood...")
        events: List[Event] = []
        seen = set()
        now = datetime.now()
        for page in range(1, self.MAX_PAGES + 1):
            url = self.LISTING_URL if page == 1 else f'{self.LISTING_URL}?page={page}'
            html = self.fetch_page(url)
            if not html:
                self.log(f"No page {page}; stopping")
                break
            cards = self.parse_html(html).select('article[class*="card"]')
            if not any(c.find('time') for c in cards):
                break
            for card in cards:
                event = self._parse_card(card)
                if not event or event.event_date < now or event.url in seen:
                    continue
                seen.add(event.url)
                events.append(event)

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _parse_card(self, card):
        stamp = card.find('time')
        heading = card.select_one('h3')
        link = next((a['href'] for a in card.find_all('a', href=True)
                     if '/clubs/hollywood/shows/' in a['href']), '')
        if not (stamp and stamp.get('datetime') and heading and link):
            return None
        try:
            utc = datetime.fromisoformat(stamp['datetime'].replace('Z', '+00:00'))
        except ValueError:
            return None
        start = utc.astimezone(LA_TZ).replace(tzinfo=None) if utc.tzinfo else None
        title = self._TRAILING_TIME_RE.sub('', self.clean_text(heading.get_text(' ', strip=True)))
        if not (start and title):
            return None
        desc = card.select_one('p')
        return self.make_show(
            title=title,
            start=start,
            url=self.normalize_url(link, self.BASE_URL),
            description=self.clean_text(desc.get_text(' ', strip=True)) if desc else '',
            image_url=self._image(card),
        )

    @staticmethod
    def _image(card) -> str:
        """The Eventbrite image behind the site's /_next/image proxy URL."""
        img = card.find('img', src=True)
        if not img:
            return ''
        values = parse_qs(urlparse(img['src']).query).get('url', [])
        return values[0] if values and values[0].startswith('https://') else ''
