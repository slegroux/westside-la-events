"""
Unit tests for the LA County Library (Communico) scraper.

Fully offline: fetch_json is monkeypatched with a few hand-written rows shaped
like the calendar page's own `eeventcaldata` response. Dates are relative to
today.
"""
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from src.scrapers.lacounty_library import BRANCHES, LACountyLibraryScraper
from src.utils.geo_filter import validate_event_location


def _day(days, hour=11):
    return (datetime.now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _row(event_id, title, start, location='Culver City Julian Dixon Library', **extra):
    row = {
        'id': event_id, 'title': title,
        'description': 'Fun for all &amp; ages.',
        'event_start': f'{start:%Y-%m-%d %H:%M:%S}',
        'event_end': f'{start + timedelta(hours=1):%Y-%m-%d %H:%M:%S}',
        'location': location, 'url': f'https://visit.lacountylibrary.org/event/{event_id}',
        'image': 'Story Time.jpg', 'registration_cost': '0', 'changed': None,
        'event_type': 'INPERSON',
    }
    row.update(extra)
    return row


def _run(payload):
    scraper = LACountyLibraryScraper()
    calls = []

    def fake_fetch_json(url, json_body=None, headers=None, method='POST', retry=2):
        calls.append((url, method))
        return payload

    scraper.fetch_json = fake_fetch_json
    return scraper.scrape(), calls


@pytest.mark.unit
def test_parses_branch_program_with_venue_image_and_free_flag(mock_geocoding_service):
    start = _day(3)
    events, calls = _run([_row('17001', 'Baby Storytime', start)])

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Baby Storytime'
    assert e.event_date == start and e.end_date == start + timedelta(hours=1)
    assert e.venue_name == 'Culver City Julian Dixon Library'
    assert e.address == '4975 Overland Ave, Culver City, CA 90230'
    assert (e.latitude, e.longitude) == BRANCHES['Culver City Julian Dixon Library'][1:]
    assert e.url == 'https://visit.lacountylibrary.org/event/17001'
    assert e.image_url == 'https://static.libnet.info/images/events/lacountylibrary/Story%20Time.jpg'
    assert e.description == 'Fun for all & ages.'
    assert e.is_free is True and e.price_note == '' and e.region == 'westside'
    assert len(calls) == 1 and calls[0][1] == 'GET'


@pytest.mark.unit
def test_request_asks_for_30_days_from_today_without_credentials(mock_geocoding_service):
    _, calls = _run([])
    query = parse_qs(urlparse(calls[0][0]).query)
    req = json.loads(query['req'][0])

    assert urlparse(calls[0][0]).path == '/eeventcaldata'
    assert req['date'] == datetime.now().strftime('%Y-%m-%d') and req['days'] == 30
    assert set(query) == {'event_type', 'req'}


@pytest.mark.unit
def test_keeps_only_configured_branches(mock_geocoding_service):
    rows = [_row(str(i), f'Program {i}', _day(2 + i), location=loc)
            for i, loc in enumerate(['West Hollywood Library', 'Hawthorne Library',
                                     'Malibu Library', 'East Los Angeles Library',
                                     'Not A Branch'])]
    events, _ = _run(rows)

    assert {e.venue_name for e in events} == {'West Hollywood Library', 'Malibu Library'}


@pytest.mark.unit
def test_drops_past_closed_cancelled_and_undated(mock_geocoding_service):
    now = datetime.now()
    rows = [
        _row('1', 'Earlier Today', now - timedelta(hours=5)),
        _row('2', 'Library Closed for Holiday', _day(2)),
        _row('3', 'Cancelled Craft', _day(3), changed='1'),
        _row('4', 'Rescheduled Talk', _day(4), changed='3', new_event_id='99'),
        _row('5', 'No Start', _day(5), event_start=None),
        _row('6', '', _day(6)),
        _row('7', 'Keeper', _day(7)),
    ]
    events, _ = _run(rows)

    assert [e.title for e in events] == ['Keeper']


@pytest.mark.unit
def test_paid_or_unstated_cost_is_not_marked_free(mock_geocoding_service):
    rows = [_row('1', 'Paid Class', _day(2), registration_cost='5'),
            _row('2', 'Unknown Cost', _day(3), registration_cost=None)]
    events, _ = _run(rows)

    assert [e.is_free for e in events] == [False, False]


@pytest.mark.unit
@pytest.mark.parametrize('payload', [[], None, {'error': 'nope'}, 'not json'])
def test_empty_or_unrecognised_response_returns_nothing(payload, mock_geocoding_service):
    assert _run(payload)[0] == []


@pytest.mark.unit
@pytest.mark.parametrize('branch', sorted(BRANCHES))
def test_every_branch_belongs_on_the_westside_tab(branch):
    """The scraper is one Westside-tab source, so each branch must pass the
    same location check create_event applies. A branch that fails it must move
    to a REGION = 'beyond' subclass rather than silently lose its events."""
    address, lat, lng = BRANCHES[branch]
    ok, reason = validate_event_location(latitude=lat, longitude=lng, address=address, venue_name=branch)
    assert ok, f"{branch} ({lat}, {lng}) fails the Westside check: {reason}"
    assert LACountyLibraryScraper.REGION == 'westside'
