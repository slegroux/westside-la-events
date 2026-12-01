"""
Unit tests for The Mayflower Club scraper (schema.org Event JSON-LD).

Offline: fetch_page is replaced with a hand-built home page. The fixtures use
the club's real quirks: non-zero-padded dates with a bare offset
(``2026-12-2T19:30-8:00``; the site emits a fixed -8:00 even in summer, so the
offset is ignored and the wall clock is the LA time), recurring items that
reuse a permalink with a ``/var/ri-N.l-L1`` suffix, an end time before the
start, and a mix of jazz, dance classes and private parties. Dates are
relative to today in LA time.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.mayflower_club import MayflowerClubScraper, parse_lenient_datetime

LA = ZoneInfo('America/Los_Angeles')


def _day(days):
    return (datetime.now(LA) + timedelta(days=days)).date()


def _stamp(days, hh=19, mm=30, offset='-8:00'):
    d = _day(days)
    return f'{d.year}-{d.month}-{d.day}T{hh}:{mm:02d}{offset}'


def _expected_local(days, hh=19, mm=30):
    d = _day(days)
    return datetime(d.year, d.month, d.day, hh, mm)


def _node(title, days, url=None, description='', status='EventScheduled', end=None, start=None):
    return {
        '@context': 'https://schema.org',
        '@type': 'Event',
        'eventStatus': f'https://schema.org/{status}',
        'name': title,
        'url': url or f'https://mayflowerclub.com/events/{title.lower().replace(" ", "-")}/',
        'startDate': start or _stamp(days),
        'endDate': end or _stamp(days, 22, 0),
        'image': '',
        'description': description or title,
    }


def _page(nodes):
    blocks = ''.join(
        f'<script type="application/ld+json">{json.dumps(n)}</script>' for n in nodes
    )
    return f'<html><head>{blocks}</head><body></body></html>'


def _scrape(nodes=None, html=None):
    scraper = MayflowerClubScraper()
    page = html if html is not None else _page(nodes or [])
    scraper.fetch_page = lambda url, retry=3: page
    return scraper.scrape()


@pytest.mark.unit
def test_lenient_datetime_parsing():
    # Any offset is ignored: the wall clock is returned as naive LA time.
    assert parse_lenient_datetime('2026-12-2T19:30-8:00') == datetime(2026, 12, 2, 19, 30)
    assert parse_lenient_datetime('2027-1-4T9:05+5:30') == datetime(2027, 1, 4, 9, 5)
    assert parse_lenient_datetime('2026-12-02T19:30:00Z') == datetime(2026, 12, 2, 19, 30)
    assert parse_lenient_datetime('2026-12-02T19:30') == datetime(2026, 12, 2, 19, 30)
    assert parse_lenient_datetime('2027-1-1') is None  # date with no time
    assert parse_lenient_datetime('2026-13-40T10:00-8:00') is None
    assert parse_lenient_datetime('') is None and parse_lenient_datetime(None) is None


@pytest.mark.unit
def test_parses_big_band_event(mock_geocoding_service):
    (e,) = _scrape([_node('Flight 584 Big Band', 12)])

    assert e.title == 'Flight 584 Big Band'
    assert e.event_date == _expected_local(12) and e.event_date.tzinfo is None
    assert e.end_date == _expected_local(12, 22, 0)
    assert e.description == ''  # the source repeats the title; no point storing it
    assert e.category == 'Music'
    assert e.venue_name == 'The Mayflower Club'
    assert e.address == '11110 Victory Blvd, North Hollywood, CA 91606'
    assert abs(e.latitude - 34.186605) < 1e-6
    assert e.price is None and e.price_note == '' and not e.is_free
    assert e.region == 'beyond'


@pytest.mark.unit
def test_keeps_only_jazz_family_events(mock_geocoding_service):
    events = _scrape([
        _node('Flight 584 Big Band', 5),
        _node('Dixieland Sunday', 6),
        _node('Trad Jazz Afternoon', 7),
        _node('Cool Cats', 8, description='An evening of swing and jazz standards.'),
        _node('BBF Woody James Legacy Band', 8, description=''),
        _node('Private Event  |  Holiday Party', 9),
        _node('Celtic Arts Center', 10),
        _node('West Coast Swing (WCS) Class  |  TENTATIVE DATES', 11),
        _node('Christmas Choir Rehearsal', 12, description='Swing numbers rehearsal'),
    ])

    assert [e.title for e in events] == [
        'Flight 584 Big Band', 'Dixieland Sunday', 'Trad Jazz Afternoon', 'Cool Cats',
        'BBF Woody James Legacy Band',
    ]


@pytest.mark.unit
def test_summer_stamp_keeps_wall_clock_despite_fixed_winter_offset(mock_geocoding_service):
    """The site stamps -8:00 even in PDT; a 19:30 summer show must stay 19:30, not 20:30."""
    d = _day(30)
    (e,) = _scrape([_node('Summer Big Band', 30, start=f'{d.year}-{d.month}-{d.day}T19:30-8:00',
                          end=f'{d.year}-{d.month}-{d.day}T22:00-8:00')])

    assert e.event_date == datetime(d.year, d.month, d.day, 19, 30)
    assert e.end_date == datetime(d.year, d.month, d.day, 22, 0)


@pytest.mark.unit
def test_class_exclusion_ignores_hyphenated_world_class(mock_geocoding_service):
    events = _scrape([
        _node('World-Class Big Band Showcase', 5),
        _node('Big Band Dance Class', 6),
        _node('Jazz Classes with Ann', 7),
        _node('Big Band Lesson', 8),
    ])

    assert [e.title for e in events] == ['World-Class Big Band Showcase']


@pytest.mark.unit
def test_swing_dance_socials_are_dropped_but_big_band_shows_kept(mock_geocoding_service):
    events = _scrape([
        _node('WCS Social Night', 5, description='West Coast Swing dancing'),
        _node('Swing Dance Social', 6),
        _node('Lindy Hop Swing Social', 7),
        _node('Saturday Night Social Dance', 8, description='Live swing music'),
        _node('Big Band Swing Dance Night', 9),
        _node('Flight 584 Big Band', 10, description='Swing and dance the night away'),
    ])

    assert [e.title for e in events] == [
        'Big Band Swing Dance Night', 'Flight 584 Big Band',
    ]


@pytest.mark.unit
def test_kept_count_excludes_cancelled_and_past(mock_geocoding_service):
    scraper = MayflowerClubScraper()
    logged = []
    scraper.log = logged.append
    scraper.fetch_page = lambda url, retry=3: _page([
        _node('Live Big Band', 4),
        _node('Past Big Band', -6),
        _node('Cancelled Big Band', 5, status='EventCancelled'),
        _node('Celtic Arts Center', 6),
    ])

    assert len(scraper.scrape()) == 1
    assert any('kept 1 upcoming, dropped 1' in line for line in logged)


@pytest.mark.unit
def test_recurring_occurrences_stay_distinct(mock_geocoding_service):
    base = 'https://mayflowerclub.com/events/flight-584-big-band/'
    events = _scrape([
        _node('Flight 584 Big Band', 3, url=base),
        _node('Flight 584 Big Band', 17, url=base + 'var/ri-1.l-L1'),
        _node('Flight 584 Big Band', 31, url=base + 'var/ri-2.l-L1'),
    ])

    urls = [e.url for e in events]
    assert len(set(urls)) == 3
    assert all(u.startswith(base + '#') and '/var/' not in u for u in urls)
    # The fragment is the source's own wall clock, minute precision.
    assert urls[0] == f'{base}#{_day(3).year}-{_day(3).month:02d}-{_day(3).day:02d}T19:30'


@pytest.mark.unit
def test_skips_past_cancelled_dateless_and_bad_end(mock_geocoding_service):
    events = _scrape([
        _node('Past Big Band', -6),
        _node('Cancelled Big Band', 4, status='EventCancelled'),
        _node('Date Only Jazz', 5, start=f'{_day(5).year}-{_day(5).month}-{_day(5).day}'),
        _node('Backwards Jazz', 6, end=_stamp(6, 12, 30)),
    ])

    assert [e.title for e in events] == ['Backwards Jazz']
    assert events[0].end_date is None  # end before start is dropped, not stored


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _scrape([]) == []
    assert _scrape(html='<html><body>Hello</body></html>') == []
    assert _scrape(html='<script type="application/ld+json">{not json</script>') == []
    scraper = MayflowerClubScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
