"""
Unit tests for the Saban Theatre scraper.

Fully offline: fetch_page is replaced with a hand-built listing page holding
schema.org Event JSON-LD blocks. The blocks copy the site's quirks: unpadded
month/day/hour in startDate, a fixed "-8:00" offset even in summer, a 23:00
placeholder endDate, and show/price details only in the description text.
"""
import json
from datetime import datetime, timedelta

import pytest

from src.scrapers.saban_theatre import SabanTheatreScraper


def _future(days=20, hour=18):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def _unpadded(dt, offset='-8:00'):
    """The site's format: 2027-1-5T9:00-8:00 (no zero padding, constant offset)."""
    return f'{dt.year}-{dt.month}-{dt.day}T{dt.hour}:{dt.minute:02d}{offset}'


def _ld(name, start, description='', status='EventScheduled', slug=None, **extra):
    obj = {
        '@context': 'https://schema.org',
        '@type': 'Event',
        'eventStatus': f'https://schema.org/{status}',
        'name': name,
        'url': f'https://wheremusicmeetsthesoul.com/events/{slug or name.lower().replace(" ", "-")}/',
        'startDate': _unpadded(start),
        'endDate': _unpadded(start.replace(hour=23)),
        'image': 'https://wheremusicmeetsthesoul.com/wp-content/uploads/poster.jpg',
        'description': description,
        'location': [{'@type': 'Place', 'name': 'The Saban Theatre - Beverly Hills'}],
    }
    obj.update(extra)
    return obj


def _page(*objs):
    blocks = ''.join(
        f'<script type="application/ld+json">{json.dumps(o)}</script>' for o in objs
    )
    return f'<html><head>{blocks}</head><body></body></html>'


def _run(html):
    scraper = SabanTheatreScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parse_show_time_price_and_fields(mock_geocoding_service):
    doors = _future(hour=18)
    desc = (
        'Tony Hadley &amp; band. March 7, 2027 Doors 6pm. Headliner 8:00pm. '
        '$25 &#8211; $185 + applicable fees. Under 18 must be accompanied.'
    )

    events = _run(_page(_ld('Tony Hadley', doors, desc)))

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Tony Hadley'
    # startDate is the doors time; the stated show time wins, in LA-local naive.
    assert e.event_date == doors.replace(hour=20) and e.event_date.tzinfo is None
    assert e.end_date is None  # the 23:00 endDate is a placeholder
    assert e.description.startswith('Doors 6pm. Tony Hadley & band.')
    assert e.price == 25.0 and e.price_note == '$25–$185'
    assert e.url == 'https://wheremusicmeetsthesoul.com/events/tony-hadley/'
    assert e.image_url.endswith('poster.jpg')
    assert e.category == 'Music'
    assert e.venue_name == 'The Saban Theatre'
    assert e.address == '8440 Wilshire Blvd, Beverly Hills, CA 90211'
    assert e.region == 'westside'  # Beverly Hills is inside the Westside box


@pytest.mark.unit
def test_price_after_a_long_bio_is_still_read(mock_geocoding_service):
    bio = 'A long artist biography sentence. ' * 25  # past the 600-character cut
    events = _run(_page(_ld('Long Bio Show', _future(hour=19), bio + 'Tickets $49 / $129.')))

    (e,) = events
    assert e.price == 49.0 and e.price_note == '$49–$129'
    assert e.description.endswith('…')


@pytest.mark.unit
def test_unpadded_date_and_bogus_summer_offset(mock_geocoding_service):
    """A single-digit month/day/hour parses; the constant -8:00 offset is ignored."""
    when = datetime(datetime.now().year + 1, 7, 4, 9, 30)
    events = _run(_page(_ld('Summer Show', when, 'Doors 8:30am. Show 9:30am.')))

    assert [e.event_date for e in events] == [when]


@pytest.mark.unit
def test_without_stated_show_time_the_start_date_is_used(mock_geocoding_service):
    start = _future(hour=19)

    events = _run(_page(_ld('Plain Show', start, 'A good night out. $140 + applicable fees')))

    e = events[0]
    assert e.event_date == start
    assert e.description == 'A good night out. $140 + applicable fees'
    assert e.price == 140.0 and e.price_note == ''


@pytest.mark.unit
def test_rescheduled_cancelled_and_past_are_dropped(mock_geocoding_service):
    page = _page(
        _ld('Moved Show', _future(10), status='EventRescheduled'),
        _ld('Cancelled Show', _future(11), status='EventCancelled'),
        _ld('Old Show', _future(-5)),
        _ld('New Date Show', _future(30)),
    )

    assert [e.title for e in _run(page)] == ['New Date Show']


@pytest.mark.unit
def test_same_url_for_two_showtimes_gets_distinct_fragments(mock_geocoding_service):
    matinee = _future(hour=14)
    evening = _future(hour=18)
    page = _page(
        _ld('Whiplash in Concert - Matinee', matinee, slug='whiplash'),
        _ld('Whiplash in Concert - Evening', evening, slug='whiplash'),
    )

    first, second = _run(page)

    assert first.url == 'https://wheremusicmeetsthesoul.com/events/whiplash/'
    assert second.url == f'https://wheremusicmeetsthesoul.com/events/whiplash/#{evening:%Y-%m-%dT%H:%M}'


@pytest.mark.unit
def test_comedy_title_is_categorised_as_comedy(mock_geocoding_service):
    events = _run(_page(_ld('GenX Takeover Comedy Tour', _future())))

    assert events[0].category == 'Comedy'


@pytest.mark.unit
def test_undated_event_is_skipped(mock_geocoding_service):
    page = _page(_ld('No Date', _future(), startDate='soon'), _ld('Dated', _future(12)))

    assert [e.title for e in _run(page)] == ['Dated']


@pytest.mark.unit
@pytest.mark.parametrize('html', [
    None,
    '',
    '<html><body>Nothing here</body></html>',
    '<html><script type="application/ld+json">{not json</script></html>',
    '<html><script type="application/ld+json">{"@type": "Organization"}</script></html>',
])
def test_unrecognised_or_empty_page_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []
