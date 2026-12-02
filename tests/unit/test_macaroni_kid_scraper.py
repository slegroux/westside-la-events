"""
Unit tests for the Macaroni Kid Santa Monica scraper (Yodel events widget).

Offline: fetch_page serves a page whose ``data-initial-state`` holds the first
page of events, and fetch_json serves the widget's later pages. Instants are
built from LA-local times with zoneinfo, relative to today.
"""
import json
from datetime import timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.macaroni_kid import MacaroniKidSantaMonicaScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')
BRENTWOOD = ('Los Angeles Public Library - Donald Bruce Kaufman - Brentwood Branch Library',
             '11820 San Vicente Blvd, Los Angeles, CA 90049, USA', (-118.4687407, 34.052665))
PASADENA = ('Pasadena Kids', '300 E Green St, Pasadena, CA 91101, USA', (-118.1445, 34.1456))
SKIRBALL = ('Skirball Cultural Center', '2701 N Sepulveda Blvd, Los Angeles, CA 90049, USA', (-118.4791636, 34.1249571))


def _iso(dt):
    return dt.replace(tzinfo=LA).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def _day(days, hour=11):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _event(title, start, end=None, place=BRENTWOOD, date_only=False, url=None, pricing=None,
           cancelled=None, masked=False, eid=None):
    org, address, coords = place
    return {
        '_id': eid or title, 'event_id': eid or title,
        'content': {'event_name': title, 'description': '<p>Stories &amp; songs.</p>',
                    'media': {'final_image_url': 'https://img.example/k.jpg'},
                    'urls': [{'type': 'website', 'value': url or f'https://www.lapl.org/events/{title.lower().replace(" ", "-")}'}]},
        'dateTime': {'start_dt': _iso(start), 'end_dt': _iso(end) if end else _iso(start),
                     'isEndDateMissing': end is None, 'dateOnly': date_only, 'all_day': False},
        'location': {'full': address, 'geolocation': {'type': 'Point', 'coordinates': list(coords)}},
        'is_location_masked': masked,
        'organizer': {'organization_name': org},
        'pricing': pricing, 'cancelled': cancelled,
    }


def _page(events, has_more=False):
    state = {'events': events, 'hasMore': has_more, 'nextPageCursor': 'CUR' if has_more else None}
    return ("<html><body><script data-widget-id='W1' data-initial-state='"
            + escape(json.dumps(state), quote=True) + "'></script></body></html>")


def _run(first, later=(), has_more=False):
    s = MacaroniKidSantaMonicaScraper()
    s.fetch_page = lambda url, retry=3: _page(first, has_more=has_more)
    calls = []

    def fetch_json(url, json_body=None, headers=None, method='POST', retry=2):
        calls.append((url, method))
        page = later[len(calls) - 1] if len(calls) <= len(later) else []
        more = len(calls) < len(later)
        return {'events': page, 'hasMore': more, 'nextPageCursor': 'C%d' % len(calls) if more else None}

    s.fetch_json = fetch_json
    return s.scrape(), calls


@pytest.mark.unit
def test_timed_event_has_its_place_clock_url_and_family_category():
    start = _day(3)
    events, _ = _run([_event('Toddler Storytime', start, start + timedelta(minutes=45))])
    e = events[0]
    assert (e.event_date, e.end_date) == (start, start + timedelta(minutes=45))
    assert e.venue_name.endswith('Brentwood Branch Library')
    assert e.address == '11820 San Vicente Blvd, Los Angeles, CA 90049, USA'
    assert (e.latitude, e.longitude) == (34.052665, -118.4687407)
    assert e.url == f"https://www.lapl.org/events/toddler-storytime#{start:%Y-%m-%dT%H:%M}"
    assert e.category == 'Family' and e.region == 'westside'
    assert e.description == 'Stories & songs.'
    assert e.image_url == 'https://img.example/k.jpg'


@pytest.mark.unit
def test_a_series_sharing_one_link_stays_one_event_per_date():
    a, b = _day(3), _day(10)
    link = 'https://www.lapl.org/events/read-with-star'
    events, _ = _run([_event('Read With STAR', a, url=link, eid='1'), _event('Read With STAR', b, url=link, eid='2')])
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_eventbrite_ticket_pages_keep_their_bare_url():
    url = 'https://www.eventbrite.com/e/snowdrop-village-tickets-2004500701558'
    events, _ = _run([_event('Snowdrop Village', _day(4), url=url)])
    assert events[0].url == url


@pytest.mark.unit
def test_skip_list_cancelled_masked_and_out_of_area_items_are_dropped():
    events, _ = _run([
        _event('Amphitheater Happenings', _day(2), place=SKIRBALL, eid='s'),
        _event('Comedy at The Crow', _day(2), place=('Comedy at The Crow', '2525 Michigan Ave, Santa Monica, CA 90404, USA', (-118.4741, 34.0292)), eid='c'),
        _event('Called off', _day(2), cancelled={'reason': 'x'}, eid='x'),
        _event('Hidden place', _day(2), masked=True, eid='m'),
        _event('Pasadena story hour', _day(2), place=PASADENA, eid='p'),
        _event('Kept', _day(2), eid='k'),
    ])
    assert [e.title for e in events] == ['Kept']


@pytest.mark.unit
def test_multi_day_and_date_only_items_have_no_invented_clock():
    run_start, run_end = _day(2, hour=0), _day(9, hour=0)
    only = _day(4, hour=0)
    events, _ = _run([
        _event('Kids Club', run_start, run_end, date_only=True, eid='run'),
        _event('Family Art Studio', only, only + timedelta(hours=1), date_only=True, eid='only'),
    ])
    by_title = {e.title: e for e in events}
    assert by_title['Kids Club'].event_date == run_start
    assert by_title['Kids Club'].end_date == run_end.replace(hour=23, minute=59)
    assert by_title['Family Art Studio'].event_date == only
    assert by_title['Family Art Studio'].end_date is None or by_title['Family Art Studio'].end_date.date() == only.date()


@pytest.mark.unit
def test_past_events_are_dropped():
    events, _ = _run([_event('Yesterday', _day(-2)), _event('Tomorrow', _day(1))])
    assert [e.title for e in events] == ['Tomorrow']


@pytest.mark.unit
def test_prices():
    events, _ = _run([
        _event('Free one', _day(2), pricing={'is_free': True}, eid='f'),
        _event('Range', _day(2), pricing={'is_free': False, 'amount_min': 15, 'amount_max': 17.5}, eid='r'),
        _event('Single', _day(2), pricing={'is_free': False, 'amount_min': 9, 'amount_max': 9}, eid='s'),
        _event('Unknown', _day(2), pricing=None, eid='u'),
    ])
    by_title = {e.title: e for e in events}
    assert by_title['Free one'].is_free is True and by_title['Free one'].price_note == ''
    assert (by_title['Range'].price, by_title['Range'].price_note) == (15.0, '$15–$17.50')
    assert by_title['Single'].price_note == '$9'
    assert (by_title['Unknown'].price, by_title['Unknown'].price_note, by_title['Unknown'].is_free) == (None, '', False)


@pytest.mark.unit
def test_later_pages_come_from_the_widget_api_and_paging_stops_past_the_horizon():
    page2 = [_event('Page two', _day(6), eid='p2')]
    page3 = [_event('Far away', _day(60), eid='p3')]
    page4 = [_event('Never fetched', _day(61), eid='p4')]
    events, calls = _run([_event('Page one', _day(1), eid='p1')], later=(page2, page3, page4), has_more=True)
    assert [e.title for e in events] == ['Page one', 'Page two', 'Far away']
    assert len(calls) == 2
    assert calls[0] == ('https://events.yodel.today/api/widget/W1/events?page=2&pageCursor=CUR', 'GET')
    assert calls[1][0].endswith('page=3&pageCursor=C1')


@pytest.mark.unit
def test_page_without_embedded_data_returns_nothing():
    s = MacaroniKidSantaMonicaScraper()
    s.fetch_page = lambda url, retry=3: '<html><body>Events</body></html>'
    assert s.scrape() == []
    s.fetch_page = lambda url, retry=3: None
    assert s.scrape() == []
