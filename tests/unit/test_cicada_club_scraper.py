"""
Unit tests for the Cicada Club scraper (Wix CMS records embedded in the page).

Offline: fetch_page is replaced with a hand-built page carrying the
``"recordsByCollectionId":{"CicadaEvents":{...}}`` JSON, trimmed from the real
page (same field names, including the site's ``eventSubTittle`` typo, the
``\\/``-escaped URLs, and LA wall-clock ``date``/``showTime``/``doorsOpenTime``
values with no zone). Dates are relative to today in LA time.
"""
import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.cicada_club import CicadaClubScraper

LA = ZoneInfo('America/Los_Angeles')
CALENDAR = CicadaClubScraper.CALENDAR_URL
CASH = ('Show cover charge: $25\nDiners, it will be added to the dinner bill\n'
        'Non Diners, it will be charged at the door')


def _day(days):
    return (datetime.now(LA) + timedelta(days=days)).date()


def _record(title, days, show='20:00:00.000', doors='18:30:00.000', subtitle=None,
            description='Swing and jazz.', tickets=CASH, status='PUBLISHED', date=None):
    rec = {
        '_id': str(uuid.uuid4()),
        'title': title,
        'date': date or _day(days).isoformat(),
        'description': description,
        'ticketsInfo': tickets,
        'reserveTableUrl': 'https://www.opentable.com/cicada-los-angeles?p=2',
        '_publishStatus': status,
    }
    if show is not None:
        rec['showTime'] = show
    if doors is not None:
        rec['doorsOpenTime'] = doors
    if subtitle is not None:
        rec['eventSubTittle'] = subtitle
    return rec


def _page(*records):
    blob = json.dumps({r['_id']: r for r in records}).replace('/', '\\/')
    return (
        '<html><body><div>12:00 PM</div><script>{"dataBinding":{"dataStore":'
        '{"recordsByCollectionId":{"CicadaEvents":' + blob + '},"other":{}}}}</script></body></html>'
    )


def _scrape(*records, html=None):
    scraper = CicadaClubScraper()
    page = html if html is not None else _page(*records)
    fetched = []
    scraper.fetch_page = lambda url, retry=3: fetched.append(url) or page
    # The browser path is gone: the plain GET carries the records.
    scraper.fetch_page_js = lambda *a, **kw: pytest.fail('Playwright must not be used')
    events = scraper.scrape()
    assert fetched == [CALENDAR]
    return events


@pytest.mark.unit
def test_parses_show_with_subtitle_price_and_region(mock_geocoding_service):
    (e,) = _scrape(_record('Esquires', 9, subtitle='Small Band', description='Classic swing and jazz.'))

    d = _day(9)
    start = datetime(d.year, d.month, d.day, 20, 0)
    assert e.title == 'Esquires Small Band'
    assert e.event_date == start and e.event_date.tzinfo is None  # showTime, wall clock, not doors
    assert e.description == 'Classic swing and jazz.'
    assert e.price == 25.0 and e.price_note == 'Show cover charge: $25'
    assert e.category == 'Music'
    assert e.venue_name == 'Cicada Club'
    assert e.address == '617 S Olive St, Los Angeles, CA 90014'
    assert abs(e.latitude - 34.0478442) < 1e-6
    assert e.url == f'{CALENDAR}#{start:%Y-%m-%dT%H:%M}'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_times_are_wall_clock_without_conversion(mock_geocoding_service):
    events = _scrape(
        _record('Late Show', 5, doors='19:00:00.000', show='00:15:00.000'),
        _record('Noon Show', 6, doors='11:00:00.000', show='12:00:00.000'),
        _record('Half Past', 7, show='20:30:00.000'),
    )

    assert [(e.event_date.hour, e.event_date.minute) for e in events] == [(0, 15), (12, 0), (20, 30)]


@pytest.mark.unit
def test_missing_subtitle_leaves_the_title_alone(mock_geocoding_service):
    events = _scrape(
        _record('Nanci Zhang Swingtet', 4, description='First paragraph. Second paragraph.'),
        _record('Blank Sub', 5, subtitle='​ '),
    )

    assert [e.title for e in events] == ['Nanci Zhang Swingtet', 'Blank Sub']
    assert events[0].description == 'First paragraph. Second paragraph.'


@pytest.mark.unit
def test_doors_only_uses_doors_and_says_so(mock_geocoding_service):
    (e,) = _scrape(_record('Doors Night', 7, doors='19:00:00.000', show=None, description='A big night.'))

    assert (e.event_date.hour, e.event_date.minute) == (19, 0)
    assert e.description == 'A big night. Doors open at 7:00 PM; showtime not listed.'


@pytest.mark.unit
def test_no_time_or_date_is_skipped(mock_geocoding_service):
    assert _scrape(_record('Timeless Show', 7, doors=None, show=None)) == []
    assert _scrape(_record('Dateless Show', 7, date='not-a-date')) == []
    assert _scrape(_record('Draft Show', 7, status='DRAFT')) == []


@pytest.mark.unit
def test_two_prices_use_lowest_and_past_items_are_dropped(mock_geocoding_service):
    events = _scrape(
        _record('Old Show', -3),
        _record('Orchestra Night', 8, tickets='Admission tickets: $40\nDiscount Price: $35'),
        _record('Free Night', 9, tickets=''),
        _record('Dinner Night', 10, tickets='$175 dinner: includes a toast.\n\n$50 cover charge for non-dinner.'),
    )

    assert [e.title for e in events] == ['Orchestra Night', 'Free Night', 'Dinner Night']
    assert events[0].price == 35.0 and events[0].price_note == 'Admission tickets: $40 Discount Price: $35'
    assert events[1].price is None and events[1].price_note == ''
    assert events[2].price == 50.0


@pytest.mark.unit
def test_today_past_showtime_is_dropped_but_later_today_kept(mock_geocoding_service):
    now = datetime.now(LA)
    earlier = (now - timedelta(hours=2)).replace(second=0, microsecond=0)
    later = (now + timedelta(hours=2)).replace(second=0, microsecond=0)
    if earlier.date() != now.date() or later.date() != now.date():
        pytest.skip('too close to midnight in LA')
    events = _scrape(
        _record('Earlier Today', 0, show=f'{earlier:%H:%M}:00.000'),
        _record('Later Today', 0, show=f'{later:%H:%M}:00.000'),
    )

    assert [e.title for e in events] == ['Later Today']


@pytest.mark.unit
def test_empty_unrecognised_or_failed_page_yields_nothing(mock_geocoding_service):
    assert _scrape(html='<html><body>Coming soon</body></html>') == []
    assert _scrape(html='<script>"recordsByCollectionId":{"CicadaEvents":{broken</script>') == []
    assert _scrape(html=_page()) == []
    scraper = CicadaClubScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
