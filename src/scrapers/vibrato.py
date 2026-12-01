"""
Scraper for Vibrato Grill Jazz (Herb Alpert's jazz room, Bel Air).
Source: https://www.vibratogrilljazz.com/music

The music page is a Squarespace events collection; events are read from its
``?format=json`` feed (see SquarespaceEventsScraper). The Squarespace start is
usually the doors time, so the first "Show(s):" time stated in each item's
excerpt is used as the start time when there is one. Failing that, a line of
bare times ("6:30pm & 9pm") or a "Doors:" time may move the start later, never
earlier.

2930 Beverly Glen Circle sits just north of the Westside coverage box, so
REGION opts it into the separate tab; events are checked against LA County.
"""
import re

from .squarespace_events import SquarespaceEventsScraper


class VibratoScraper(SquarespaceEventsScraper):
    """Scraper for Vibrato Grill Jazz."""

    REGION = 'beyond'

    SOURCE_NAME = 'Vibrato Grill Jazz'
    COLLECTION_URL = 'https://www.vibratogrilljazz.com/music'
    VENUE_NAME = 'Vibrato Grill Jazz'
    VENUE_ADDRESS = '2930 Beverly Glen Circle, Los Angeles, CA 90077'
    VENUE_LAT = 34.1272022
    VENUE_LNG = -118.443517
    CATEGORY = 'Music'

    # "Closed - Private Event", "Closed" (holidays).
    SKIP_TITLE_RE = re.compile(r'^\s*closed\b', re.I)
    SHOW_TIME_RE = re.compile(r'\bShows?:\s*(\d{1,2}(?::\d{2})?\s*[ap]m)', re.I)
    DOORS_TIME_RE = re.compile(r'\bDoors:\s*(\d{1,2}(?::\d{2})?\s*[ap]m)', re.I)
