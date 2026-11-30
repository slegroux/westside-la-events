"""
Scraper for Bergamot Station Arts Center events.
Source: https://bergamotstation.com
Note: Bergamot Station primarily hosts open house events and gallery shows
"""
from datetime import datetime
from typing import List
from dateutil import parser as date_parser
import re
import unicodedata

from .base import BaseScraper
from src.data.models import Event


class BergamotStationScraper(BaseScraper):
    """Scraper for Bergamot Station Arts Center events."""

    # Galleries scraped directly from their own sites. Their posts on the shared
    # listing are skipped when the title, venue or the post's first paragraph
    # ("Nüart Gallery presents ...") starts with one of these names (lowercase,
    # accents stripped), or when the post has a contact email (mailto:) or a
    # "gallery website" link on one of their domains. "galery" is a typo the
    # listing has used for Craig Krull. Posts with none of these signals are
    # kept: artist names are never used to guess, and station-wide posts (Open
    # House, "Bergamot Station ...") are never skipped, however many galleries
    # they link to.
    DIRECTLY_SCRAPED_GALLERIES = (
        'nuart gallery',
        'craig krull gallery',
        'craig krull galery',
        'peter fetterman gallery',
        'marshall gallery',
        'rosegallery',
        'rose gallery',
        'richard heller gallery',
        'sparc',
    )
    DIRECTLY_SCRAPED_DOMAINS = (
        'nuartgallery.com',
        'craigkrullgallery.com',
        'peterfetterman.com',
        'marshallgallery.art',
        'rosegallery.net',
        'richardhellergallery.com',
        'sparcinla.org',
    )

    _STATION_WIDE_RE = re.compile(
        r'^bergamot station\b|\bopen house\b|\b(?:fall|spring|summer|winter) open\b', re.I)
    _GALLERY_SITE_LINK_RE = re.compile(r'gallery\s+web\s?site', re.I)

    @staticmethod
    def _normalize_name(text: str) -> str:
        plain = unicodedata.normalize('NFKD', text or '')
        plain = ''.join(c for c in plain if not unicodedata.combining(c))
        return re.sub(r'\s+', ' ', plain).strip().lower()

    @classmethod
    def contact_links(cls, post) -> str:
        """mailto: links and "gallery website" links of a post, lowercased."""
        return ' '.join(
            a['href'] for a in post.find_all('a', href=True)
            if a['href'].lower().startswith('mailto:')
            or cls._GALLERY_SITE_LINK_RE.search(a.get_text(' ')))

    @classmethod
    def is_directly_scraped(cls, title: str, venue_name: str = '',
                            description: str = '', links: str = '') -> bool:
        """True when a listing item belongs to a gallery with its own scraper."""
        names = cls.DIRECTLY_SCRAPED_GALLERIES
        if any(cls._normalize_name(text).startswith(names) for text in (title, venue_name)):
            return True
        if cls._STATION_WIDE_RE.search(cls._normalize_name(title)):
            return False
        if cls._normalize_name(description).startswith(names):
            return True
        links = (links or '').lower()
        return any(domain in links for domain in cls.DIRECTLY_SCRAPED_DOMAINS)

    def __init__(self):
        super().__init__('Bergamot Station Arts Center')
        self.base_url = 'https://bergamotstation.com'
        self.events_url = f'{self.base_url}/exhibitions'

    def scrape(self) -> List[Event]:
        """
        Scrape exhibitions from Bergamot Station website.

        Returns:
            List of Event objects
        """
        self.log("Starting scrape...")
        events = []

        try:
            html = self.fetch_page(self.events_url)
            if not html:
                self.log("Failed to fetch exhibitions page")
                return events

            soup = self.parse_html(html)

            # Find exhibition items - typically in article or a tags
            event_items = soup.find_all('article', class_=re.compile(r'event|exhibition', re.IGNORECASE))

            if not event_items:
                # Try finding exhibition links
                event_items = soup.find_all('a', href=re.compile(r'/exhibitions/[a-z0-9-]+'))

            self.log(f"Found {len(event_items)} exhibition items")

            # Track unique URLs to avoid duplicates
            seen_urls = set()
            skipped = 0
            for item in event_items:
                try:
                    # If item is a link, get its parent container
                    container = item if item.name != 'a' else item.find_parent(['article', 'div', 'section'])
                    if not container:
                        container = item

                    event = self._parse_event(container)
                    # Only an <article> is one post; a link's parent may span many.
                    links = self.contact_links(container) if item.name != 'a' else ''
                    if event and self.is_directly_scraped(
                            event.title, event.venue_name, event.description, links):
                        skipped += 1
                        continue
                    if event and event.url not in seen_urls:
                        seen_urls.add(event.url)
                        events.append(event)
                except Exception as e:
                    self.log(f"Error parsing exhibition: {e}")
                    continue

            self.log(f"Skipped {skipped} items from galleries scraped directly")
            self.log(f"Successfully scraped {len(events)} exhibitions")

        except Exception as e:
            self.log(f"Error during scrape: {e}")
            import traceback
            traceback.print_exc()

        return events

    def _parse_event(self, item) -> Event:
        """
        Parse a single exhibition item.

        Args:
            item: BeautifulSoup element containing exhibition data

        Returns:
            Event object or None
        """
        # Extract URL first
        url = self.events_url
        link = item.find('a', href=re.compile(r'/exhibitions/')) if item.name != 'a' else item
        if link and link.get('href'):
            url = self.normalize_url(link['href'], self.base_url)

        # Extract title from h2 element
        title_elem = item.find(['h2', 'h3', 'h1'])
        if not title_elem:
            return None

        title = self.clean_text(title_elem.get_text())
        if not title:
            return None

        # Extract gallery name from title (format: "Gallery Name - Exhibition Title")
        gallery_name = "Bergamot Station Arts Center"
        if ' - ' in title:
            parts = title.split(' - ', 1)
            gallery_name = parts[0].strip()
            # Keep full title for the event

        # Extract description
        description = ""
        desc_elem = item.find('p')
        if desc_elem:
            description = self.clean_text(desc_elem.get_text())

        # Extract dates. Prefer the structured <time> elements (robust, and they
        # carry the opening time); fall back to the "Oct 11 to Nov 22" text.
        event_date = None
        end_date = None
        text_content = item.get_text()

        def _cls(t):
            return ' '.join(t.get('class') or [])

        date_el = next((t for t in item.find_all('time')
                        if t.get('datetime') and 'event-date' in _cls(t)), None)
        if date_el:
            try:
                event_date = date_parser.parse(date_el['datetime'])
                # Opening time, if exposed (e.g. <time class="event-time-12hr">11:00 AM</time>)
                time_el = next((t for t in item.find_all('time')
                                if 'time-12hr' in _cls(t) and t.get_text(strip=True)), None)
                if time_el:
                    try:
                        tt = date_parser.parse(time_el.get_text(strip=True))
                        event_date = event_date.replace(hour=tt.hour, minute=tt.minute)
                    except Exception:
                        pass
            except Exception as e:
                self.log(f"Error parsing <time> date: {e}")
                event_date = None

        # Date-range text ("Oct 11 to Nov 22") supplies the end date (and the
        # start date as a fallback when no <time> element was found).
        date_match = re.search(
            r'([A-Z][a-z]{2})\s+(\d{1,2})\s+to\s+([A-Z][a-z]{2})\s+(\d{1,2})', text_content)
        if date_match:
            try:
                current_year = datetime.now().year
                if event_date is None:
                    event_date = date_parser.parse(
                        f"{date_match.group(1)} {date_match.group(2)}, {current_year}")
                end_date = date_parser.parse(
                    f"{date_match.group(3)} {date_match.group(4)}, {current_year}")
                if end_date < event_date:
                    end_date = date_parser.parse(
                        f"{date_match.group(3)} {date_match.group(4)}, {current_year + 1}")
            except Exception as e:
                self.log(f"Error parsing date range: {e}")

        # Address - Bergamot Station in Santa Monica
        address = "2525 Michigan Ave, Santa Monica, CA 90404"

        # Extract image
        image_url = ""
        img_elem = item.find('img')
        if img_elem:
            image_url = img_elem.get('data-src', '') or img_elem.get('data-image', '') or img_elem.get('src', '')
            if image_url:
                image_url = self.normalize_url(image_url, self.base_url)

        # Category - art galleries and exhibitions
        category = "Art"

        # Price info - typically free admission
        is_free = True
        price = None
        price_note = "Free admission"

        return self.create_event(
            title=title,
            description=description,
            venue_name=gallery_name,
            address=address,
            event_date=event_date,
            end_date=end_date,
            url=url,
            image_url=image_url,
            category=category,
            price=price,
            is_free=is_free,
            price_note=price_note
        )
