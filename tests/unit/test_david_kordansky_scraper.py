"""
Unit tests for the David Kordansky Gallery scraper (newer Artlogic layout; the
listing also carries New York shows). Fully offline; dates are relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import DavidKordanskyGalleryScraper
from tests.unit.artlogic_helpers import container, container_page, day, detail, entry, long_span, run

LISTING = 'https://www.davidkordanskygallery.com/exhibitions'
SHOW = 'https://www.davidkordanskygallery.com/exhibitions/ivan-morley5'


@pytest.mark.unit
def test_los_angeles_kept_new_york_dropped_and_prose_reception_read(mock_geocoding_service):
    text, start, end = long_span(-2, 30)
    rec = day(4)
    pages = {
        LISTING: container_page(container(
            entry('Ivan Morley', text, '/exhibitions/ivan-morley5', subtitle='Trees', location='Los Angeles'),
            entry('Jenna Gribbon', text, '/exhibitions/jenna-gribbon3', subtitle='Projections', location='New York'),
            entry('No City', text, '/exhibitions/no-city'))),
        SHOW: detail(f'The exhibition is on view in Los Angeles. An opening reception will be held on '
                     f'{rec:%A}, {rec:%B} {rec.day}, {rec.year}, from 6 – 8 PM.'),
    }

    events, fetched = run(DavidKordanskyGalleryScraper(), pages)

    assert 'https://www.davidkordanskygallery.com/exhibitions/jenna-gribbon3' not in fetched
    assert [e.title for e in events] == [
        'Ivan Morley: Trees', 'Opening Reception: Ivan Morley: Trees', 'No City']
    assert events[0].event_date == datetime(start.year, start.month, start.day)
    assert events[0].end_date == datetime(end.year, end.month, end.day)
    assert events[1].event_date == datetime(rec.year, rec.month, rec.day, 18, 0)
    assert events[0].venue_name == 'David Kordansky Gallery' and events[0].region == 'westside'
