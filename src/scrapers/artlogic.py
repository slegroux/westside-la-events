"""
Shared parser for gallery sites built on the Artlogic CMS, plus the four
Bergamot Station galleries that use it.

Artlogic's /exhibitions/ page is static HTML with one section per status:

    <div id="exhibitions-grid-current">  / "-forthcoming" / "-past" / "-online"
      <li><a href="/exhibitions/51-.../works/">
            <div class="content"><h2>Title</h2><span class="subtitle">..</span>
            <span class="date">12 Sep 2026 - 9 Jan 2027</span>
            <span class="description prose">..</span></div></a></li>

Only the "current" and "forthcoming" sections are read (any id that starts with
one of those words, since a site may add a "_featured" suffix).

Newer Artlogic ("exhibit-E") sites use a second layout. /exhibitions is one or
more <div id="exhibitions-container"> blocks (Current, then an optional
Upcoming heading), followed by a Past grid that is ignored:

    <div class="entry"><a href="/exhibitions/slug"><div class="headers">
      <h1>Artist</h1><h2>Show title</h2><h3>November 7 – December 19, 2026</h3>
    </div><div class="additional-text"><p>Los Angeles</p></div></a></div>

Both layouts are read on every page, so a subclass needs no switch. A show is a
date range, stored as bergamot_station.py does: event_date = start, end_date =
closing. When the show's text names an opening reception with a date and a
time becomes its own event (fragment URL, titled by its kind), while the show
itself stays at its listed start date. Receptions are looked for in the
listing blurb first, then on the show's own page; detail fetches are capped
and the whole scrape runs under a time budget.

Per-gallery subclasses supply the name, URL and venue, and may skip
shows (Nuart also lists Santa Fe) or override how shows are collected
(ROSEGALLERY's /exhibitions/ redirects to a single show).
"""
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .base import BaseScraper, DeadlineSession
from src.data.models import Event

_MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}
_MONTH_RE = (
    r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|'
    r'Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
)
_DASH = r'\s*[-–—]\s*'

# "12 Sep 2026 - 9 Jan 2027", "30 Jan - 20 Mar 2027", "12 - 26 Dec 2026"
_RANGE_DAY_FIRST = re.compile(
    rf'^(?P<d1>\d{{1,2}})(?:\s+(?P<m1>[A-Za-z]+))?(?:\s+(?P<y1>\d{{4}}))?{_DASH}'
    rf'(?P<d2>\d{{1,2}})\s+(?P<m2>[A-Za-z]+)\s+(?P<y2>\d{{4}})$'
)
# "September 12 – December 5, 2026", "December 10 – 13, 2026"
_RANGE_MONTH_FIRST = re.compile(
    rf'^(?P<m1>[A-Za-z]+)\.?\s+(?P<d1>\d{{1,2}})(?:,?\s+(?P<y1>\d{{4}}))?{_DASH}'
    rf'(?:(?P<m2>[A-Za-z]+)\.?\s+)?(?P<d2>\d{{1,2}}),?\s+(?P<y2>\d{{4}})$'
)

# "Opening Reception: December 5th, 2026, 3 pm - 5 pm",
# "opening reception on Saturday, Nov 7, from 3:00 - 5:00 pm",
# "Opening Reception: Sat. January 30th - 4:00 - 7:00 pm"
# `rest` is a lookahead so a second reception inside it is still found.
_RECEPTION_RE = re.compile(
    rf'\b(?P<kind>opening|closing)?\s*reception\b(?:(?!reception)[^\n]){{0,60}}?\b(?P<month>{_MONTH_RE})\.?\s+'
    rf'(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<year>\d{{4}})\b)?(?=(?P<rest>[^\n]{{0,80}}))',
    re.I,
)
# A reception may be announced this long before the show's listed start.
RECEPTION_LEAD_DAYS = 14
_TIME_RANGE_RE = re.compile(
    rf'(\d{{1,2}})(?::(\d{{2}}))?\s*([ap]\.?m\.?)?\s*(?:[-–—]|\bto\b)\s*(\d{{1,2}})(?::(\d{{2}}))?\s*([ap]\.?m\.?)',
    re.I,
)
_TIME_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)', re.I)

_IMG_750_RE = re.compile(r"'750':\s*'([^']+)'")


def _month_number(name: Optional[str]) -> Optional[int]:
    return _MONTHS.get((name or '')[:3].lower())


def parse_date_range(text: str) -> Optional[Tuple[date, date]]:
    """(start, end) from an Artlogic date line, or None if unrecognised.

    The end date always carries a year. A start without one takes the end's
    year, rolled back a year when the start month/day falls after the end's.
    """
    text = re.sub(r'\s+', ' ', text or '').strip()
    match = _RANGE_DAY_FIRST.match(text) or _RANGE_MONTH_FIRST.match(text)
    if not match:
        return None
    g = match.groupdict()
    # "12 - 26 Dec" omits the start month; "December 10 - 13" omits the end's.
    start_month = _month_number(g['m1']) if g['m1'] else _month_number(g['m2'])
    end_month = _month_number(g['m2']) if g['m2'] else start_month
    if not (start_month and end_month):
        return None
    try:
        end = date(int(g['y2']), end_month, int(g['d2']))
        if g['y1']:
            start = date(int(g['y1']), start_month, int(g['d1']))
        else:
            start = date(end.year, start_month, int(g['d1']))
            if start > end:
                start = date(end.year - 1, start_month, int(g['d1']))
    except ValueError:
        return None
    if start > end:
        return None
    return start, end


def _to_24h(hour: int, minute: Optional[str], meridiem: str) -> Tuple[int, int]:
    pm = meridiem.lower().startswith('p')
    return hour % 12 + (12 if pm else 0), int(minute or 0)


def parse_receptions(text: str, start: date, end: date) -> List[Tuple[datetime, str]]:
    """Receptions named in `text` as (start naive local, kind) pairs.

    Kind is "Opening", "Closing" or "" when the text only says "reception".
    Needs a date and a time. A reception counts only between
    RECEPTION_LEAD_DAYS before the show's start and its closing date; a
    missing year is taken from whichever of the show's years fits, and a
    reception that fits neither is ignored rather than guessed.
    """
    found: List[Tuple[datetime, str]] = []
    for match in _RECEPTION_RE.finditer(text or ''):
        month = _month_number(match.group('month'))
        day = int(match.group('day'))
        # Stop at the end of the sentence so a later "10 am - 5 pm" (gallery
        # hours) is not read as the reception time.
        rest = re.split(r'\.\s+(?=[A-Z])', match.group('rest'))[0]

        hour = minute = None
        rng = _TIME_RANGE_RE.search(rest)
        if rng:
            sh, sm, smer, eh, _, emer = rng.groups()
            if not smer:
                smer = emer
                # "11 - 1 pm" starts in the morning
                if emer.lower().startswith('p') and int(sh) % 12 > int(eh) % 12:
                    smer = 'am'
            hour, minute = _to_24h(int(sh), sm, smer)
        else:
            single = _TIME_RE.search(rest)
            if single:
                hour, minute = _to_24h(int(single.group(1)), single.group(2), single.group(3))
        if hour is None or not 0 <= hour <= 23 or not 0 <= minute <= 59:
            continue

        years = [int(match.group('year'))] if match.group('year') else sorted({start.year, end.year})
        for year in years:
            try:
                day_ = date(year, month, day)
            except ValueError:
                continue
            if start - timedelta(days=RECEPTION_LEAD_DAYS) <= day_ <= end:
                when = datetime(year, month, day, hour, minute)
                if all(when != w for w, _ in found):
                    found.append((when, (match.group('kind') or '').title()))
                break
    return found


def parse_reception(text: str, start: date, end: date) -> Optional[datetime]:
    """Start of the first reception named in `text` (see parse_receptions)."""
    found = parse_receptions(text, start, end)
    return found[0][0] if found else None


class ArtlogicGalleryScraper(BaseScraper):
    """Base class: subclasses set the class attributes below."""

    SOURCE_NAME = ''
    BASE_URL = ''                 # e.g. https://www.example.com
    VENUE_NAME = ''
    VENUE_ADDRESS = '2525 Michigan Ave, Santa Monica, CA 90404'
    # Bergamot Station Arts Center (Santa Monica), shared by every gallery here.
    VENUE_LAT = 34.0283044
    VENUE_LNG = -118.4676682

    # Listing pages to read (current and forthcoming shows are collected from
    # each). A site whose Upcoming shows live on their own page lists it here.
    LISTING_PATHS = ('/exhibitions/',)

    # Safety rail: reception hunting costs one request per show.
    MAX_DETAIL_FETCHES = 6
    # The runner discards everything at 120 s, so stop fetching well before.
    SCRAPE_BUDGET_SECONDS = 50

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.BASE_URL
        self.exhibitions_url = f'{self.BASE_URL}{self.LISTING_PATHS[0]}'
        self._detail_fetches = 0
        self._deadline = float('inf')
        self.session = DeadlineSession(self.session, self)

    # ------------------------------------------------------------------ hooks

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        """Return a reason to drop this show (logged), or None to keep it."""
        return None

    def _clean_title(self, title: str) -> str:
        return title

    def _collect_items(self) -> List[Dict[str, Any]]:
        """Current + forthcoming shows from the listing page(s), in either layout."""
        items: List[Dict[str, Any]] = []
        for path in self.LISTING_PATHS:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            if not html:
                self.log(f"Failed to fetch {path}")
                continue
            soup = self.parse_html(html)
            for grid in soup.find_all(id=re.compile(r'^exhibitions-grid-(current|forthcoming)')):
                for li in grid.find_all('li'):
                    item = self._parse_listing_item(li)
                    if item:
                        items.append(item)
            for block in soup.find_all(id='exhibitions-container'):
                for entry in block.find_all(class_='entry'):
                    item = self._parse_container_entry(entry)
                    if item:
                        items.append(item)
        return items

    # ----------------------------------------------------------------- scrape

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.SOURCE_NAME}...")
        self._detail_fetches = 0
        self._deadline = time.monotonic() + self.SCRAPE_BUDGET_SECONDS
        events: List[Event] = []
        seen_urls = set()

        items = self._collect_items()
        if not items:
            self.log("No current or forthcoming exhibitions found")
            return events

        for item in items:
            try:
                built = self._build_events(item)
            except Exception as e:
                self.log(f"  x error building '{item.get('title')}': {e}")
                continue
            for event in built:
                if event.url in seen_urls:
                    continue
                seen_urls.add(event.url)
                events.append(event)
                self.log(f"  + {event.event_date:%Y-%m-%d} {event.title}")

        self.log(f"Scraped {len(events)} exhibition(s)")
        return events

    def _parse_listing_item(self, li) -> Optional[Dict[str, Any]]:
        heading = li.find('h2')
        if not heading:
            return None
        title = self.clean_text(heading.get_text(' '))
        subtitle = li.find(class_='subtitle')
        if subtitle:
            title = f'{title}: {self.clean_text(subtitle.get_text(" "))}'
        date_el = li.find(class_='date')
        location = li.find(class_='location')
        description = li.find(class_='description')

        link = li.find('a', href=True)
        image = li.find('img')
        image_url = ''
        if image:
            srcset = image.get('data-responsive-src') or ''
            m = _IMG_750_RE.search(srcset)
            image_url = m.group(1) if m else ''
            if not image_url and (image.get('src') or '').startswith('http'):
                image_url = image['src']

        return {
            'title': title,
            'date_text': self.clean_text(date_el.get_text(' ')) if date_el else '',
            'location': self.clean_text(location.get_text(' ')) if location else '',
            'description': self.clean_text(description.get_text(' ')) if description else '',
            'href': link['href'] if link else '',
            'image_url': image_url,
            'fetch_detail': True,
        }

    def _parse_container_entry(self, entry) -> Optional[Dict[str, Any]]:
        """A show from the newer layout's <div class="entry"> (see docstring)."""
        heading = entry.find('h1')
        if not heading:
            return None
        title = self.clean_text(heading.get_text(' '))
        h2 = entry.find('h2')
        h2_text = self.clean_text(h2.get_text(' ')) if h2 else ''
        # h2 is the show title on most sites ("Artist" / "Show"), but Louis
        # Stern puts a sentence-long blurb there.
        subtitle, description = (h2_text, '') if len(h2_text) <= 80 else ('', h2_text)
        if subtitle:
            title = f'{title}: {subtitle}'
        date_el = entry.find('h3')
        location = entry.find(class_='additional-text')
        link = entry.find('a', href=True)
        image = entry.find('img')
        image_url = ''
        if image:
            image_url = image.get('data-src') or image.get('src') or ''
            if not image_url.startswith('http'):
                image_url = ''
        return {
            'title': title,
            'date_text': self.clean_text(date_el.get_text(' ')) if date_el else '',
            'location': self.clean_text(location.get_text(' ')) if location else '',
            'description': description,
            'href': link['href'] if link else '',
            'image_url': image_url,
            'fetch_detail': True,
        }

    def _item_url(self, item: Dict[str, Any], title: str) -> str:
        if item.get('href'):
            return self.normalize_url(item['href'], self.BASE_URL)
        # A forthcoming show with no page yet: the listing, told apart by a slug.
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
        return f'{self.exhibitions_url}#{slug}'

    def _fetch_detail_text(self, item: Dict[str, Any]) -> str:
        """Text of the show's own page ('' when not fetched or unavailable)."""
        if not item.get('href') or not item.get('fetch_detail'):
            return ''
        if self._detail_fetches >= self.MAX_DETAIL_FETCHES or time.monotonic() >= self._deadline:
            return ''
        self._detail_fetches += 1
        # Fetterman links land on /works/; the reception is on /overview/.
        url = re.sub(r'/works/?$', '/overview/', self.normalize_url(item['href'], self.BASE_URL))
        html = self.fetch_page(url, retry=1)
        if not html:
            return ''
        soup = self.parse_html(html)
        for tag in soup(['script', 'style', 'nav']):
            tag.decompose()
        return self.clean_text(soup.get_text(' '))

    def _build_events(self, item: Dict[str, Any]) -> List[Event]:
        """The show (a date range from its listed start) plus one event per
        upcoming reception that states a date and a time."""
        title = self._clean_title(item['title'])
        if not title:
            return []

        reason = self._skip_reason(item)
        if reason:
            self.log(f"  - skipping ({reason}): {item['title']}")
            return []

        span = parse_date_range(item['date_text'])
        if not span:
            self.log(f"  - no parseable dates ({item['date_text']!r}), skipping: {title}")
            return []
        start, end = span
        if end < datetime.now().date():
            return []

        receptions = parse_receptions(item['description'], start, end)
        if not receptions:
            receptions = parse_receptions(self._fetch_detail_text(item), start, end)
        now = datetime.now()
        url = self._item_url(item, title)

        def make(**kwargs) -> Event:
            return self.create_event(
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                image_url=item.get('image_url', ''),
                category='Art',
                is_free=True,
                price_note='Free admission',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
                **kwargs,
            )

        events = [make(
            title=title,
            description=item['description'],
            event_date=datetime(start.year, start.month, start.day),
            end_date=datetime(end.year, end.month, end.day),
            url=url,
        )]
        for when, kind in receptions:
            if when < now:
                continue  # already happened; the show itself is what's left
            label = f'{kind} Reception' if kind else 'Reception'
            # One fragment only: a pageless show's URL already carries its slug.
            joiner = '-' if '#' in url else '#'
            slug = label.lower().replace(' ', '-')
            events.append(make(
                title=f'{label}: {title}',
                description=(f"{label} for {title} at {self.VENUE_NAME}, "
                             f"{when:%A, %B %-d, %-I:%M %p}. {item['description']}").strip(),
                event_date=when,
                end_date=None,
                url=f'{url}{joiner}{slug}-{when:%Y-%m-%dT%H%M}',
            ))
        # create_event returns None for an event it rejects (geo, denylist).
        return [e for e in events if e]


class PeterFettermanGalleryScraper(ArtlogicGalleryScraper):
    """Peter Fetterman Gallery (Bergamot Station A1)."""

    SOURCE_NAME = 'Peter Fetterman Gallery'
    BASE_URL = 'https://www.peterfetterman.com'
    VENUE_NAME = 'Peter Fetterman Gallery (Bergamot Station A1)'


class MarshallGalleryScraper(ArtlogicGalleryScraper):
    """Marshall Gallery (Bergamot Station A6). /events/ is out-of-town art
    fairs, so only /exhibitions/ is read."""

    SOURCE_NAME = 'Marshall Gallery'
    BASE_URL = 'https://marshallgallery.art'
    VENUE_NAME = 'Marshall Gallery (Bergamot Station A6)'


class NuartGalleryScraper(ArtlogicGalleryScraper):
    """Nuart Gallery (Bergamot Station B4). The site also lists its Santa Fe
    shows; only Los Angeles ones are kept."""

    SOURCE_NAME = 'Nuart Gallery'
    BASE_URL = 'https://www.nuartgallery.com'
    VENUE_NAME = 'Nüart Gallery (Bergamot Station B4)'

    _LA_PREFIX_RE = re.compile(r'^\s*LA\s*\|\s*', re.I)

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        # Titles are prefixed "LA |" or "Santa Fe |", and recent shows carry a
        # location line ("LA | Santa Monica", "Santa Fe | NM"). Older LA shows
        # have neither marker, so drop only what is positively Santa Fe.
        if (re.match(r'^\s*Santa Fe\b', item['title'], re.I)
                or re.search(r'santa fe|\bNM\b', item['location'], re.I)):
            return 'Santa Fe show'
        return None

    def _clean_title(self, title: str) -> str:
        return self._LA_PREFIX_RE.sub('', title).strip()


class RoseGalleryScraper(ArtlogicGalleryScraper):
    """ROSEGALLERY (Bergamot Station B5b).

    /exhibitions/ has no grid: it redirects to the current show's page, and
    /exhibitions/forthcoming/ to the next one (or back to the current one).
    Each page carries the title, a "Month D - Month D, YYYY" line and the
    canonical URL, so those two pages are read directly.
    """

    SOURCE_NAME = 'ROSEGALLERY'
    BASE_URL = 'https://rosegallery.net'
    VENUE_NAME = 'ROSEGALLERY (Bergamot Station B5b)'

    PAGES = ('/exhibitions/current/', '/exhibitions/forthcoming/')

    # The gallery also shows at fairs elsewhere (e.g. "SHOW LA at the Reef");
    # those are not at Bergamot. A fair named in the title or location line
    # counts. In the press text only "on view ... at <fair>" does (the live
    # fair show says so nowhere else): a Bergamot show's text may mention a
    # fair in passing ("shown at Art Basel in 2019").
    _FAIRS = r'(?:art fair|SHOW LA|Frieze|Felix LA|Art Basel|Art Los Angeles Contemporary|the Reef)'
    _OFFSITE_RE = re.compile(rf'\b{_FAIRS}\b', re.I)
    # The first "at" after "on view" must lead straight to the fair, optionally
    # via "the second edition of": "on view at ROSEGALLERY ... debut at Art
    # Basel" is a Bergamot show.
    _OFFSITE_ONVIEW_RE = re.compile(
        rf'\bon view\b(?:(?!\bat\b)[^.]){{0,80}}?\bat\s+(?:the\s+)?(?:\w+\s+edition\s+of\s+)?{_FAIRS}\b',
        re.I)

    def _collect_items(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        seen = set()
        for path in self.PAGES:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            item = self._parse_show_page(html) if html else None
            if not item or item['href'] in seen:
                continue
            seen.add(item['href'])
            items.append(item)
        return items

    def _parse_show_page(self, html: str) -> Optional[Dict[str, Any]]:
        soup = self.parse_html(html)
        heading = soup.find(class_='h1_heading')
        date_el = soup.find(class_='subtitle_date')
        canonical = soup.find('link', rel='canonical')
        if not (heading and date_el and canonical and canonical.get('href')):
            return None
        og_image = soup.find('meta', attrs={'property': 'og:image'})
        for tag in soup(['script', 'style', 'nav']):
            tag.decompose()
        paragraphs = [self.clean_text(p.get_text(' ')) for p in soup.select('.prose p, .content p')]
        return {
            'title': self.clean_text(heading.get_text(' ')),
            'date_text': self.clean_text(date_el.get_text(' ')),
            'location': '',
            'description': ' '.join(p for p in paragraphs if p)[:1500],
            'href': canonical['href'],
            'image_url': og_image.get('content', '') if og_image else '',
            'fetch_detail': False,
        }

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        if (self._OFFSITE_RE.search(f"{item['title']} {item['location']}")
                or self._OFFSITE_ONVIEW_RE.search(item['description'])):
            return 'off-site fair show, not at Bergamot'
        return None


class FixedVenueGalleryScraper(ArtlogicGalleryScraper):
    """Base for the non-Bergamot galleries: venue and coordinates are
    constants (set per subclass), so nothing is geocoded per show."""

    VENUE_ADDRESS = ''
    VENUE_LAT = 0.0
    VENUE_LNG = 0.0


class PhilipMartinGalleryScraper(FixedVenueGalleryScraper):
    """Philip Martin Gallery (Glassell Park), the original grid layout. The
    current list also carries art-fair booths elsewhere, which are dropped."""

    REGION = 'beyond'

    SOURCE_NAME = 'Philip Martin Gallery'
    BASE_URL = 'https://philipmartingallery.com'
    VENUE_NAME = 'Philip Martin Gallery'
    VENUE_ADDRESS = '3342 Verdugo Rd, Los Angeles, CA 90065'
    VENUE_LAT = 34.1126635
    VENUE_LNG = -118.2355793

    _FAIR_RE = re.compile(
        r'\b(?:art basel|frieze|felix la|art fair|booth|nada|untitled art|expo chicago|the armory show)\b', re.I)

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        if self._FAIR_RE.search(f"{item['title']} {item['location']}"):
            return 'art-fair booth, not at the gallery'
        return None


class MarcSelwynFineArtScraper(FixedVenueGalleryScraper):
    """Marc Selwyn Fine Art (Beverly Hills). Shows run at the main space and
    at 427 N Camden Dr, both Beverly Hills; the main address is used."""

    SOURCE_NAME = 'Marc Selwyn Fine Art'
    BASE_URL = 'https://www.marcselwynfineart.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Marc Selwyn Fine Art'
    VENUE_ADDRESS = '9953 S Santa Monica Blvd, Beverly Hills, CA 90212'
    VENUE_LAT = 34.0679346
    VENUE_LNG = -118.4082522


class RobertsProjectsScraper(FixedVenueGalleryScraper):
    """Roberts Projects (Culver City)."""

    SOURCE_NAME = 'Roberts Projects'
    BASE_URL = 'https://www.robertsprojectsla.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Roberts Projects'
    VENUE_ADDRESS = '5801 Washington Blvd, Culver City, CA 90232'
    VENUE_LAT = 34.0339725
    VENUE_LNG = -118.3710255


class FaheyKleinGalleryScraper(FixedVenueGalleryScraper):
    """Fahey Klein Gallery (La Brea)."""

    SOURCE_NAME = 'Fahey Klein Gallery'
    BASE_URL = 'https://www.faheykleingallery.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Fahey Klein Gallery'
    VENUE_ADDRESS = '148 N La Brea Ave, Los Angeles, CA 90036'
    VENUE_LAT = 34.074268
    VENUE_LNG = -118.343933


class DavidKordanskyGalleryScraper(FixedVenueGalleryScraper):
    """David Kordansky Gallery (Mid-City). Lists its New York shows too; each
    entry names its city, and only Los Angeles ones are kept."""

    SOURCE_NAME = 'David Kordansky Gallery'
    BASE_URL = 'https://www.davidkordanskygallery.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'David Kordansky Gallery'
    VENUE_ADDRESS = '5130 W Edgewood Pl, Los Angeles, CA 90019'
    VENUE_LAT = 34.054464
    VENUE_LNG = -118.343098

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        # An entry with no city line is kept; one that names another city is not.
        if item['location'] and 'los angeles' not in item['location'].lower():
            return f"not in Los Angeles ({item['location']})"
        return None


class RegenProjectsScraper(FixedVenueGalleryScraper):
    """Regen Projects (Hollywood). Upcoming shows have their own page."""

    REGION = 'beyond'

    SOURCE_NAME = 'Regen Projects'
    BASE_URL = 'https://www.regenprojects.com'
    LISTING_PATHS = ('/exhibitions', '/exhibitions/upcoming')
    VENUE_NAME = 'Regen Projects'
    VENUE_ADDRESS = '6750 Santa Monica Blvd, Los Angeles, CA 90038'
    VENUE_LAT = 34.090629
    VENUE_LNG = -118.3380258


class LouisSternFineArtsScraper(FixedVenueGalleryScraper):
    """Louis Stern Fine Arts (West Hollywood)."""

    SOURCE_NAME = 'Louis Stern Fine Arts'
    BASE_URL = 'https://www.louissternfinearts.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Louis Stern Fine Arts'
    VENUE_ADDRESS = '9002 Melrose Ave, West Hollywood, CA 90069'
    VENUE_LAT = 34.080843
    VENUE_LNG = -118.3894018
