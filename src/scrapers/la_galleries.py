"""
Los Angeles locations of three international galleries whose own sites are not
Artlogic: Matthew Marks (Nuxt), Karma (WordPress) and Sprüth Magers (WordPress).

Each lists every city's shows together, so a listing is read and only the Los
Angeles ones are kept (the rest are logged). Shows are then built exactly like
the Artlogic galleries' (artlogic.ArtlogicGalleryScraper._build_events): a show
runs from its opening to its closing date, and a reception with a date and a
time named in the show's text becomes its own event. Only the way shows are
found differs, so these subclass the Artlogic scraper and override
_collect_items. A show whose start date the site doesn't give is skipped.
"""
import re
import time
from typing import Any, Dict, List, Optional

from .artlogic import FixedVenueGalleryScraper, parse_date_range

# Matthew Marks' show page says "from November 21, 2026, through January 30, 2027".
_MM_RANGE_RE = re.compile(
    r'\bfrom\s+([A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4}),?\s+through\s+([A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4})')


class MatthewMarksGalleryScraper(FixedVenueGalleryScraper):
    """Matthew Marks Gallery, Los Angeles (Orange Grove / Santa Monica Blvd).

    /exhibitions/current and /upcoming list New York and Los Angeles shows as
    <figure class="exhibition_thumb los-angeles ...">, but only with a closing
    date ("through January 30, 2027"). The opening date is read from the
    show's own page, so one request per Los Angeles show.
    """

    REGION = 'beyond'

    SOURCE_NAME = 'Matthew Marks Gallery'
    BASE_URL = 'https://matthewmarks.com'
    LISTING_PATHS = ('/exhibitions/current', '/exhibitions/upcoming')
    VENUE_NAME = 'Matthew Marks Gallery'
    VENUE_ADDRESS = '1062 N Orange Grove Ave, Los Angeles, CA 90046'
    VENUE_LAT = 34.0904323
    VENUE_LNG = -118.3604258

    def _collect_items(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for path in self.LISTING_PATHS:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            if not html:
                self.log(f"Failed to fetch {path}")
                continue
            for figure in self.parse_html(html).select('figure.exhibition_thumb'):
                title = self._figure_title(figure)
                link = figure.find('a', href=True)
                if not (title and link):
                    continue
                if 'los-angeles' not in (figure.get('class') or []):
                    self.log(f"  - skipping (not in Los Angeles): {title}")
                    continue
                item = self._show_from_page(title, link['href'])
                if item:
                    items.append(item)
        return items

    def _figure_title(self, figure) -> str:
        """Title text before the "through ..." line. The markup is <h1><p><em>, and
        an HTML parser may close the <h1> at the <p>, so read the caption up to h2."""
        caption = figure.find('figcaption')
        parts: List[str] = []
        for child in (caption.children if caption else []):
            if getattr(child, 'name', None) in ('h2', 'h3'):
                break
            parts.append(child.get_text(' ') if hasattr(child, 'get_text') else str(child))
        return self.clean_text(' '.join(parts))

    def _show_from_page(self, title: str, href: str) -> Optional[Dict[str, Any]]:
        if self._detail_fetches >= self.MAX_DETAIL_FETCHES or time.monotonic() >= self._deadline:
            self.log(f"  - detail budget spent, skipping: {title}")
            return None
        self._detail_fetches += 1
        html = self.fetch_page(self.normalize_url(href, self.BASE_URL), retry=1)
        if not html:
            return None
        soup = self.parse_html(html)
        meta = soup.find('meta', attrs={'name': 'description'})
        description = self.clean_text(meta.get('content', '')) if meta else ''
        match = _MM_RANGE_RE.search(description)
        if not match:
            self.log(f"  - no opening date on the show page, skipping: {title}")
            return None
        image = soup.find('meta', attrs={'property': 'og:image'})
        return {
            'title': title,
            'date_text': f'{match.group(1)} – {match.group(2)}',
            'location': 'Los Angeles',
            'description': description[:1500],
            'href': href,
            'image_url': image.get('content', '') if image else '',
            'fetch_detail': False,  # the page was just read
        }


class KarmaGalleryScraper(FixedVenueGalleryScraper):
    """Karma, Los Angeles (7351 Santa Monica Blvd). /exhibitions/ lists the
    New York shows too; each entry ends with its street address and city."""

    REGION = 'beyond'

    SOURCE_NAME = 'Karma Gallery'
    BASE_URL = 'https://karmakarma.org'
    VENUE_NAME = 'Karma'
    VENUE_ADDRESS = '7351 Santa Monica Blvd, West Hollywood, CA 90046'
    VENUE_LAT = 34.0910773
    VENUE_LNG = -118.3502917

    def _collect_items(self) -> List[Dict[str, Any]]:
        html = self.fetch_page(self.exhibitions_url)
        if not html:
            self.log("Failed to fetch the exhibitions page")
            return []
        items: List[Dict[str, Any]] = []
        soup = self.parse_html(html)
        # Current, plus an upcoming section when the site has one; Past is ignored.
        for section in soup.find_all(id=re.compile(r'^section-(current|upcoming|forthcoming)')):
            for show in section.select('.exhibition'):
                label = show.find(class_='bb-link-hovered')
                link = show.find('a', href=True)
                if not (label and link):
                    continue
                # "Artist / <em>Title</em> / dates / street, city"
                lines = [self.clean_text(line) for line in label.get_text('\n').split('\n')]
                lines = [line for line in lines if line]
                if len(lines) < 3:
                    continue
                if 'los angeles' not in lines[-1].lower():
                    self.log(f"  - skipping (not in Los Angeles): {lines[0]}")
                    continue
                title = lines[0]
                em = label.find('em')
                if em and self.clean_text(em.get_text(' ')):
                    title = f"{title}: {self.clean_text(em.get_text(' '))}"
                date_text = next((line for line in lines if parse_date_range(line)), '')
                items.append({
                    'title': title,
                    'date_text': date_text,
                    'location': lines[-1],
                    'description': '',
                    'href': link['href'],
                    'image_url': '',
                    'fetch_detail': True,
                })
        return items


class SpruethMagersGalleryScraper(FixedVenueGalleryScraper):
    """Sprüth Magers, Los Angeles (5900 Wilshire Blvd). /exhibitions/ (current)
    and /exhibitions/upcoming/ list every city's shows as
    <article class="exhib-tile ... los-angeles">. Upcoming shows often give a
    month range with no days ("February–April 2027"); those have no usable
    date and are skipped."""

    SOURCE_NAME = 'Spruth Magers'  # ASCII: it names the cached logo file
    BASE_URL = 'https://spruethmagers.com'
    LISTING_PATHS = ('/exhibitions/', '/exhibitions/upcoming/')
    VENUE_NAME = 'Sprüth Magers Los Angeles'
    VENUE_ADDRESS = '5900 Wilshire Blvd, Los Angeles, CA 90036'
    VENUE_LAT = 34.0621185
    VENUE_LNG = -118.3586189

    def _collect_items(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for path in self.LISTING_PATHS:
            html = self.fetch_page(f'{self.BASE_URL}{path}')
            if not html:
                self.log(f"Failed to fetch {path}")
                continue
            for tile in self.parse_html(html).select('article.exhib-tile'):
                text = tile.find(class_='exhib-text')
                link = tile.find('a', href=True)
                if not (text and link and text.find('p')):
                    continue
                # First paragraph: "Artist / <i>Title</i> / dates"
                lines = [self.clean_text(line) for line in text.find('p').get_text('\n').split('\n')]
                lines = [line for line in lines if line]
                if len(lines) < 3:
                    continue
                if 'los-angeles' not in (tile.get('class') or []):
                    self.log(f"  - skipping (not in Los Angeles): {lines[0]}")
                    continue
                image = tile.find('img')
                blurb = [self.clean_text(p.get_text(' ')) for p in text.find_all('p')[1:]
                         if 'location-p' not in (p.get('class') or []) and 'underline' not in (p.get('class') or [])]
                items.append({
                    'title': f'{lines[0]}: {lines[1]}',
                    'date_text': lines[2],
                    'location': 'Los Angeles',
                    'description': ' '.join(b for b in blurb if b)[:1500],
                    'href': link['href'],
                    'image_url': image.get('src', '') if image else '',
                    'fetch_detail': True,
                })
        return items
