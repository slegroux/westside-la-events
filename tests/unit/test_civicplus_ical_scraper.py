"""
Unit tests for the shared CivicPlus iCal scraper (Beverly Hills, Inglewood, Malibu).

Fully offline: fetch_page is monkeypatched with small hand-written feeds in the
shape CivicPlus serves, and geocoding returns a fixed in-area point. Dates are
relative to today.
"""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from src.scrapers.civicplus_ical import (
    BeverlyHillsScraper, InglewoodScraper, MalibuScraper,
)

BH = 'https://www.beverlyhills.org'
ING = 'https://www.cityofinglewood.org'
MAL = 'https://www.malibucity.org'


def _day(days, hour=None):
    d = (datetime.now() + timedelta(days=days)).replace(minute=0, second=0, microsecond=0)
    return d.replace(hour=hour) if hour is not None else d


def _vevent(uid, title, start, end=None, location=' - ', description='', all_day=False):
    if all_day:
        times = [f'DTSTART;VALUE=DATE:{start:%Y%m%d}', f'DTEND;VALUE=DATE:{start:%Y%m%d}']
    else:
        end = end or start + timedelta(hours=1)
        times = [f'DTSTART;TZID=America/Los_Angeles:{start:%Y%m%dT%H%M%S}',
                 f'DTEND;TZID=America/Los_Angeles:{end:%Y%m%dT%H%M%S}']
    return '\r\n'.join([
        'BEGIN:VEVENT', f'DESCRIPTION:{description}', *times,
        f'LOCATION:{location}', 'SEQUENCE:0', f'SUMMARY:{title}', f'UID:{uid}',
        'URL:/common/modules/iCalendar/iCalendar.aspx?feed=calendar&catID=14', 'END:VEVENT',
    ])


def _feed(*vevents):
    return '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', *vevents, 'END:VCALENDAR'])


def _run(cls, feeds):
    """Run `cls` with {catID: feed text}; returns (events, fetched urls)."""
    scraper = cls()
    scraper.geocoding_service = SimpleNamespace(geocode_with_fallback=lambda a, venue_name=None: (34.07, -118.40))
    fetched = []

    def fake_fetch(url, retry=3):
        fetched.append(url)
        return feeds.get(int(url.split('catID=')[1].split('&')[0]))

    scraper.fetch_page = fake_fetch
    return scraper.scrape(), fetched


@pytest.mark.unit
def test_parses_timed_event_location_url_and_description(mock_geocoding_service):
    start = _day(5, 18)
    feed = _feed(_vevent(
        '3308', 'Greystone in the Movies | The Holiday', start,
        location='Greystone Mansion &amp; Gardens - 905 Loma Vista Drive  Beverly Hills CA 90210',
        description=f'Films with a connection to Greystone. {BH}/calendar.aspx?EID=3308'))
    events, _ = _run(BeverlyHillsScraper, {14: feed})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Greystone in the Movies | The Holiday'
    assert e.event_date == start and e.end_date == start + timedelta(hours=1)
    assert e.venue_name == 'Greystone Mansion & Gardens'
    assert e.address == '905 Loma Vista Drive, Beverly Hills CA 90210'
    assert e.url == f'{BH}/calendar.aspx?EID=3308'
    assert e.description == 'Films with a connection to Greystone.'
    assert e.price_note == '' and e.region == 'westside'


@pytest.mark.unit
def test_beverly_hills_reads_city_and_library_categories(mock_geocoding_service):
    feeds = {
        14: _feed(_vevent('1', 'Farmers Market', _day(3, 8))),
        25: _feed(_vevent('2', 'Storytime', _day(4, 10),
                          location="Children's Library Little Theater - 444 North Rexford Drive  Beverly Hills CA 90210")),
    }
    events, fetched = _run(BeverlyHillsScraper, feeds)

    assert [e.title for e in events] == ['Farmers Market', 'Storytime']
    assert [u.split('catID=')[1].split('&')[0] for u in fetched] == ['14', '25']


@pytest.mark.unit
def test_blank_venue_falls_back_to_default_and_hyphen_only_location(mock_geocoding_service):
    feed = _feed(
        _vevent('3', "Beverly Hills Farmers' Market", _day(2, 8),
                location='- 9300 Block of Civic Center Drive   Beverly Hills CA 90210'),
        _vevent('4', 'Town Hall', _day(3, 18), location='-'),
    )
    events, _ = _run(BeverlyHillsScraper, {14: feed})

    market, hall = events
    assert market.venue_name == 'City of Beverly Hills'
    assert market.address == '9300 Block of Civic Center Drive, Beverly Hills CA 90210'
    assert hall.venue_name == 'City of Beverly Hills' and hall.address == 'Beverly Hills, CA 90210'


@pytest.mark.unit
def test_drops_past_beyond_horizon_closures_holidays_and_online(mock_geocoding_service):
    feed = _feed(
        _vevent('10', 'Yesterday Concert', _day(-1, 18)),
        _vevent('11', 'Far Future Fair', _day(BeverlyHillsScraper.HORIZON_DAYS + 5, 10)),
        _vevent('12', 'Library closed', _day(6), all_day=True, location=' - 444 N. Rexford Drive  Beverly Hills CA 90210'),
        _vevent('13', 'Christmas Day', _day(7), all_day=True),
        _vevent('14', 'Virtual Author Talk: Epic Romantasy', _day(8, 16)),
        _vevent('15', 'Keeper', _day(9, 12)),
    )
    events, _ = _run(BeverlyHillsScraper, {14: feed})

    assert [e.title for e in events] == ['Keeper']


@pytest.mark.unit
def test_event_still_under_way_is_kept(mock_geocoding_service):
    now = datetime.now()
    feed = _feed(_vevent('20', 'All Day Fair', now - timedelta(hours=2), end=now + timedelta(hours=2)))
    events, _ = _run(BeverlyHillsScraper, {14: feed})

    assert [e.title for e in events] == ['All Day Fair']


@pytest.mark.unit
def test_inglewood_strips_title_suffix_and_reads_time_from_title(mock_geocoding_service):
    branch = '<p>Crenshaw-Imperial Branch</p> - 11141 Crenshaw Blvd.  Inglewood CA 90303'
    feed = _feed(
        _vevent('30', 'Storytime and Little Crafters — Crenshaw-Imperial Branch — 11:00 AM',
                _day(4), all_day=True, location=branch),
        _vevent('31', 'Tech Tips — Crenshaw-Imperial Branch — (All Day)',
                _day(5, 10), end=_day(5, 18), location=branch),
        _vevent('32', 'Santa Visit — Morningside Park Branch — 3:30 PM - 5:30 PM',
                _day(6), all_day=True, location=branch),
    )
    events, _ = _run(InglewoodScraper, {23: feed})
    by_title = {e.title: e for e in events}

    story = by_title['Storytime and Little Crafters']
    assert (story.event_date.hour, story.event_date.minute) == (11, 0) and story.end_date is None
    assert story.venue_name == 'Crenshaw-Imperial Branch'
    assert story.address == '11141 Crenshaw Blvd., Inglewood CA 90303'
    tips = by_title['Tech Tips']
    assert (tips.event_date.hour, tips.end_date.hour) == (10, 18)
    santa = by_title['Santa Visit']
    assert (santa.event_date.hour, santa.event_date.minute) == (15, 30)
    assert (santa.end_date.hour, santa.end_date.minute) == (17, 30)


@pytest.mark.unit
def test_inglewood_folds_daily_all_day_entries_into_one_span(mock_geocoding_service):
    title = 'Winter Reading Club — Inglewoood Public Libraries '
    loc = r'<p>Inglewood Public Libraries&nbsp\;</p> -     '
    feed = _feed(
        _vevent('40', title, _day(-2), all_day=True, location=loc),   # already started: skipped
        *[_vevent(str(41 + i), title, _day(3 + i), all_day=True, location=loc) for i in range(3)],
    )
    events, _ = _run(InglewoodScraper, {23: feed})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Winter Reading Club'
    assert e.event_date.date() == _day(3).date() and e.end_date.date() == _day(5).date()
    assert e.event_date.hour == 0
    assert e.url == f'{ING}/calendar.aspx?EID=41'
    assert e.venue_name == 'Inglewood Public Libraries' and e.address == 'Inglewood, CA 90301'


@pytest.mark.unit
def test_inglewood_drops_closure_notices(mock_geocoding_service):
    feed = _feed(
        _vevent('50', 'Libraries Closed — Inglewood Public Libraries', _day(3), all_day=True),
        _vevent('51', 'Holiday Closure', _day(4), all_day=True),
        _vevent('52', 'Book Club — Main Library — 4:00 PM', _day(5), all_day=True),
    )
    events, _ = _run(InglewoodScraper, {23: feed})

    assert [e.title for e in events] == ['Book Club']


@pytest.mark.unit
def test_inglewood_suffixed_holiday_closures_are_dropped(mock_geocoding_service):
    """The live titles: the "Closed" is in the suffix that is stripped from titles."""
    loc = 'Inglewood Public Libraries - Inglewood CA'
    feed = _feed(
        _vevent('60', "New Year\u2019s Day \u2014 Inglewood Libraries Closed",
                _day(3), all_day=True, location=loc),
        _vevent('61', 'Christmas Eve Day \u2014 Inglewood Libraries Closed',
                _day(4), all_day=True, location=loc),
        _vevent('62', 'Story Time \u2014 Main Library \u2014 10:00 AM',
                _day(5), all_day=True, location=loc),
    )
    events, _ = _run(InglewoodScraper, {23: feed})
    assert [e.title for e in events] == ['Story Time']


@pytest.mark.unit
def test_folded_program_ends_on_the_last_entry_s_final_day(mock_geocoding_service):
    """A multi-day all-day entry's DTEND is exclusive: Jan 4-9 means through Jan 8."""
    title = 'Winter Reading Club \u2014 Inglewood Public Libraries'
    first, last_start = _day(3), _day(5)
    multi = '\r\n'.join([
        'BEGIN:VEVENT', 'DESCRIPTION:', f'DTSTART;VALUE=DATE:{last_start:%Y%m%d}',
        f'DTEND;VALUE=DATE:{last_start + timedelta(days=5):%Y%m%d}', 'LOCATION: - ',
        f'SUMMARY:{title}', 'UID:71', 'END:VEVENT'])
    feed = _feed(_vevent('70', title, first, all_day=True), multi)
    events, _ = _run(InglewoodScraper, {23: feed})
    (e,) = events
    assert e.event_date.date() == first.date()
    assert e.end_date.date() == (last_start + timedelta(days=4)).date()


@pytest.mark.unit
def test_malibu_reads_only_special_events_category(mock_geocoding_service):
    feed = _feed(_vevent(
        '60', 'Santa Paws ', _day(10, 10),
        location='Malibu Bluffs Park - 24250 Pacific Coast Highway  Malibu CA 90265'))
    events, fetched = _run(MalibuScraper, {43: feed})

    assert len(fetched) == 1 and 'catID=43' in fetched[0] and fetched[0].startswith(MAL)
    assert [e.title for e in events] == ['Santa Paws']
    assert events[0].venue_name == 'Malibu Bluffs Park'
    assert events[0].url == f'{MAL}/calendar.aspx?EID=60'


@pytest.mark.unit
@pytest.mark.parametrize('cls,cat', [(BeverlyHillsScraper, 14), (InglewoodScraper, 23), (MalibuScraper, 43)])
def test_empty_or_unrecognised_feed_returns_nothing(cls, cat, mock_geocoding_service):
    assert _run(cls, {cat: _feed()})[0] == []
    assert _run(cls, {cat: '<html>Not a calendar</html>'})[0] == []
    assert _run(cls, {})[0] == []


@pytest.mark.unit
def test_entry_without_start_or_uid_is_skipped(mock_geocoding_service):
    no_start = 'BEGIN:VEVENT\r\nSUMMARY:No date\r\nUID:70\r\nEND:VEVENT'
    no_uid = _vevent('', 'No id', _day(3, 10)).replace('UID:', 'X-UID:')
    events, _ = _run(MalibuScraper, {43: _feed(no_start, no_uid)})

    assert events == []
