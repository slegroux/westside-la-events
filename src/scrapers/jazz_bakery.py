"""
Scraper for Jazz Bakery concerts.
Source: https://www.jazzbakery.org/shows/

The nonprofit presents at The Village Studios (West LA) and usually has one to
three concerts announced. The /shows/ page is plain HTML, one ``div.show`` per
concert with the date, title, venue and ticket/info links. The time and price
only appear on each show's own page ("8:00 pm", "$50 GA"), so those are fetched
(capped). The WordPress REST API answers a plain GET with a ModSecurity 406, so
it is not used. A show whose date is missing is skipped, never guessed.
"""
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now, parse_clock
from src.data.models import Event


class JazzBakeryScraper(BaseScraper):
    """Scraper for the Jazz Bakery's upcoming performances."""

    DEFAULT_VENUE = 'The Village Studios'
    # The Village Studios, 1616 Butler Ave: the site prints the wrong ZIP (90023).
    VILLAGE_ADDRESS = '1616 Butler Ave, Los Angeles, CA 90025'
    VILLAGE_LAT = 34.0451869
    VILLAGE_LNG = -118.4515024

    MAX_SHOWS = 15

    def __init__(self):
        super().__init__('Jazz Bakery')
        self.base_url = 'https://www.jazzbakery.org'
        self.events_url = f'{self.base_url}/shows/'

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        try:
            html = self.fetch_page(self.events_url)
            if not html:
                self.log('Failed to fetch shows page')
                return []

            shows = self.parse_html(html).select('div.show')[:self.MAX_SHOWS]
            if not shows:
                self.log('No upcoming performances listed; no events')
                return []

            cards = []
            for show in shows:
                try:
                    card = self._card(show)
                except Exception as e:
                    self.log(f'Skipping unreadable show card: {e}')
                    continue
                if card:
                    cards.append(card)
            self.prefetch_pages([c['info'] for c in cards if c['info']])

            now = la_now()
            events = []
            for card in cards:
                try:
                    event = self._event(card, now)
                except Exception as e:
                    self.log(f"Skipping '{card['title']}': {e}")
                    continue
                if event:
                    events.append(event)
            self.log(f'Successfully scraped {len(events)} events')
            return events
        except Exception as e:
            self.log(f'Error during scrape: {e}')
            return []

    def _card(self, show) -> Optional[dict]:
        title = show.select_one('.show-title')
        date = show.select_one('.show-date')
        day = self._parse_day(date.get_text(' ', strip=True) if date else '')
        if not title or not day:
            self.log(f"Skipping show without a readable date: {title.get_text(strip=True) if title else '?'}")
            return None
        info = tickets = None
        for link in show.select('.show-ctas a[href]'):
            if link.get_text(strip=True).lower() == 'info':
                info = link['href']
            else:
                tickets = link['href']
        image = show.select_one('.show-image img')
        location = show.select_one('.show-location')
        return {
            'title': self.clean_text(title.get_text(' ', strip=True)),
            'day': day,
            'venue': self.clean_text(location.get_text(' ', strip=True)) if location else '',
            'info': info,
            'tickets': tickets,
            'image': image.get('src', '') if image else '',
        }

    def _event(self, card: dict, now: datetime) -> Optional[Event]:
        detail = self.fetch_page(card['info']) if card['info'] else None
        soup = self.parse_html(detail) if detail else None
        moment, price, description, address = card['day'], None, '', ''
        price_note, is_free = '', False
        if soup:
            time_tag = soup.select_one('.show-time')
            clock = parse_clock(time_tag.get_text(' ', strip=True)) if time_tag else None
            if clock:
                moment = moment.replace(hour=clock[0], minute=clock[1])
            fine = soup.select_one('.show-fineprint')
            price, price_note, is_free = self._price(soup, fine)
            para = soup.select_one('p.wp-block-paragraph')
            description = self.clean_text(para.get_text(' ', strip=True)) if para else ''
            spans = [s.get_text(strip=True) for s in fine.select('span.d-block')] if fine else []
            address = ', '.join(s for s in spans[1:] if s)
        if moment.date() < now.date() or (moment.time() != datetime.min.time() and moment < now):
            return None

        venue = card['venue'] or self.DEFAULT_VENUE
        at_village = venue.lower().startswith('the village studios') or address.startswith('1616 Butler')
        return self.create_event(
            title=card['title'],
            description=description,
            venue_name=venue,
            address=self.VILLAGE_ADDRESS if at_village else address,
            event_date=moment,
            url=card['info'] or card['tickets'] or self.events_url,
            image_url=card['image'],
            category='Music',
            price=price,
            price_note=price_note,
            is_free=is_free,
            latitude=self.VILLAGE_LAT if at_village else None,
            longitude=self.VILLAGE_LNG if at_village else None,
        )

    @staticmethod
    def _price(soup, fine) -> tuple:
        """(price, price_note, is_free) from the bold lines of the show page.

        The price is its own bold line ("$50 GA"); the other bold lines are
        labels, and the fine print also says "Free parking", so only bold lines
        count. A GA/general amount is preferred over a student or member price.
        """
        bold = [b.get_text(' ', strip=True) for b in fine.find_all('strong')] if fine else []
        buttons = [a.get_text(' ', strip=True) for a in soup.select('a.button')]
        if any(re.search(r'sold\s*out', t, re.I) for t in bold + buttons):
            return None, 'Sold out', False
        general = [m for t in bold for m in [re.search(
            r'\$\s*(\d+(?:\.\d{2})?)\s*(?:GA|general)\b', t, re.I)] if m]
        amounts = [m for t in bold for m in [re.search(r'\$\s*(\d+(?:\.\d{2})?)', t)] if m]
        if amounts:
            return float((general or amounts)[0].group(1)), '', False
        if any(re.match(r'\W*(?:admission\W+)?free\b', t, re.I) for t in bold):
            return None, '', True
        return None, '', False

    @staticmethod
    def _parse_day(text: str) -> Optional[datetime]:
        """'January 16, 2027' -> midnight of that day (the time comes from the show page)."""
        try:
            return datetime.strptime(' '.join(text.split()), '%B %d, %Y')
        except ValueError:
            return None
