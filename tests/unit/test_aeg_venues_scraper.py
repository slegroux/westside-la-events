"""
Unit tests for the AEG / Goldenvoice venue scrapers (Roxy, El Rey, Fonda, Novo).

Fully offline: fetch_json is replaced with a hand-built copy of the venue's
public events.json feed. Dates are generated relative to today and written as
LA-local naive strings, exactly as the feed does, so nothing depends on PST/PDT.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.aeg_venues import (
    AEGVenueScraper,
    ElReyTheatreScraper,
    FondaTheatreScraper,
    TheNovoScraper,
    TheRoxyScraper,
)


def _future(days=10, hour=20):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def _item(event_id, headliner, start, status='Buy Tickets', **extra):
    item = {
        'eventId': str(event_id),
        'active': True,
        'title': {
            'headlinersText': headliner,
            'supportingText': 'with Margot Sinclair',
            'presentedByText': 'Goldenvoice presents',
            'tour': 'COULD YOU KEEP IT DARK? TOUR',
        },
        'age': 'All Ages',
        'eventDateTime': start.isoformat(),
        'doorDateTime': (start - timedelta(hours=1)).isoformat(),
        'ticketing': {
            'status': status,
            'url': f'https://www.axs.com/events/{event_id}/short',
            'eventUrl': f'https://www.axs.com/events/{event_id}/a-show-tickets',
        },
        'ticketPriceLow': '$0',
        'ticketPriceHigh': '$0',
        'bio': '<p>A band &amp; their <b>story</b>.</p>',
        'media': {
            '1': {'width': 318, 'height': 187, 'file_name': 'https://img.example/small.jpg'},
            '86': {'width': 1200, 'height': 628, 'file_name': 'https://img.example/wide.jpg'},
            '2': {'width': 238, 'height': 140, 'file_name': 'https://img.example/tiny.jpg'},
        },
    }
    item.update(extra)
    return item


def _run(scraper_cls, items):
    scraper = scraper_cls()
    captured = {}

    def fetch_json(url, json_body=None, headers=None, method='POST', retry=2):
        captured['url'] = url
        captured['method'] = method
        return {'meta': {'total': len(items)}, 'events': items}

    scraper.fetch_json = fetch_json
    events = scraper.scrape()
    return events, captured


@pytest.mark.unit
def test_parse_event_fields(mock_geocoding_service):
    start = _future()
    events, called = _run(TheRoxyScraper, [_item(1598832, 'THE KILANS', start)])

    assert called['url'] == 'https://aegwebprod.blob.core.windows.net/json/events/81/events.json'
    assert called['method'] == 'GET'
    assert len(events) == 1
    e = events[0]
    assert e.title == 'THE KILANS'
    assert e.event_date == start and e.event_date.tzinfo is None
    assert e.end_date is None
    assert e.url == 'https://www.axs.com/events/1598832/a-show-tickets'
    assert e.image_url == 'https://img.example/wide.jpg'
    assert e.category == 'Music'
    assert e.venue_name == 'The Roxy'
    assert e.address == '9009 W Sunset Blvd, West Hollywood, CA 90069'
    assert abs(e.latitude - 34.0908951) < 1e-6
    doors = (start - timedelta(hours=1)).strftime('%-I:%M %p')
    assert e.description.startswith(
        f'with Margot Sinclair. Tour: COULD YOU KEEP IT DARK? TOUR. Doors {doors}. '
        'All Ages. Goldenvoice presents\n'
    )
    assert e.description.endswith('A band & their story.')


@pytest.mark.unit
def test_zero_price_is_unknown_and_stated_range_is_kept(mock_geocoding_service):
    unknown = _item(1, 'No Price Band', _future(5))
    ranged = _item(2, 'Priced Band', _future(6), ticketPriceLow='$25', ticketPriceHigh='$35')
    single = _item(3, 'Flat Band', _future(7), ticketPriceLow='$20', ticketPriceHigh='$20')

    events, _ = _run(TheRoxyScraper, [unknown, ranged, single])
    by_title = {e.title: e for e in events}

    assert by_title['No Price Band'].price is None
    assert by_title['No Price Band'].price_note == ''
    assert not by_title['No Price Band'].is_free
    assert by_title['Priced Band'].price == 25.0
    assert by_title['Priced Band'].price_note == '$25–$35'
    assert by_title['Flat Band'].price == 20.0
    assert by_title['Flat Band'].price_note == ''


@pytest.mark.unit
def test_cancelled_and_past_dropped_coming_soon_kept(mock_geocoding_service):
    items = [
        _item(1, 'Cancelled Band', _future(5), status='Cancelled'),
        _item(2, 'Past Band', _future(-3)),
        _item(3, 'Soon Band', _future(40), status='Coming Soon'),
        _item(4, 'Undated Band', _future(5), eventDateTime=None),
    ]

    events, _ = _run(FondaTheatreScraper, items)

    assert [e.title for e in events] == ['Soon Band']


@pytest.mark.unit
def test_duplicate_event_id_and_missing_headliner(mock_geocoding_service):
    start = _future()
    items = [
        _item(7, 'Same Band', start),
        _item(7, 'Same Band', start),
        {**_item(8, '', start), 'title': {'headlinersText': None, 'eventTitleText': 'Fallback Title'}},
        {**_item(9, '', start), 'title': {}},
    ]

    events, _ = _run(TheNovoScraper, items)

    assert sorted(e.title for e in events) == ['Fallback Title', 'Same Band']


@pytest.mark.unit
@pytest.mark.parametrize('payload', [None, {}, {'events': None}, {'meta': {}}, {'events': []}])
def test_unrecognised_or_empty_feed_returns_nothing(mock_geocoding_service, payload):
    scraper = ElReyTheatreScraper()
    scraper.fetch_json = lambda *a, **k: payload

    assert scraper.scrape() == []


@pytest.mark.unit
def test_one_parser_four_venues_with_own_site_ids_and_region(mock_geocoding_service):
    expected = [
        (TheRoxyScraper, 81, 'The Roxy', 'beyond'),
        (ElReyTheatreScraper, 25, 'El Rey Theatre', 'westside'),
        (FondaTheatreScraper, 18, 'Fonda Theatre', 'beyond'),
        (TheNovoScraper, 17, 'The Novo', 'beyond'),
    ]
    for cls, site_id, name, region in expected:
        assert issubclass(cls, AEGVenueScraper)
        events, called = _run(cls, [_item(site_id, 'Band', _future())])
        assert called['url'].endswith(f'/json/events/{site_id}/events.json')
        assert events[0].venue_name == name
        assert events[0].source == name
        assert events[0].region == region
