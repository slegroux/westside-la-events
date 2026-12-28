"""
Museums and art spaces for media art, sound art and experimental music, all
outside the Westside box (`REGION = 'beyond'`):

  DatalandScraper               dataland.art            museum of AI arts (DTLA)
  MarcianoArtFoundationScraper  marcianoartfoundation.org  (Mid-Wilshire)
  TheBrickScraper               the-brick.org           formerly LAXART (Western Ave)
  HumanResourcesScraper         h-r.la                  performance and sound (Chinatown)
  CoaxialArtsScraper            pools.events            sound/video/performance (DTLA)
  FulcrumArtsScraper            fulcrumarts.org         art + science, sound (Pasadena)
  MusicheadGalleryScraper       musichead.com           music photography (Hollywood)

Each site is different, but all follow the gallery model of artlogic.py: a show
is one event from its opening to its closing date, kept while it is on view; a
talk, concert or reception is its own event. Nothing undated is listed and no
time is guessed.
"""
import json
import re
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from .artlogic import _MONTH_RE, _MONTHS, parse_date_range
from .base import BaseScraper, normalize_event_datetime
from .beyond_galleries import BeyondGalleryMixin, apply_clock
from .tribe_events import TribeEventsScraper
from .yearless import la_now, resolve_yearless
from src.data.models import Event

# "Thursday, January 7, 7 pm": month, day, optional year, then the rest.
_DAY_RE = re.compile(
    rf'\b(?P<month>{_MONTH_RE})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>\d{{4}})\b)?(?P<rest>.*)',
    re.I,
)


def _month(name: str) -> Optional[int]:
    return _MONTHS.get(name[:3].lower())


def _is_over(start: datetime, end: Optional[datetime]) -> bool:
    """Past: an all-day date is over the next day, a timed one a few hours on."""
    last = end or start
    if last.time() == datetime.min.time():
        return last.date() < la_now().date()
    return last < la_now() - timedelta(hours=0 if end else 2)


class _ArtSpaceScraper(BeyondGalleryMixin, BaseScraper):
    """Fixed venue, one `_collect()` per site."""

    SOURCE_NAME = ''
    BASE_URL = ''

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.SOURCE_NAME}...")
        events, seen = [], set()
        for event in self._collect():
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _collect(self) -> List[Optional[Event]]:
        raise NotImplementedError

    def _soup(self, url: str, retry: int = 3):
        html = self.fetch_page(url, retry=retry)
        if not html:
            self.log(f"Failed to fetch {url}")
            return None
        return self.parse_html(html)

    def _text(self, node) -> str:
        return self.clean_text(node.get_text(' ')) if node else ''

    def program_event(self, start: datetime, end: Optional[datetime] = None, **kwargs) -> Optional[Event]:
        """A talk, concert or screening here; the classifier picks the category
        unless the site states one."""
        if _is_over(start, end):
            return None
        kwargs.setdefault('venue_name', self.VENUE_NAME)
        kwargs.setdefault('address', self.VENUE_ADDRESS)
        kwargs.setdefault('latitude', self.VENUE_LAT)
        kwargs.setdefault('longitude', self.VENUE_LNG)
        return self.create_event(event_date=start, end_date=end, **kwargs)


class DatalandScraper(_ArtSpaceScraper):
    """The exhibitions page is a Next.js app whose payload holds each show's
    title, slug, `date_start` and `date_end`; the visible text has no opening date."""

    SOURCE_NAME = 'DATALAND'
    BASE_URL = 'https://dataland.art'
    VENUE_NAME = 'DATALAND'
    VENUE_ADDRESS = '100 S Grand Ave, Los Angeles, CA 90012'
    VENUE_LAT, VENUE_LNG = 34.055544, -118.248767

    _PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)

    def _collect(self):
        html = self.fetch_page(f'{self.BASE_URL}/exhibitions')
        if not html:
            return []
        # The payload is one string cut into chunks, sometimes mid-value.
        payload = ''.join(json.loads(chunk) for chunk in self._PUSH_RE.findall(html))
        events = []
        for item in self._items(payload):
            try:
                start = normalize_event_datetime(datetime.fromisoformat(item['date_start']))
                end = normalize_event_datetime(datetime.fromisoformat(item['date_end']))
            except (KeyError, TypeError, ValueError):
                self.log(f"  - no dates, skipping: {item.get('title')}")
                continue
            if end < la_now():
                continue
            title = item.get('title') or ''
            slug = (item.get('meta') or {}).get('slug') or ''
            events.append(self.gallery_event(
                title=title,
                description=f'{title}, an immersive exhibition at DATALAND, the museum of AI arts '
                            f'founded by Refik Anadol. Timed tickets.',
                event_date=datetime(start.year, start.month, start.day),
                end_date=datetime(end.year, end.month, end.day),
                url=f'{self.BASE_URL}/exhibitions/{slug}',
            ))
        return events

    @staticmethod
    def _items(payload: str) -> List[dict]:
        at = payload.find('"initialPosts":')
        if at < 0:
            return []
        try:
            posts, _ = json.JSONDecoder().raw_decode(payload, at + len('"initialPosts":'))
        except ValueError:
            return []
        return [i for i in posts.get('items', []) if isinstance(i, dict)]


class MarcianoArtFoundationScraper(_ArtSpaceScraper):
    """Schema.org microdata: `.event-listing__item` on /events/ and
    `.exhibition-listing__item` on the home page."""

    SOURCE_NAME = 'Marciano Art Foundation'
    BASE_URL = 'https://marcianoartfoundation.org'
    VENUE_NAME = 'Marciano Art Foundation'
    VENUE_ADDRESS = '4357 Wilshire Blvd, Los Angeles, CA 90010'
    VENUE_LAT, VENUE_LNG = 34.061898, -118.323005
    # Permanent works carry a placeholder closing date (2030, 2050, 2065).
    MAX_SHOW_DAYS = 3 * 365

    def _collect(self):
        events = []
        for url, prefix in ((f'{self.BASE_URL}/events/', 'event'), (f'{self.BASE_URL}/', 'exhibition')):
            soup = self._soup(url)
            for item in (soup.select(f'.{prefix}-listing__item') if soup else []):
                events += self._parse(item, prefix)
        return events

    def _parse(self, item, prefix: str) -> List[Optional[Event]]:
        link = item.select_one(f'.{prefix}-listing__title a[href]')
        start, end = self._day(item, 'startDate'), self._day(item, 'endDate')
        if not (link and start):
            return []
        image = item.select_one('img[itemprop=image]')
        common = dict(
            title=self._text(link),
            description=self._text(item.select_one(f'.{prefix}-listing__summary')),
            url=self.normalize_url(link['href'], self.BASE_URL),
            image_url=image.get('src', '') if image else '',
        )
        if prefix == 'exhibition':
            if not end:
                return []
            if end - start > timedelta(days=self.MAX_SHOW_DAYS):
                self.log(f"  - permanent installation, skipping: {common['title']}")
                return []
            return self.show_events(start=start.date(), end=end.date(), **common)
        if end and end > start:
            return [self.program_event(start, end, **common)]
        start, end, _ = apply_clock(start, self._text(item.select_one('.event-listing__date')))
        return [self.program_event(start, end, **common)]

    @staticmethod
    def _day(item, prop: str) -> Optional[datetime]:
        node = item.select_one(f'[itemprop={prop}][content]')
        try:
            return datetime.strptime(node['content'][:10], '%Y-%m-%d') if node else None
        except ValueError:
            return None


class TheBrickScraper(_ArtSpaceScraper):
    """Squarespace image grids. The slide caption ends in a date ("Chocolate
    Genius | 1.14.27", "Todd Gray: Church and State | 10.18.26 - 01.16.27") and
    links to a page that states the time, price and text. Grids under "Past
    Events" or a year heading are the archive."""

    SOURCE_NAME = 'The Brick'
    BASE_URL = 'https://the-brick.org'
    VENUE_NAME = 'The Brick'
    VENUE_ADDRESS = '518 N Western Ave, Los Angeles, CA 90004'
    VENUE_LAT, VENUE_LNG = 34.0805077, -118.3090444
    MAX_DETAILS = 10

    _DATED_RE = re.compile(
        r'^(?P<title>.+?)\s*\|\s*(?P<m1>\d{1,2})\.(?P<d1>\d{1,2})\.(?P<y1>\d{2})'
        r'(?:\s*[-–—]\s*(?P<m2>\d{1,2})\.(?P<d2>\d{1,2})\.(?P<y2>\d{2}))?\s*$')

    def _collect(self):
        events, details = [], 0
        for path in ('events', 'exhibitions'):
            soup = self._soup(f'{self.BASE_URL}/{path}')
            for caption, url, image in (self._current_slides(soup) if soup else []):
                match = self._DATED_RE.match(caption)
                if not match:
                    self.log(f"  - no full date in the caption, skipping: {caption}")
                    continue
                g = match.groupdict()
                try:
                    start = date(2000 + int(g['y1']), int(g['m1']), int(g['d1']))
                    end = date(2000 + int(g['y2']), int(g['m2']), int(g['d2'])) if g['y2'] else None
                except ValueError:
                    continue
                if (end or start) < la_now().date() or details >= self.MAX_DETAILS:
                    continue
                details += 1
                page = self._soup(url, retry=1)
                main = page.select_one('main') if page else None
                lines = [self.clean_text(ln) for ln in main.get_text('\n').split('\n')] if main else []
                lines = [ln for ln in lines if ln]
                build = self._show if end else self._program
                events += build(g['title'], start, end, url, image, lines)
        return events

    def _current_slides(self, soup) -> List[Tuple[str, str, str]]:
        slides = []
        for block in soup.select('main .sqs-block'):
            if 'gallery-block' not in block.get('class', []):
                if re.match(r'(past\b|\d{4}\b)', self._text(block), re.I):
                    break
                continue
            for slide in block.select('.slide'):
                link, caption = slide.select_one('a[href]'), slide.select_one('.image-slide-title')
                if link and caption:
                    img = slide.select_one('img')
                    url = self.normalize_url(link['href'], self.BASE_URL)
                    slides.append((self._text(caption), re.sub(r'^http://(www\.)?', 'https://', url),
                                   (img.get('data-src') or img.get('src') or '') if img else ''))
        return slides

    def _show(self, title, start, end, url, image, lines):
        blurb = next((ln for ln in lines if len(ln) > 120 and 'Courtesy' not in ln), '')
        return self.show_events(title, blurb, start, end, url, image, reception_text='\n'.join(lines[:8]))

    def _program(self, title, start, end, url, image, lines):
        when = datetime(start.year, start.month, start.day)
        stop, at = None, None
        for i, line in enumerate(lines[:12]):
            m = _DAY_RE.search(line)
            if m and (_month(m.group('month')), int(m.group('day'))) == (start.month, start.day):
                when, stop, _ = apply_clock(when, m.group('rest'))
                at = i
                break
        head = lines[at:at + 5] if at is not None else []
        free = any(re.match(r'free\b', ln, re.I) for ln in head)
        after = lines[at + 1:] if at is not None else lines
        prose = ' '.join(after[next((i for i, ln in enumerate(after) if re.match(r'free\b', ln, re.I)), -1) + 1:])
        kind = ' '.join(lines[:at]) if at is not None else ''
        doors = 'Doors at the listed time. ' if at is not None and re.search(r'\bdoors\b', lines[at], re.I) else ''
        return [self.program_event(
            when, stop, title=title, description=(doors + prose)[:1500], url=url, image_url=image,
            category='Music' if re.search(r'\bconcert\b', kind, re.I) else 'Art', is_free=free, price_note='Free' if free else '')]


class HumanResourcesScraper(BeyondGalleryMixin, TribeEventsScraper):
    """The Events Calendar REST API. A run of performances is entered as one
    all-day span, with the real curtain times in the text ("Friday, January 29,
    at 7:30 p.m. Saturday, January 30, at 7:30 p.m."); each is listed."""

    SOURCE_NAME = 'Human Resources LA'
    BASE_URL = 'https://www.h-r.la'
    EVENTS_URL = 'https://www.h-r.la/events/'
    VENUE_NAME = 'Human Resources LA'
    VENUE_ADDRESS = '410 Cottage Home St, Los Angeles, CA 90012'
    VENUE_LAT, VENUE_LNG = 34.0675386, -118.2356743
    DEFAULT_CATEGORY = 'Art'
    CATEGORY_RULES = (('concert', 'Music'), ('music', 'Music'), ('screening', 'Film'))

    _CURTAIN_RE = re.compile(
        rf'\b(?P<month>{_MONTH_RE})\.?\s+(?P<day>\d{{1,2}})(?:,?\s+\d{{4}})?,?\s*(?:at|@|\|)?\s*'
        r'(?P<clock>\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)', re.I)

    def _fetch_api_events(self):
        rows = []
        for raw in super()._fetch_api_events():
            rows += self._performances(raw) or [raw]
        return rows

    def _performances(self, raw: dict) -> List[dict]:
        first, last = self._parse_datetime(raw.get('start_date')), self._parse_datetime(raw.get('end_date'))
        if not (raw.get('all_day') and first and last):
            return []
        found = []
        for m in self._CURTAIN_RE.finditer(self._strip_html(raw.get('description') or '')):
            for year in sorted({first.year, last.year}):
                try:
                    day = datetime(year, _month(m.group('month')), int(m.group('day')))
                except ValueError:
                    continue
                when = apply_clock(day, m.group('clock'))[0]
                if first.date() <= day.date() <= last.date() and when not in found:
                    found.append(when)
        return [{**raw, 'start_date': f'{w:%Y-%m-%d %H:%M:%S}', 'end_date': None,
                 'url': f"{raw.get('url') or self.EVENTS_URL}#{w:%Y-%m-%dT%H%M}"} for w in found]


class CoaxialArtsScraper(_ArtSpaceScraper):
    """Coaxial sells through pools.events: the organiser page links each
    upcoming event, whose page has JSON-LD with aware times and coordinates."""

    SOURCE_NAME = 'Coaxial Arts'
    BASE_URL = 'https://pools.events'
    EVENTS_URL = f'{BASE_URL}/o/coaxial_arts/'
    VENUE_NAME = 'Coaxial Arts Foundation'
    VENUE_ADDRESS = '1815 S Main St, Los Angeles, CA 90015'
    VENUE_LAT, VENUE_LNG = 34.0318278, -118.2642817
    MAX_DETAILS = 12

    def _collect(self):
        soup = self._soup(self.EVENTS_URL)
        if not soup:
            return []
        urls = list(dict.fromkeys(
            self.normalize_url(a['href'], self.BASE_URL)
            for a in soup.select('.ticketCard a[href^="/event/"]')))
        return [self._detail(url) for url in urls[:self.MAX_DETAILS]]

    def _detail(self, url: str) -> Optional[Event]:
        soup = self._soup(url, retry=1)
        for script in (soup.find_all('script', type='application/ld+json') if soup else []):
            try:
                data = json.loads(script.string or '')
            except ValueError:
                continue
            if isinstance(data, dict) and str(data.get('@type', '')).endswith('Event') and data.get('startDate'):
                return self._from_ld(data, url)
        self.log(f"  - no event data, skipping: {url}")
        return None

    def _from_ld(self, data: dict, url: str) -> Optional[Event]:
        if 'Cancelled' in str(data.get('eventStatus')) or 'Online' in str(data.get('eventAttendanceMode')):
            return None
        try:
            start = normalize_event_datetime(datetime.fromisoformat(data['startDate']))
            end = normalize_event_datetime(datetime.fromisoformat(data['endDate'])) if data.get('endDate') else None
        except (TypeError, ValueError):
            return None
        venue = {}
        place = data.get('location') if isinstance(data.get('location'), dict) else {}
        name = place.get('name') or ''
        if name and 'coaxial' not in name.lower():
            addr = place.get('address') if isinstance(place.get('address'), dict) else {}
            geo = place.get('geo') if isinstance(place.get('geo'), dict) else {}
            venue = dict(
                venue_name=name,
                address=', '.join(v for v in (addr.get('streetAddress'), addr.get('addressLocality'),
                                              addr.get('addressRegion')) if v),
                latitude=geo.get('latitude'), longitude=geo.get('longitude'))
        offers = data.get('offers')
        offers = offers if isinstance(offers, list) else [offers]
        prices = []
        for offer in offers:
            if isinstance(offer, dict):
                try:
                    prices.append(float(offer.get('lowPrice') or offer.get('price')))
                except (TypeError, ValueError):
                    pass
        price = min(prices) if prices else None
        image = data.get('image')
        image = image[0] if isinstance(image, list) and image else image
        return self.program_event(
            start, end if end and end > start else None,
            title=data.get('name') or '', description=(data.get('description') or '')[:1500], url=url,
            image_url=image if isinstance(image, str) else '',
            category='Music' if data['@type'] == 'MusicEvent' else 'Art',
            price=price or None, is_free=price == 0, **venue)


class FulcrumArtsScraper(_ArtSpaceScraper):
    """WordPress program cards with a date line and an "@ place" line. Cards
    whose date has no year are archive entries; off-site programs give no
    street address, so they are skipped rather than pinned to the gallery."""

    SOURCE_NAME = 'Fulcrum Arts'
    BASE_URL = 'https://www.fulcrumarts.org'
    VENUE_NAME = 'Fulcrum Arts'
    VENUE_ADDRESS = '544 N Fair Oaks Ave, Pasadena, CA 91103'
    VENUE_LAT, VENUE_LNG = 34.1551655, -118.1504523

    def _collect(self):
        soup = self._soup(f'{self.BASE_URL}/exhibitions-programs/')
        events = []
        for card in (soup.select('article.post-card') if soup else []):
            link = card.select_one('.entry-title a[href]')
            dates = self._text(card.select_one('.post-card--date-range'))
            place = self._text(card.select_one('.post-card--location')).lstrip('@ ')
            if not (link and dates):
                continue
            image = card.select_one('img')
            common = dict(title=self._text(link), description=self._text(card.select_one('p')),
                          url=link['href'], image_url=image.get('src', '') if image else '')
            span = parse_date_range(dates)
            m = None if span else _DAY_RE.search(dates)
            if span is None and not (m and m.group('year')):
                continue
            last = span[1] if span else date(int(m.group('year')), _month(m.group('month')), int(m.group('day')))
            if last < la_now().date():
                continue
            if place and 'fulcrum' not in place.lower():
                self.log(f"  - held at {place} with no address, skipping: {common['title']}")
            elif span:
                events += self.show_events(start=span[0], end=span[1], **common)
            else:
                start, end, _ = apply_clock(datetime(last.year, last.month, last.day), m.group('rest'))
                events.append(self.program_event(start, end, is_free=True, price_note='Free admission', **common))
        return events


class MusicheadGalleryScraper(_ArtSpaceScraper):
    """Shopify page: a banner block per current or upcoming item (label,
    heading, date line, link); everything older is one "Past" list."""

    SOURCE_NAME = 'Musichead Gallery'
    BASE_URL = 'https://musichead.com'
    VENUE_NAME = 'Musichead Gallery'
    VENUE_ADDRESS = '7420 Sunset Blvd, Los Angeles, CA 90046'
    VENUE_LAT, VENUE_LNG = 34.0978329, -118.3525559

    def _collect(self):
        soup = self._soup(f'{self.BASE_URL}/pages/gallery-events')
        events = []
        for block in (soup.select('main .media-with-content__inner') if soup else []):
            heads = [self._text(h) for h in block.select('.section-blocks__heading')]
            link = block.select_one('a[href*="/blogs/events/"]')
            if len(heads) < 2 or not link:
                continue
            label, title = self._text(block.select_one('.accent__text')), heads[0]
            line = re.sub(r'^on view\s+', '', heads[1], flags=re.I)
            image = block.select_one('img')
            common = dict(title=title, description=f'{label}: {title}' if label else title,
                          url=self.normalize_url(link['href'], self.BASE_URL),
                          image_url=self.normalize_url(image['src'], self.BASE_URL)
                          if image and image.get('src') else '')
            span = parse_date_range(line)
            if span:
                events += self.show_events(start=span[0], end=span[1], **common)
                continue
            m = _DAY_RE.search(line)
            if not m:
                self.log(f"  - no date, skipping: {title}")
                continue
            month, day = _month(m.group('month')), int(m.group('day'))
            try:
                on = date(int(m.group('year')), month, day) if m.group('year') else resolve_yearless(month, day)
            except ValueError:
                on = None
            if on:
                start, end, _ = apply_clock(datetime(on.year, on.month, on.day), m.group('rest'))
                events.append(self.program_event(start, end, **common))
        return events
