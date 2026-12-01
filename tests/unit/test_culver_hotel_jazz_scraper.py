"""
Unit tests for the Culver Hotel Grand Lobby jazz scraper.

Offline: fetch_page is replaced with a trimmed copy of the events page.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.culver_hotel_jazz import CulverHotelJazzScraper
from src.scrapers.weekly import la_now

PAGE_URL = 'https://www.culverhotel.com/culver-city-california-events'

# The real page text puts a literal "|" between each day range and its hours,
# and "Jazz Nights" also sits in the site menu above the block.
BLOCK = '''
<nav><a>Jazz Nights</a></nav>
<h2>Jazz Nights</h2><p>From soulful jazz to piano bar classics, in the Grand Lobby daily.</p>
<div>TUESDAY-THURSDAY | 7PM-10PM</div>
<div>FRIDAY-SATURDAY | 8PM-11PM</div>
<div>SATURDAY-SUNDAY | 1PM-4PM</div>
<a>Schedule</a><a>Reserve a table</a>
<h3>Tree Lighting</h3><p>DECEMBER 3 | 5-8:30PM</p>'''


def _run(html):
    scraper = CulverHotelJazzScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_expands_each_stated_slot_for_eight_weeks(mock_geocoding_service):
    events = _run(f'<html><body>{BLOCK}</body></html>')

    today = la_now().date()
    assert events
    for e in events:
        assert today <= e.event_date.date() <= today + timedelta(days=56)
        assert e.title == 'Live Jazz in the Grand Lobby'
        assert e.category == 'Music'
        assert e.region == 'westside'
        assert e.url == f'{PAGE_URL}#{e.event_date:%Y-%m-%dT%H:%M}'
        slot = (e.event_date.weekday(), e.event_date.hour, e.end_date.hour)
        assert slot in {
            (1, 19, 22), (2, 19, 22), (3, 19, 22),   # Tue-Thu 7-10pm
            (4, 20, 23), (5, 20, 23),                # Fri-Sat 8-11pm
            (5, 13, 16), (6, 13, 16),                # Sat-Sun 1-4pm
        }
    assert len({e.url for e in events}) == len(events)
    # Saturday carries both its afternoon and evening sessions.
    saturdays = {}
    for e in events:
        if e.event_date.weekday() == 5:
            saturdays.setdefault(e.event_date.date(), []).append(e.event_date.hour)
    assert saturdays and all(sorted(h) == [13, 20] for h in list(saturdays.values())[1:])
    # 8 weeks x 7 slots a week, minus whatever already passed today.
    assert 49 <= len(events) <= 56


@pytest.mark.unit
def test_tree_lighting_and_other_page_times_are_not_jazz(mock_geocoding_service):
    events = _run(f'<html><body>{BLOCK}</body></html>')

    assert not any(e.event_date.hour == 5 for e in events)


@pytest.mark.unit
@pytest.mark.parametrize('html', [
    '<html><body><nav>Jazz Nights</nav><p>Nothing here.</p></body></html>',
    '<html><body><p>Welcome</p></body></html>',
    None,
])
def test_no_stated_hours_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []


@pytest.mark.unit
def test_faq_mention_of_jazz_nights_does_not_lend_opening_hours(mock_geocoding_service):
    """Regression: a later 'jazz nights' (FAQ) with no Schedule stop read office hours as jazz."""
    faq = ('<h2>FAQ</h2><p>Are there jazz nights?</p>' + '<p>' + 'x ' * 250 + '</p>'
           '<p>Front desk: MONDAY-FRIDAY | 9AM-5PM</p>')

    assert _run(f'<html><body>{faq}</body></html>') == []

