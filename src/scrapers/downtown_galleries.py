"""
Downtown LA galleries and Frogtown (all `REGION = 'beyond'`):

  VielmetterScraper        vielmetter.com        Santa Fe Ave
  NightGalleryScraper      nightgallery.ca       Imperial St
  GhebalyScraper           ghebaly.com           E Washington Blvd
  NicodimScraper           nicodimgallery.com    Santa Fe Ave
  LuisDeJesusScraper       luisdejesus.com       Mateo St
  WildingCranScraper       wildingcran.com       moved from downtown to Western Ave
  ClockshopScraper         clockshop.org         Frogtown arts group, events in the river parks
  GalleryPlatformScraper   galleryplatform.la    openings and talks at member galleries

Shows, receptions and dates work as in artlogic.py.
"""
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from .artlogic import FixedVenueGalleryScraper, parse_date_range
from .media_art import _ArtSpaceScraper, _is_over
from .beyond_galleries import apply_clock
from src.data.models import Event
from src.utils.geo_filter import validate_event_location


class LuisDeJesusScraper(FixedVenueGalleryScraper):
    REGION = 'beyond'
    SOURCE_NAME = 'Luis De Jesus Los Angeles'
    BASE_URL = 'https://www.luisdejesus.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Luis De Jesus Los Angeles'
    VENUE_ADDRESS = '1110 Mateo St, Los Angeles, CA 90021'
    VENUE_LAT, VENUE_LNG = 34.0303782, -118.2321326


class WildingCranScraper(FixedVenueGalleryScraper):
    REGION = 'beyond'
    SOURCE_NAME = 'Wilding Cran Gallery'
    BASE_URL = 'https://wildingcran.com'
    VENUE_NAME = 'Wilding Cran Gallery'
    VENUE_ADDRESS = '607 N Western Ave, Los Angeles, CA 90004'
    VENUE_LAT, VENUE_LNG = 34.0818617, -118.3092372


class NicodimScraper(FixedVenueGalleryScraper):
    """Lists New York and Bucharest shows too; h2 is the city, not a subtitle."""

    REGION = 'beyond'
    SOURCE_NAME = 'Nicodim Gallery'
    BASE_URL = 'https://www.nicodimgallery.com'
    LISTING_PATHS = ('/exhibitions',)
    VENUE_NAME = 'Nicodim Gallery'
    VENUE_ADDRESS = '1700 S Santa Fe Ave #160, Los Angeles, CA 90021'
    VENUE_LAT, VENUE_LNG = 34.0242475, -118.2296583

    def _parse_container_entry(self, entry) -> Optional[Dict[str, Any]]:
        item = super()._parse_container_entry(entry)
        city = entry.find('h2')
        if item and city:
            item['title'] = self.clean_text(entry.find('h1').get_text(' '))
            item['location'] = self.clean_text(city.get_text(' '))
            item['description'] = ''
        return item

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        if 'los angeles' not in item['location'].lower():
            return f"not in Los Angeles ({item['location'] or 'no city'})"
        return None


class GhebalyScraper(FixedVenueGalleryScraper):
    """Los Angeles and New York; each entry ends with its street address."""

    REGION = 'beyond'
    SOURCE_NAME = 'Francois Ghebaly'  # ASCII: it names the logo file
    BASE_URL = 'https://ghebaly.com'
    LISTING_PATHS = ('/exhibitions/current/', '/exhibitions/upcoming/')
    VENUE_NAME = 'François Ghebaly'
    VENUE_ADDRESS = '2245 E Washington Blvd, Los Angeles, CA 90021'
    VENUE_LAT, VENUE_LNG = 34.0190289, -118.2332675

    def _parse_listing_item(self, li) -> Optional[Dict[str, Any]]:
        item = super()._parse_listing_item(li)
        if item:
            item['in_la'] = 'Washington Blvd' in li.get_text(' ')
        return item

    def _skip_reason(self, item: Dict[str, Any]) -> Optional[str]:
        return None if item['in_la'] else 'not at the Los Angeles gallery'


class NightGalleryScraper(FixedVenueGalleryScraper):
    """The listing can print the opening year as the closing one ("NOVEMBER 21 -
    JANUARY 30, 2026" for a show ending in 2027), so the year comes from the
    show's own meta description. The closing day stays the listing's: when a
    show is extended, the description keeps the old one."""

    REGION = 'beyond'
    SOURCE_NAME = 'Night Gallery'
    BASE_URL = 'https://www.nightgallery.ca'
    LISTING_PATHS = ('/exhibitions', '/exhibitions/upcoming')
    VENUE_NAME = 'Night Gallery'
    VENUE_ADDRESS = '2050 Imperial St, Los Angeles, CA 90021'
    VENUE_LAT, VENUE_LNG = 34.0206642, -118.2313089

    _DATES_RE = re.compile(r'[A-Z][a-z]+ \d{1,2}(?:, \d{4})?\s*[-–—]\s*[A-Z][a-z]+ \d{1,2}, \d{4}')

    def _collect_items(self) -> List[Dict[str, Any]]:
        items, seen = [], set()
        for path in self.LISTING_PATHS:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            for entry in (self.parse_html(html).select('.custom-grid-exhibitions .entry') if html else []):
                link, title = entry.find('a', href=True), entry.select_one('.title')
                if not (link and title) or link['href'] in seen:
                    continue
                seen.add(link['href'])
                items.append(self._item(entry, link['href'], title))
        return items

    def _item(self, entry, href: str, title) -> Dict[str, Any]:
        def text(selector):
            node = entry.select_one(selector)
            return self.clean_text(node.get_text(' ')) if node else ''

        subtitle, image = text('.subtitle'), entry.find('img')
        name = self.clean_text(title.get_text(' '))
        about = ''
        if self._detail_fetches < self.MAX_DETAIL_FETCHES:
            self._detail_fetches += 1
            page = self.fetch_page(self.normalize_url(href, self.BASE_URL), retry=1)
            meta = self.parse_html(page).find('meta', attrs={'name': 'description'}) if page else None
            about = self.clean_text(meta.get('content') or '') if meta else ''
        dates = self._DATES_RE.search(about[:300])
        date_text = self._fix_years(text('.date'), dates.group(0)) if dates else text('.date')
        return {
            'title': f'{name}: {subtitle}' if subtitle else name,
            'date_text': date_text,
            'location': '',
            'description': about[dates.end():].strip()[:1500] if dates else about[:1500],
            'href': href,
            'image_url': (image.get('src') or '') if image else '',
            'fetch_detail': False,
        }


    @staticmethod
    def _fix_years(listed: str, described: str) -> str:
        """The listed closing day, in the first year that puts it after the
        described opening."""
        span = parse_date_range(described)
        closing = re.search(r'[-–—]\s*([A-Za-z]+ \d{1,2}),', listed)
        if not (span and closing):
            return described
        start = span[0]
        for year in (start.year, start.year + 1):
            try:
                end = datetime.strptime(f'{closing.group(1)} {year}', '%B %d %Y').date()
            except ValueError:
                continue
            if end >= start:
                return f'{start:%B} {start.day}, {start.year} - {end:%B} {end.day}, {end.year}'
        return described


class VielmetterScraper(_ArtSpaceScraper):
    """Every show on the page carries startDate/endDate microdata. An upcoming
    show has no page of its own yet, so its reception is unknown until it does."""

    SOURCE_NAME = 'Vielmetter Los Angeles'
    BASE_URL = 'https://vielmetter.com'
    VENUE_NAME = 'Vielmetter Los Angeles'
    VENUE_ADDRESS = '1700 S Santa Fe Ave #101, Los Angeles, CA 90021'
    VENUE_LAT, VENUE_LNG = 34.0242475, -118.2296583

    def _collect(self) -> List[Optional[Event]]:
        soup = self._soup(f'{self.BASE_URL}/exhibitions/')
        events: List[Optional[Event]] = []
        for start_tag in (soup.select('[itemprop=startDate][content]') if soup else []):
            dates = start_tag.parent
            end_tag, title = dates.select_one('[itemprop=endDate][content]'), dates.find_previous_sibling('p')
            if not (end_tag and title and self._text(title)):
                continue
            start = datetime.strptime(start_tag['content'][:10], '%Y-%m-%d').date()
            end = datetime.strptime(end_tag['content'][:10], '%Y-%m-%d').date()
            if end < datetime.now().date():
                continue  # the archive follows on the same page
            name, card = self._text(title), dates.parent.parent
            image = card.find('img')
            link = card if card.name == 'a' else card.find('a', href=True)
            slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
            url, about = f'{self.BASE_URL}/exhibitions/#{slug}', ''
            if link and link.get('href'):
                url = self.normalize_url(link['href'], self.BASE_URL)
                page = self._soup(url, retry=1)
                for tag in (page(['script', 'style', 'nav', 'header']) if page else []):
                    tag.decompose()
                about = self._text(page.select_one('main') or page.body) if page else ''
            press = re.search(r'Vielmetter Los Angeles is (?:excited|pleased|proud).*', about)
            events += self.show_events(name, press.group(0)[:1000] if press else '', start, end, url,
                                       (image.get('src') or '') if image else '', reception_text=about)
        return events


class ClockshopScraper(_ArtSpaceScraper):
    """Cards under "Upcoming Events" give the dates; each event's page gives the
    place, which varies (LA State Historic Park, Lewis MacAdams Park, ...)."""

    SOURCE_NAME = 'Clockshop'
    BASE_URL = 'https://clockshop.org'
    VENUE_NAME = 'Clockshop'
    VENUE_ADDRESS = '2806 Clearwater St, Los Angeles, CA 90039'
    VENUE_LAT, VENUE_LNG = 34.1072124, -118.2532364

    _WHEN_RE = re.compile(r'^(?P<days>[A-Z][a-z]+ \d{1,2}(?:\s*[-–—]\s*(?:[A-Z][a-z]+ )?\d{1,2})?, \d{4})(?P<rest>.*)$')

    def _collect(self) -> List[Optional[Event]]:
        soup = self._soup(f'{self.BASE_URL}/events/')
        return [self._card(card) for card in (soup.select('.featured-grid .grid-3') if soup else [])]

    def _card(self, card) -> Optional[Event]:
        link = card.select_one('h2 a[href]')
        when = self._WHEN_RE.match(self._text(card.select_one('.content-type')))
        if not (link and when):
            return None
        days = when.group('days')
        span = parse_date_range(days)
        if span:
            start, end = (datetime(d.year, d.month, d.day) for d in span)
        else:
            try:
                start, end, _ = apply_clock(datetime.strptime(days, '%B %d, %Y'), when.group('rest'))
            except ValueError:
                return None
        if _is_over(start, end):
            return None

        url, image = self.normalize_url(link['href'], self.BASE_URL), card.find('img')
        about, place = self._text(card.select_one('.description')), {}
        page = self._soup(url, retry=1)
        if page:
            lines = [self._text(p) for p in page.select('.event-info-location p')]
            lines = [line for line in lines if line]
            if len(lines) > 1 and lines[0] != self.VENUE_NAME:
                place = dict(venue_name=lines[0], address=', '.join(lines[1:]), latitude=None, longitude=None)
            meta = re.search(r'\bDescription\b\s*(.+)', self._text(page.body))
            about = meta.group(1)[:1000] if meta else about
        title = self._text(link)
        # Nature walks and festivals; the rest is its art programme.
        category = 'Community' if re.search(r'\bfield day\b|festival|block party', title, re.I) else 'Art'
        return self.program_event(start, end, title=title, description=about, url=url, category=category,
                                  image_url=image.get('src', '') if image else '', **place)


class GalleryPlatformScraper(_ArtSpaceScraper):
    """The Gallery Association's calendar: a card per opening or talk, with the
    address on the event's own page. Openings at galleries that have their own
    scraper are left out, since that scraper already lists them."""

    SOURCE_NAME = 'Gallery Platform LA'
    BASE_URL = 'https://www.galleryplatform.la'
    MAX_DETAILS = 30

    OWN_SCRAPER = {
        'charlie james gallery', 'david kordansky gallery', 'fahey / klein gallery', 'françois ghebaly', 'karma',
        'louis stern fine arts', 'luis de jesus los angeles', 'marc selwyn fine art', 'marciano art foundation',
        'matthew marks gallery', 'musichead gallery', 'nicodim', 'nicodim gallery', 'night gallery', 'nuart gallery',
        'peter fetterman gallery', 'regen projects', 'roberts projects la', 'shoshana wayne gallery',
        'the artists gallery', 'vielmetter los angeles', 'wilding cran gallery',
    }

    def _collect(self) -> List[Optional[Event]]:
        soup = self._soup(f'{self.BASE_URL}/events')
        events: List[Optional[Event]] = []
        for card in (soup.select('[data-uuid]') if soup else []):
            if len(events) >= self.MAX_DETAILS:
                self.log(f"  - stopping at {self.MAX_DETAILS} events")
                break
            event = self._card(card)
            if event:
                events.append(event)
        return events

    def _card(self, card) -> Optional[Event]:
        link, day = card.select_one('.font-bold a[href]'), card.select_one('.datetime .date')
        if not (link and day):
            return None
        title = self._text(link)
        rows = card.select('.text-xl > div')
        gallery = self._text(rows[-1]) if len(rows) > 2 else ''
        opening = any(self._text(pill) == 'Opening' for pill in card.select('.ui-pill'))
        if opening and gallery.lower() in self.OWN_SCRAPER:
            return None
        try:
            date_ = datetime.strptime(self._text(day).replace('.', '').replace('Sept ', 'Sep ')[:3]
                                      + re.sub(r'^\D+', ' ', self._text(day)), '%b %d, %Y')
        except ValueError:
            self.log(f"  - unreadable date, skipping: {title}")
            return None
        start, end, _ = apply_clock(date_, self._text(card.select_one('.datetime .time')))
        if _is_over(start, end):
            return None

        page = self._soup(link['href'], retry=1)
        address = self._row(page, 'Address') if page else ''
        if not (gallery and address):
            self.log(f"  - no address, skipping: {title}")
            return None
        coords = self.geocoding_service.geocode_with_fallback(address, venue_name=gallery) or (None, None)
        # The members are spread over the county, so each goes on its own tab.
        westside, _ = validate_event_location(latitude=coords[0], longitude=coords[1],
                                              address=address, venue_name=gallery)
        # A short intro can come first, repeated at the top of the full text.
        about = max((self._text(section) for section in page.select('section.text-body')), key=len, default='')
        image = card.find('img')
        extra = dict(is_free=True, price_note='Free admission') if opening else {}
        return self.gallery_event(
            title=f'Opening Reception: {title}' if opening else title,
            description=about[:1000], event_date=start, end_date=end, url=link['href'],
            image_url=(image.get('data-src') or '') if image else '', venue_name=gallery, address=address,
            latitude=coords[0], longitude=coords[1], region='westside' if westside else 'beyond', **extra)

    def _row(self, page, label: str) -> str:
        for row in page.select('.details-table--row'):
            name = row.select_one('.details-table--row-title')
            if name and self._text(name) == label:
                link = row.find('a')
                return self._text(link) if link else ''
        return ''
