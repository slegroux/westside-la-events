"""
Scraper for live music in The Georgian Room (The Georgian Hotel, Santa Monica).
Source: https://www.thegeorgian.com/dining/the-georgian-room/

The room's page carries a server-rendered "Happenings" slider of series cards:

    Upcoming: December 2, 2026 / + 8 dates / Adam Chester Live / <blurb>

The card only names the next date, so each series' detail page
(/events/<slug>/) is fetched for its "All upcoming dates" list, which gives
every date with its hours. The slider also carries hotel-wide items (Santa
visits, New Year's Eve, Spaghetti Sunday); only cards whose own copy describes
live music are kept. Detail fetches are capped.
"""
import re
from datetime import datetime
from typing import List, Optional, Tuple

from .base import BaseScraper
from .weekly import la_now, parse_clock
from src.data.models import Event

MONTHS = {
    m: i for i, m in enumerate(
        ['january', 'february', 'march', 'april', 'may', 'june', 'july',
         'august', 'september', 'october', 'november', 'december'], 1)
}

# "Wednesday December 2, 2026 6:00 pm - 9:00 pm" (the hours are optional).
_DATE_RE = re.compile(
    r'(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?'
    r'(?P<month>[A-Z][a-z]+)\s+(?P<day>\d{1,2}),\s*(?P<year>\d{4})'
    r'(?:\s+(?P<start>(?i:\d{1,2}(?::\d{2})?\s*[ap]m))\s*-\s*(?P<end>(?i:\d{1,2}(?::\d{2})?\s*[ap]m)))?'
)

# Whole words only: "husband", "wristband" and "patriotic" are not live music.
_MUSIC_RE = re.compile(
    r'\b(?:live music|vocal(?:s|ists?)?|singers?|pianists?|piano|bands?|trios?|quartets?|jazz|'
    r'musicians?|songwriters?|artist in residence|evenings in the georgian room)\b',
    re.I,
)


class GeorgianRoomScraper(BaseScraper):
    """Scraper for The Georgian Room's live-music residencies."""

    VENUE_NAME = 'The Georgian Room'
    VENUE_ADDRESS = '1415 Ocean Ave, Santa Monica, CA 90401'
    VENUE_LAT = 34.0059488
    VENUE_LNG = -118.4897556

    MAX_DETAIL_FETCHES = 12

    def __init__(self):
        super().__init__('Georgian Room')
        self.base_url = 'https://www.thegeorgian.com'
        self.events_url = f'{self.base_url}/dining/the-georgian-room/'

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        try:
            html = self.fetch_page(self.events_url)
            if not html:
                self.log('Failed to fetch Georgian Room page')
                return []

            cards = self._cards(html)
            music = [c for c in cards if _MUSIC_RE.search(f"{c['title']} {c['description']}")]
            self.log(f"{len(cards)} happenings cards; kept {len(music)} live-music series, "
                     f"dropped: {[c['title'] for c in cards if c not in music]}")
            if not music:
                return []
            if len(music) > self.MAX_DETAIL_FETCHES:
                self.log(f"Capping detail fetches at {self.MAX_DETAIL_FETCHES}; not fetched: "
                         f"{[c['title'] for c in music[self.MAX_DETAIL_FETCHES:]]}")
            music = music[:self.MAX_DETAIL_FETCHES]

            self.prefetch_pages([c['url'] for c in music])
            now = la_now()
            events, seen = [], set()
            for card in music:
                detail = self.fetch_page(card['url'])
                try:
                    dates = self._detail_dates(detail) if detail else []
                except Exception as e:
                    self.log(f"Unreadable detail page for '{card['title']}': {e}")
                    dates = []
                if not dates:
                    # Detail page unreachable or unreadable: the card's own next date is still real.
                    dates = [d for d in [card['next']] if d]
                for moment, end in dates:
                    untimed = moment.time() == datetime.min.time()
                    if (moment.date() < now.date() if untimed else moment < now) \
                            or (card['url'], moment) in seen:
                        continue
                    seen.add((card['url'], moment))
                    try:
                        # One URL per set: two sets on a day must not merge.
                        event = self.create_event(
                            title=card['title'],
                            description=card['description'],
                            venue_name=self.VENUE_NAME,
                            address=self.VENUE_ADDRESS,
                            event_date=moment,
                            end_date=end,
                            url=f"{card['url']}#{moment:%Y-%m-%dT%H:%M}",
                            image_url=card['image'],
                            category='Music',
                            latitude=self.VENUE_LAT,
                            longitude=self.VENUE_LNG,
                        )
                    except Exception as e:
                        self.log(f"Skipping '{card['title']}' on {moment:%Y-%m-%d}: {e}")
                        continue
                    if event:
                        events.append(event)
            events.sort(key=lambda e: e.event_date)
            self.log(f'Successfully scraped {len(events)} events')
            return events
        except Exception as e:
            self.log(f'Error during scrape: {e}')
            return []

    def _cards(self, html: str) -> List[dict]:
        soup = self.parse_html(html)
        cards, seen = [], set()
        for link in soup.select('a[href^="/events/"]'):
            try:
                card = self._card(link, seen)
            except Exception as e:
                self.log(f'Skipping unreadable happenings card: {e}')
                continue
            if card:
                cards.append(card)
        return cards

    def _card(self, link, seen: set) -> Optional[dict]:
        href = link['href'].split('#')[0]
        title_tag = link.find('h3')
        if href.rstrip('/') == '/events' or not title_tag or href in seen:
            return None
        seen.add(href)
        paragraphs = [self.clean_text(p.get_text(' ', strip=True)) for p in link.find_all('p')]
        label = paragraphs[0] if paragraphs else ''
        blurb = paragraphs[-1] if len(paragraphs) > 1 else ''
        image = link.find_previous('img', attrs={'uk-img': True})
        src = (image.get('src') if image else '') or ''
        return {
            'url': self.normalize_url(href, self.base_url),
            'title': self.clean_text(title_tag.get_text(' ', strip=True)),
            'description': blurb,
            'next': self._parse_date(label),
            'image': ('https:' + src) if src.startswith('//') else src,
        }

    def _detail_dates(self, html: str) -> List[Tuple[datetime, Optional[datetime]]]:
        """Dates from a series page's 'All upcoming dates' list."""
        soup = self.parse_html(html)
        marker = soup.find(string=re.compile(r'All upcoming dates:', re.I))
        container = marker.find_parent('li') if marker else None
        if not container:
            # A one-off page has no list, just its date and hours under "Event Info".
            info = soup.find(string=re.compile(r'Event Info', re.I))
            block = info.find_parent().find_next_sibling() if info else None
            parsed = self._parse_date(' '.join(block.get_text(' ', strip=True).split())) if block else None
            return [parsed] if parsed else []
        dates = []
        for item in container.find_all('li'):
            parsed = self._parse_date(item.get_text(' ', strip=True))
            if parsed:
                dates.append(parsed)
        return dates

    @staticmethod
    def _parse_date(text: str) -> Optional[Tuple[datetime, Optional[datetime]]]:
        """(start, end) from 'December 2, 2026' or 'Wednesday December 2, 2026 6:00 pm - 9:00 pm'.

        A date with no hours is returned at midnight, which the cards show as
        "time not stated".
        """
        match = month = None
        for candidate in _DATE_RE.finditer(text or ''):
            month = MONTHS.get(candidate.group('month').lower())
            if month:
                match = candidate
                break
        if not match:
            return None
        try:
            day = datetime(int(match.group('year')), month, int(match.group('day')))
        except ValueError:
            return None
        start = parse_clock(match.group('start')) if match.group('start') else None
        if not start:
            return day, None
        end = parse_clock(match.group('end'))
        moment = day.replace(hour=start[0], minute=start[1])
        finish = day.replace(hour=end[0], minute=end[1]) if end else None
        return moment, finish if finish and finish > moment else None
