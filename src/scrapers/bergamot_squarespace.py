"""
Scrapers for Bergamot Station galleries whose sites are Squarespace pages
(no events collection, so the shows are text blocks in the page HTML).

- Richard Heller Gallery (B5a): one /exhibitions page, "Current" / "Upcoming" /
  "Past" sections, each show a heading plus a "Month D - Month D, YYYY" line.
- Craig Krull Gallery (B3): one listing page per phase (current / next /
  future), then one page per show carrying the opening reception and artist
  talk ("Opening Reception | November 07, 4 - 6 PM").

A show is stored as a date range (event_date = opening day, end_date =
closing day). The date text omits the start year at Craig Krull, so the year
is derived only from the explicit end date. A reception or talk becomes its
own dated event only when the page states both a date and a time.
"""
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional, Tuple

from .base import BaseScraper
from src.data.models import Event

BERGAMOT_ADDRESS = '2525 Michigan Ave, Santa Monica, CA 90404'
BERGAMOT_LAT = 34.0283043
BERGAMOT_LNG = -118.4676682

_DASH = r'(?:[-\u2013\u2014]|to|through)'
_RANGE_RE = re.compile(
    r'(?P<m1>[A-Za-z]{3,9})\.?\s+(?P<d1>\d{1,2})(?:,?\s*(?P<y1>\d{4}))?\s*' + _DASH +
    r'\s*(?:(?P<m2>[A-Za-z]{3,9})\.?\s+)?(?P<d2>\d{1,2}),?\s*(?P<y2>\d{4})'
)
_LABELLED_RE = re.compile(
    r'(?P<label>Opening Reception|Closing Reception|Artist Reception|Artist Talk|'
    r'Gallery Talk|Artist Conversation)\s*[|:\-\u2013\u2014]*\s*'
    r'(?:[A-Za-z]+day,?\s*)?(?P<month>[A-Za-z]{3,9})\.?\s+(?P<day>\d{1,2})'
    r'(?:,?\s*(?P<year>\d{4}))?\s*[,|]?\s*(?P<time>\d[\d:\s\u2013\u2014\-.]{0,14}?[ap]\.?m\.?)',
    re.IGNORECASE,
)
_TIME_RANGE_RE = re.compile(
    r'(?P<h1>\d{1,2})(?::(?P<n1>\d{2}))?\s*(?P<a1>[ap])?\.?m?\.?\s*[-\u2013\u2014]\s*'
    r'(?P<h2>\d{1,2})(?::(?P<n2>\d{2}))?\s*(?P<a2>[ap])\.?m\.?', re.IGNORECASE)
_TIME_SINGLE_RE = re.compile(
    r'(?P<h1>\d{1,2})(?::(?P<n1>\d{2}))?\s*(?P<a1>[ap])\.?m\.?', re.IGNORECASE)


def _month_number(name: str) -> Optional[int]:
    for fmt in ('%B', '%b'):
        try:
            return datetime.strptime(name.rstrip('.'), fmt).month
        except ValueError:
            continue
    return None


def parse_date_range(text: str) -> Optional[Tuple[date, date]]:
    """Parse "October 31 - December 12, 2026" into (start, end).

    The end date must carry a year (it is never guessed). A start date without
    its own year takes the end's year, rolled back one year when the start
    month falls after the end's ("November 07 - January 09, 2027").
    """
    m = _RANGE_RE.search(re.sub(r'\s+', ' ', text or ''))
    if not m:
        return None
    m1 = _month_number(m.group('m1'))
    m2 = _month_number(m.group('m2') or m.group('m1'))
    if not m1 or not m2:
        return None
    try:
        end = date(int(m.group('y2')), m2, int(m.group('d2')))
        if m.group('y1'):
            start = date(int(m.group('y1')), m1, int(m.group('d1')))
        else:
            year = end.year if m1 <= m2 else end.year - 1
            start = date(year, m1, int(m.group('d1')))
    except ValueError:
        return None
    return (start, end) if start <= end else None


def _clock(hour: int, minute: int, ampm: str) -> time:
    hour = hour % 12 + (12 if ampm.lower() == 'p' else 0)
    return time(hour, minute)


def parse_time_span(text: str) -> Optional[Tuple[time, Optional[time]]]:
    """Parse "4 - 6 PM", "3:30 PM" or "11 - 1 PM" into (start, end-or-None).

    A start with no meridiem takes the end's, unless that would put it after
    the end ("11 - 1 PM" is 11 AM to 1 PM).
    """
    m = _TIME_RANGE_RE.search(text)
    if m:
        try:
            end = _clock(int(m.group('h2')), int(m.group('n2') or 0), m.group('a2'))
            a1 = m.group('a1') or m.group('a2')
            start = _clock(int(m.group('h1')), int(m.group('n1') or 0), a1)
            if not m.group('a1') and start > end:
                start = _clock(int(m.group('h1')), int(m.group('n1') or 0), 'a')
        except ValueError:
            return None
        return start, end
    m = _TIME_SINGLE_RE.search(text)
    if m:
        try:
            return _clock(int(m.group('h1')), int(m.group('n1') or 0), m.group('a1')), None
        except ValueError:
            return None
    return None


def _slug(text: str) -> str:
    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', plain.lower()).strip('-')


class BergamotSquarespaceGallery(BaseScraper):
    """Shared helpers for a Bergamot gallery on a Squarespace page."""

    SOURCE_NAME = ''
    VENUE_NAME = ''
    BASE_URL = ''

    def __init__(self):
        super().__init__(self.SOURCE_NAME)

    @staticmethod
    def _today() -> datetime:
        return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    @staticmethod
    def _title_from_parts(parts: List[str]) -> str:
        """Join heading lines ("Artist", "Show") as "Artist: Show"."""
        title = ''
        for part in parts:
            if not title:
                title = part
            elif title.endswith(':'):
                title = f'{title} {part}'
            else:
                title = f'{title}: {part}'
        return title

    def _image(self, img) -> str:
        src = (img.get('data-src') or img.get('src') or '') if img else ''
        return self.normalize_url(src, self.BASE_URL) if src else ''

    def _show_event(self, title: str, start: date, end: date, url: str,
                    image_url: str, description: str = '') -> Optional[Event]:
        """One exhibition as a date range; None when it has already closed."""
        if end < self._today().date():
            return None
        if not description:
            description = (f'Exhibition at {self.VENUE_NAME}, on view '
                           f'{start.strftime("%B")} {start.day} to '
                           f'{end.strftime("%B")} {end.day}, {end.year}.')
        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=BERGAMOT_ADDRESS,
            latitude=BERGAMOT_LAT,
            longitude=BERGAMOT_LNG,
            event_date=datetime.combine(start, time(0, 0)),
            end_date=datetime.combine(end, time(0, 0)),
            url=url,
            image_url=image_url,
            category='Art',
            is_free=True,
            price_note='Free admission',
        )


class RichardHellerGalleryScraper(BergamotSquarespaceGallery):
    """Richard Heller Gallery (Bergamot Station B5a), /exhibitions page."""

    SOURCE_NAME = 'Richard Heller Gallery'
    VENUE_NAME = 'Richard Heller Gallery (Bergamot Station B5a)'
    BASE_URL = 'https://www.richardhellergallery.com'
    EVENTS_URL = 'https://www.richardhellergallery.com/exhibitions'

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log('Failed to fetch exhibitions page')
            return []
        soup = self.parse_html(html)

        # Document order per show: text block, "See more" link (current shows
        # only), image. Section labels ("Current/Upcoming/Past Exhibitions")
        # sit in the first text block of each section.
        shows: List[Dict] = []
        section = None
        for el in soup.select('.sqs-html-content, a.sqs-block-button-element, '
                              '.sqs-block-image img'):
            if el.name == 'a':
                if shows and not shows[-1]['link'] and section != 'past':
                    shows[-1]['link'] = el.get('href')
                continue
            if el.name == 'img':
                if shows and not shows[-1]['img'] and section != 'past':
                    shows[-1]['img'] = el
                continue
            label = next((p.get_text(strip=True).lower() for p in el.find_all('p')
                          if re.match(r'(current|upcoming|past) exhibitions?$',
                                      p.get_text(strip=True), re.I)), '')
            if label:
                section = label.split()[0]
            if section not in ('current', 'upcoming'):
                continue
            heading = el.find(['h1', 'h2', 'h3', 'h4'])
            if not heading:
                continue
            span = next((parse_date_range(p.get_text(' ', strip=True))
                         for p in el.find_all('p')
                         if parse_date_range(p.get_text(' ', strip=True))), None)
            title = self._title_from_parts(list(heading.stripped_strings))
            if not span:
                self.log(f'No dated range for show, skipping: {title}')
                continue
            shows.append({'title': title, 'span': span, 'link': None, 'img': None})

        events = []
        seen_urls = set()
        for show in shows:
            if show['link']:
                url = self.normalize_url(show['link'], self.BASE_URL)
            else:
                # Upcoming shows have no page yet: fragment keeps URLs unique.
                url = f'{self.EVENTS_URL}#{_slug(show["title"])}'
            if url in seen_urls:
                continue
            seen_urls.add(url)
            event = self._show_event(show['title'], show['span'][0], show['span'][1],
                                     url, self._image(show['img']))
            if event:
                events.append(event)
        self.log(f'Successfully scraped {len(events)} exhibitions')
        return events


class CraigKrullGalleryScraper(BergamotSquarespaceGallery):
    """Craig Krull Gallery (Bergamot Station B3): listings plus show pages."""

    SOURCE_NAME = 'Craig Krull Gallery'
    VENUE_NAME = 'Craig Krull Gallery (Bergamot Station B3)'
    BASE_URL = 'https://www.craigkrullgallery.com'
    EVENTS_URL = 'https://www.craigkrullgallery.com/current-exhibitions'
    LISTING_URLS = [
        'https://www.craigkrullgallery.com/current-exhibitions',
        'https://www.craigkrullgallery.com/next-exhibitions',
        'https://www.craigkrullgallery.com/future-exhibitions',
    ]
    MAX_DETAIL_FETCHES = 8   # show pages read for receptions/talks and bio

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        self.prefetch_pages(self.LISTING_URLS)
        shows = []
        for page_url in self.LISTING_URLS:
            html = self.fetch_page(page_url)
            if not html:
                self.log(f'Failed to fetch {page_url}')
                continue
            for show in self._parse_listing(self.parse_html(html)):
                show['page'] = page_url
                shows.append(show)

        shows = [s for s in shows if s['span'][1] >= self._today().date()]
        detail_urls = [s['url'] for s in shows if s['url']][:self.MAX_DETAIL_FETCHES]
        if detail_urls:
            self.prefetch_pages(detail_urls)

        events = []
        seen_urls = set()
        gatherings: Dict[Tuple, Dict] = {}
        for show in shows:
            url = show['url'] or f'{show["page"]}#{_slug(show["title"])}'
            if url in seen_urls:
                continue
            seen_urls.add(url)
            detail = None
            if show['url'] and show['url'] in detail_urls:
                html = self.fetch_page(show['url'])
                detail = self.parse_html(html) if html else None
            description = self._bio(detail) if detail else ''
            event = self._show_event(show['title'], show['span'][0], show['span'][1],
                                     url, show['image'], description)
            if event:
                events.append(event)
            if detail:
                self._collect_gatherings(detail, show, url, gatherings)

        events.extend(e for e in (self._gathering_event(g) for g in gatherings.values()) if e)
        self.log(f'Successfully scraped {len(events)} events')
        return events

    def _parse_listing(self, soup) -> List[Dict]:
        """Shows in document order: image link, image, then the text block."""
        shows = []
        link = img = None
        for el in soup.select('a.sqs-block-image-link, .sqs-block-image img, .sqs-html-content'):
            if el.name == 'a':
                link = el.get('href')
            elif el.name == 'img':
                img = el
            else:
                parts = list(el.stripped_strings)
                span = next((parse_date_range(p) for p in reversed(parts)
                             if parse_date_range(p)), None)
                if span:
                    names = [p for p in parts if not parse_date_range(p)]
                    if names:
                        shows.append({
                            'title': self._title_from_parts(names),
                            'short': names[0],
                            'span': span,
                            'url': self.normalize_url(link, self.BASE_URL) if link else '',
                            'image': self._image(img),
                        })
                link = img = None
        return shows

    @staticmethod
    def _bio(detail) -> str:
        """First long text block of a show page, trimmed."""
        for block in detail.select('.sqs-html-content'):
            text = re.sub(r'\s+', ' ', block.get_text(' ', strip=True))
            text = re.sub(r'\s+([\u2019,.;:])', r'\1', text)
            if len(text) > 150 and not _LABELLED_RE.search(text):
                return text if len(text) <= 500 else text[:497].rstrip() + '...'
        return ''

    def _collect_gatherings(self, detail, show: Dict, url: str, gatherings: Dict) -> None:
        """Receptions/talks with an explicit date and time, grouped across shows
        that share them (a gallery opens several shows at one reception)."""
        text = re.sub(r'\s+', ' ', ' | '.join(
            b.get_text(' | ', strip=True) for b in detail.select('.sqs-html-content')))
        start, end = show['span']
        for m in _LABELLED_RE.finditer(text):
            month = _month_number(m.group('month'))
            span = parse_time_span(m.group('time'))
            if not month or not span:
                continue
            try:
                if m.group('year'):
                    day = date(int(m.group('year')), month, int(m.group('day')))
                else:
                    # The page omits the year: take the show's, or the next one
                    # when the gathering falls well before the show opens.
                    day = date(start.year, month, int(m.group('day')))
                    if day < start - timedelta(days=7):
                        day = date(start.year + 1, month, int(m.group('day')))
            except ValueError:
                continue
            if not start - timedelta(days=7) <= day <= end:
                self.log(f"  - {m.group('label')} on {day} is outside the show's "
                         f"{start} to {end} window, skipping: {show['title']}")
                continue
            begins = datetime.combine(day, span[0])
            ends = datetime.combine(day, span[1]) if span[1] else None
            if begins < datetime.now():
                continue
            label = m.group('label').title()
            group = gatherings.setdefault((label, begins, ends), {
                'label': label, 'begins': begins, 'ends': ends, 'shows': [], 'url': url,
                'image': show['image']})
            group['shows'].append(show)

    def _gathering_event(self, group: Dict) -> Optional[Event]:
        shows = group['shows']
        names = shows[0]['title'] if len(shows) == 1 else ', '.join(s['short'] for s in shows)
        return self.create_event(
            title=f'{group["label"]}: {names}',
            description=f'{group["label"]} at {self.VENUE_NAME} for {names}.',
            venue_name=self.VENUE_NAME,
            address=BERGAMOT_ADDRESS,
            latitude=BERGAMOT_LAT,
            longitude=BERGAMOT_LNG,
            event_date=group['begins'],
            end_date=group['ends'],
            url=f'{group["url"]}#{_slug(group["label"])}-{group["begins"].strftime("%Y-%m-%dT%H%M")}',
            image_url=group['image'],
            category='Art',
        )
