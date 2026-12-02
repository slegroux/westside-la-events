"""
Scraper for L.A. Louver (Venice). Source: https://www.lalouver.com/now.cfm

The "Current & Upcoming" page is ColdFusion HTML. Its first block lists the
gallery's own shows (``exhibition-title`` / ``exhibition-details``); a second
block, "Exhibitions elsewhere", lists loans and fair booths at other
institutions (``secondary-exhibition-*``) and is ignored. A show whose details
carry a city line ("New York, NY") is held elsewhere and dropped as well. Shows
and their receptions are built by ArtlogicGalleryScraper: a show is a date
range, and a reception that states a date and a time on the show's own page
becomes its own event. A show whose dates aren't a plain "D Mon - D Mon YYYY"
range (e.g. "by appointment through 18 Dec") is skipped, never guessed.
"""
from typing import Any, Dict, List

from .artlogic import ArtlogicGalleryScraper


class LALouverScraper(ArtlogicGalleryScraper):
    """L.A. Louver, 45 N Venice Blvd."""

    SOURCE_NAME = 'L.A. Louver'
    BASE_URL = 'https://www.lalouver.com'
    VENUE_NAME = 'L.A. Louver'
    VENUE_ADDRESS = '45 N Venice Blvd, Venice, CA 90291'
    VENUE_LAT = 33.9847647
    VENUE_LNG = -118.4706715

    NOW_URL = 'https://www.lalouver.com/now.cfm'

    def _collect_items(self) -> List[Dict[str, Any]]:
        html = self.fetch_page(self.NOW_URL)
        if not html:
            self.log("Failed to fetch the Current & Upcoming page")
            return []
        soup = self.parse_html(html)
        items: List[Dict[str, Any]] = []
        for title_el in soup.find_all(class_='exhibition-title'):
            card = title_el.parent
            details_el = card.find(class_='exhibition-details') if card else None
            link = title_el.find('a', href=True)
            if not (details_el and link):
                continue
            title = ': '.join(
                self.clean_text(line) for line in title_el.get_text('\n').split('\n')
                if self.clean_text(line)
            )
            lines = [self.clean_text(line) for line in details_el.get_text('\n').split('\n')]
            lines = [line for line in lines if line]
            if len(lines) != 1:
                # "Park Avenue Armory / New York, NY / 12 Nov - 16 Nov 2026"
                self.log(f"  - skipping show held elsewhere: {title} ({' | '.join(lines[:2])})")
                continue
            image = card.find('img')
            image_src = (image.get('src') or '') if image else ''
            items.append({
                'title': title,
                'date_text': lines[0],
                'location': '',
                'description': '',
                'href': link['href'],
                'image_url': self.normalize_url(image_src, self.BASE_URL) if image_src else '',
                'fetch_detail': True,
            })
        return items
