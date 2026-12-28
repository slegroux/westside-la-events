"""
Scraper for the Long Beach Museum of Art (LBMA).
Source: https://www.lbma.org/events/

The site is a Craft CMS build. The events page is server-rendered: each event
is a card (``<a href=".../events/<slug>">``) with a campus tag ("LBMA Ocean" or
"LBMA Downtown"), a date line such as "December 6, 2026  at 11:00 am" and an
``<h3>`` title. The page lists the current month's events only.

Each event's detail page gives a description and a price ("FREE" or an amount),
so every card is followed to its page, capped by MAX_DETAIL_FETCHES and a time
budget. A card whose detail page can't be fetched is still listed, without
description or price.

The two campuses are different addresses, so the tag decides the venue. Long
Beach is outside the Westside, so events go to the "beyond" region.
"""
import re
import time
from datetime import datetime
from typing import Dict, List, Optional

from .base import BaseScraper
from .weekly import la_now
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://www.lbma.org/exhibitions',),
    card='main a[href*="/exhibitions/"]', title='h2', date='p',
    venue=('Long Beach Museum of Art', '2300 E Ocean Blvd, Long Beach, CA 90803', 33.7632, -118.1647),
))
class LBMAScraper(BaseScraper):
    """Scraper for Long Beach Museum of Art events."""

    REGION = 'beyond'

    BASE_URL = 'https://www.lbma.org'
    EVENTS_URL = 'https://www.lbma.org/events/'

    # campus tag -> (venue name, address, lat, lng)
    CAMPUSES = {
        'ocean': ('LBMA Ocean', '2300 E Ocean Blvd, Long Beach, CA 90803',
                  33.7634798, -118.1647816),
        'downtown': ('LBMA Downtown', '356 E 3rd St, Long Beach, CA 90802',
                     33.770416, -118.1880747),
    }
    DEFAULT_CAMPUS = 'ocean'

    MAX_DETAIL_FETCHES = 25
    SCRAPE_BUDGET_SECONDS = 80

    # "December 6, 2026  at 11:00 am" (the time is optional).
    _DATE_RE = re.compile(
        r'([A-Z][a-z]+ \d{1,2}, \d{4})(?:\s*(?:at|@)\s*(\d{1,2}(?::\d{2})?\s*[ap]m))?', re.I)
    _PRICE_RE = re.compile(r'(\d+(?:\.\d{1,2})?)')

    def __init__(self):
        super().__init__('Long Beach Museum of Art')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Long Beach Museum of Art...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the LBMA events page")
            return []

        cards = self._cards(self.parse_html(html))
        if not cards:
            self.log("No event cards found; returning no events")
            return []

        now = la_now()
        deadline = time.monotonic() + self.SCRAPE_BUDGET_SECONDS
        events: List[Event] = []
        seen = set()
        fetches = 0
        for card in cards:
            if card['start'] < now.replace(hour=0, minute=0, second=0, microsecond=0):
                continue
            if card['url'] in seen:
                continue
            seen.add(card['url'])

            detail: Dict[str, str] = {}
            if fetches < self.MAX_DETAIL_FETCHES and time.monotonic() < deadline:
                fetches += 1
                detail = self._detail(card['url'])
            try:
                event = self._to_event(card, detail)
            except Exception as e:
                self.log(f"  x error building '{card['title']}': {e}")
                continue
            if event:
                events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s) from {len(cards)} card(s)")
        return events

    # ----------------------------------------------------------------- parsing

    def _cards(self, soup) -> List[Dict]:
        cards = []
        for link in soup.select('main a[href*="/events/"]'):
            title_el = link.find('h3')
            if not title_el:
                continue
            title = self.clean_text(title_el.get_text(' ', strip=True))
            line = self.clean_text(' '.join(
                p.get_text(' ', strip=True) for p in link.find_all('p')))
            start = self._parse_start(line)
            if not title or not start:
                self.log(f"  - skipping undated card '{title}' ({line!r})")
                continue
            tag = link.select_one('.tag')
            img = link.find('img')
            image = (img.get('data-src') or img.get('src') or '') if img else ''
            if image.startswith('//'):
                image = 'https:' + image
            cards.append({
                'title': title,
                'start': start,
                'campus': self.clean_text(tag.get_text(' ', strip=True)).lower() if tag else '',
                'url': self.normalize_url(link.get('href', ''), self.EVENTS_URL),
                'image': self.normalize_url(image, self.EVENTS_URL) if image else '',
            })
        return cards

    def _parse_start(self, text: str) -> Optional[datetime]:
        m = self._DATE_RE.search(text)
        if not m:
            return None
        stamp = m.group(1)
        if m.group(2):
            stamp += ' ' + re.sub(r'\s+', '', m.group(2)).upper()
            fmt = '%B %d, %Y %I:%M%p' if ':' in m.group(2) else '%B %d, %Y %I%p'
        else:
            fmt = '%B %d, %Y'
        try:
            return datetime.strptime(stamp, fmt)
        except ValueError:
            return None

    def _detail(self, url: str) -> Dict[str, str]:
        html = self.fetch_page(url)
        if not html:
            return {}
        soup = self.parse_html(html)
        intro = soup.select_one('main .introduction')
        price = soup.select_one('main span.header-regular-4')
        return {
            'description': self.clean_text(intro.get_text(' ', strip=True)) if intro else '',
            'price': self.clean_text(price.get_text(' ', strip=True)) if price else '',
        }

    def _to_event(self, card: Dict, detail: Dict[str, str]) -> Optional[Event]:
        campus = next((v for k, v in self.CAMPUSES.items() if k in card['campus']),
                      self.CAMPUSES[self.DEFAULT_CAMPUS])
        venue_name, address, lat, lng = campus

        price, is_free, note = None, False, ''
        text = detail.get('price', '')
        if text.lower() == 'free':
            is_free, note = True, 'Free'
        elif text.lower() in ('sold out', 'sold-out'):
            note = 'Sold out'
        elif text and self._PRICE_RE.search(text):
            price, note = float(self._PRICE_RE.search(text).group(1)), text

        return self.create_event(
            title=card['title'],
            description=detail.get('description', ''),
            venue_name=venue_name,
            address=address,
            event_date=card['start'],
            url=card['url'],
            image_url=card['image'],
            price=price,
            is_free=is_free,
            price_note=note,
            latitude=lat,
            longitude=lng,
        )
