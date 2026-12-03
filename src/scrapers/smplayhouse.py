"""
Scraper for the Santa Monica Playhouse, a Tockify calendar.

Subclasses the shared Tockify adapter (tockify.py) without changing it: the
calendar 'smplayhouse' lists the Playhouse's own shows (one item per
performance) and its Rudie-DeCarlo Family Theatre matinees, which are filed
under Family. Items carry no location of their own, so they all take the venue.
"""
import re

from .tockify import TockifyScraper


class SantaMonicaPlayhouseScraper(TockifyScraper):
    """Shows, improv and family theatre at the Santa Monica Playhouse."""

    CALNAME = 'smplayhouse'
    VENUE_NAME = 'Santa Monica Playhouse'
    VENUE_ADDRESS = '1211 4th St, Santa Monica, CA 90401'
    VENUE_LAT = 34.0188421
    VENUE_LNG = -118.4977918
    VENUE_STREET = '1211 4th'
    WINDOW_DAYS = 90

    _FAMILY_RE = re.compile(r'\bfamily[- ]theatre\b|\bfamily[- ]friendly\b|\bfamily[- ]musical\b|\bRudie[- ]DeCarlo\b', re.I)

    def __init__(self):
        super().__init__('Santa Monica Playhouse')

    def _category(self, title: str, description: str) -> str:
        return 'Family' if self._FAMILY_RE.search(f'{title} {description}') else 'Theater'
