"""
Galleries inside the Westside box with their own page formats:

  GiantRobotScraper    giantrobot.com       two galleries on Sawtelle (West LA)
  TAGGalleryScraper    taggallery.net       artist-run, Miracle Mile
  ShoshanaWayneScraper shoshanawayne.com    West Adams

Same model as artlogic.py: a show is one event from opening to closing, kept
while on view; a reception with a stated date and time is its own event.
"""
import html as html_lib
import re
from datetime import date, datetime
from typing import List, Optional, Tuple

from .artlogic import _MONTH_RE, _MONTHS, _TIME_RANGE_RE, parse_date_range
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin, apply_clock
from .squarespace_events import SquarespaceEventsScraper
from .yearless import la_now
from src.data.models import Event

_WEEKDAY = r'(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?'
_DATE = rf'(?:{_MONTH_RE})\.?\s+\d{{1,2}}'
_JOIN = r'\s*(?:[-–—]|\bto\b|\bthrough\b)\s*'
# "December 12, 2026 to January 2, 2027", "August 1 – 18, 2026",
# "Wednesday, January 6 through Friday, January 22, 2027"
_RUN_RE = re.compile(
    rf'{_WEEKDAY}(?P<a>{_DATE}(?:,?\s+\d{{4}})?){_JOIN}{_WEEKDAY}(?P<b>(?:(?:{_MONTH_RE})\.?\s+)?\d{{1,2}},?\s+\d{{4}})',
    re.I)


def find_run(text: str) -> Optional[Tuple[date, date]]:
    """First "<date> to/through/– <date>, <year>" run in prose."""
    for m in _RUN_RE.finditer(text or ''):
        span = parse_date_range(f"{m.group('a')} - {m.group('b')}")
        if span:
            return span
    return None


class WestsideGalleryMixin(BeyondGalleryMixin):
    REGION = 'westside'


class GiantRobotScraper(WestsideGalleryMixin, BaseScraper):
    """The gallery's news feed (Shopify Atom). There is no event field: a show
    states its run in the text, with "opening reception ... 6-9 PM" on opening
    day; a one-day event has its date and time in the title. Posts with
    neither (sales, online drops) are skipped."""

    BASE_URL = 'https://www.giantrobot.com'
    FEED_URL = f'{BASE_URL}/blogs/gr-news.atom'
    VENUE_NAME = 'GR2 Gallery (Giant Robot)'
    VENUE_ADDRESS = '2062 Sawtelle Blvd, Los Angeles, CA 90025'
    VENUE_LAT, VENUE_LNG = 34.0398748, -118.442549
    STORE = dict(venue_name='Giant Robot Store Gallery', address='2017 Sawtelle Blvd, Los Angeles, CA 90025',
                 latitude=34.040371, longitude=-118.443354)

    _TITLE_DAY_RE = re.compile(rf'\b(?P<month>{_MONTH_RE})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?P<rest>.*)', re.I)
    # Drops the date tail (and "at GR2" / "Begins") from a post title.
    _TAIL_RE = re.compile(
        rf'\s*[-–—:,]?\s*(?:\b(?:begins|opens)\b\s*)?(?:\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?\b(?:{_MONTH_RE})\.?\s+\d{{1,2}}.*$', re.I)
    _RECEPTION_TIME_RE = re.compile(r'\breception\b(?P<rest>[^.]{0,80})', re.I)

    def __init__(self):
        super().__init__('Giant Robot')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Giant Robot...")
        feed = self.fetch_page(self.FEED_URL)
        events: List[Event] = []
        for entry in (self.parse_html(feed).find_all('entry') if feed else []):
            try:
                events += self._parse_entry(entry)
            except Exception as e:
                self.log(f"  x error parsing a post: {e}")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_entry(self, entry) -> List[Event]:
        raw_title = self.clean_text(html_lib.unescape(entry.title.get_text()))
        link, content = entry.find('link', href=True), entry.find('content')
        if not (raw_title and link and content):
            return []
        # Inside CDATA or escaped, the body is markup held as text.
        body = self.parse_html(content.get_text() if not content.find(True) else str(content))
        image = body.find('img', src=True)
        text = self.clean_text(body.get_text(' '))
        title = self._TAIL_RE.sub('', raw_title).strip(' -–—:,') or raw_title
        venue = self.STORE if '2017 Sawtelle' in text else {}
        common = dict(title=title, url=link['href'], image_url=image['src'] if image else '')

        run = find_run(text)
        if run:
            return self._show(run, text, venue, common)

        m = self._TITLE_DAY_RE.search(raw_title)
        published = datetime.strptime(entry.find('published').get_text()[:10], '%Y-%m-%d').date()
        if not m or re.search(r'\bonline\b', raw_title, re.I):
            return []
        month, day = _MONTHS[m.group('month')[:3].lower()], int(m.group('day'))
        # Announced ahead, so the date is the first one on or after the post.
        on = next((d for y in (published.year, published.year + 1)
                   if (d := datetime(y, month, day)).date() >= published), None)
        start, end, timed = apply_clock(on, m.group('rest')) if on else (None, None, False)
        if not timed or (end or start) < la_now():
            return []
        event = self.gallery_event(event_date=start, end_date=end, description=text[:1000], **venue, **common)
        return [event] if event else []

    def _show(self, run, text, venue, common) -> List[Event]:
        start, end = run
        now = la_now()
        if end < now.date():
            return []
        free = dict(is_free=True, price_note='Free admission')
        events = [self.gallery_event(event_date=datetime(start.year, start.month, start.day),
                                     end_date=datetime(end.year, end.month, end.day),
                                     description=text[:1000], **free, **venue, **common)]
        opening = datetime(start.year, start.month, start.day)
        for m in self._RECEPTION_TIME_RE.finditer(text):
            if not _TIME_RANGE_RE.search(m.group('rest')):
                continue
            opens, closes, _ = apply_clock(opening, m.group('rest'))
            if opens > now:
                show = dict(common, title=f"Opening Reception: {common['title']}",
                            url=f"{common['url']}#opening-reception")
                events.append(self.gallery_event(event_date=opens, end_date=closes,
                                                 description=text[:1000], **free, **venue, **show))
            break
        return [e for e in events if e]


class TAGGalleryScraper(WestsideGalleryMixin, SquarespaceEventsScraper):
    """Receptions and talks are a Squarespace events collection. Coming shows
    are announced only as cards on the home page ("Exhibition dates: Wednesday,
    January 6 through Friday, January 22, 2027")."""

    SOURCE_NAME = 'TAG Gallery'
    BASE_URL = 'https://www.taggallery.net'
    COLLECTION_URL = f'{BASE_URL}/tag-events'
    VENUE_NAME = 'TAG Gallery'
    VENUE_ADDRESS = '5458 Wilshire Blvd, Los Angeles, CA 90036'
    VENUE_LAT, VENUE_LNG = 34.06243, -118.3474108
    CATEGORY = 'Art'
    SKIP_TITLE_RE = re.compile(r'\bclosed\b|private event|call for (art|entries)', re.I)

    _DATES_RE = re.compile(r'\b(?:exhibition|event|show) dates?\s*:\s*(?P<rest>.{0,120})', re.I)

    def scrape(self) -> List[Event]:
        events = super().scrape()
        # The same reception can be in both places; the collection's wins.
        listed = {e.event_date for e in events}
        return events + [e for e in self._home_shows() if e.end_date or e.event_date not in listed]

    def _home_shows(self) -> List[Event]:
        html = self.fetch_page(f'{self.BASE_URL}/')
        events: List[Event] = []
        for card in (self.parse_html(html).select('.sqs-block-image, .image-block') if html else []):
            title = card.select_one('.image-title')
            body = card.select_one('.image-subtitle')
            text = self.clean_text(body.get_text(' ')) if body else ''
            dates = self._DATES_RE.search(text)
            run = find_run(dates.group('rest')) if dates else None
            if not (title and run):
                continue
            name = self.clean_text(title.get_text(' '))
            image = card.select_one('img')
            slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
            events += self.show_events(
                name, text[:1000], run[0], run[1], f'{self.BASE_URL}/#{slug}',
                (image.get('data-src') or image.get('src') or '') if image else '', reception_text=text)
        return events


class ShoshanaWayneScraper(WestsideGalleryMixin, BaseScraper):
    """Squarespace page: a summary block per show, current ones above the
    "Past" heading, with the run and reception written into the first sentence."""

    BASE_URL = 'https://www.shoshanawayne.com'
    VENUE_NAME = 'Shoshana Wayne Gallery'
    VENUE_ADDRESS = '5247 W Adams Blvd, Los Angeles, CA 90016'
    VENUE_LAT, VENUE_LNG = 34.0325804, -118.3565233

    def __init__(self):
        super().__init__('Shoshana Wayne Gallery')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Shoshana Wayne Gallery...")
        html = self.fetch_page(f'{self.BASE_URL}/exhibitions')
        events: List[Event] = []
        for block in (self.parse_html(html).select('.sqs-block') if html else []):
            classes = block.get('class', [])
            if 'collectionlink-block' not in classes:
                if re.match(r'past\b', self.clean_text(block.get_text(' ')), re.I):
                    break
                continue
            link = block.select_one('.collectionlink-title a[href]')
            body = block.select_one('.collectionlink-description')
            if not (link and body):
                continue
            text = self.clean_text(body.get_text(' '))
            title = self.clean_text(link.get_text(' '))
            run = find_run(text)
            if not run:
                self.log(f"  - no dates, skipping: {title}")
                continue
            image = block.select_one('img')
            events += self.show_events(
                title, text[:1000], run[0], run[1], self.normalize_url(link['href'], self.BASE_URL),
                (image.get('data-src') or image.get('src') or '') if image else '', reception_text=text)
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events
