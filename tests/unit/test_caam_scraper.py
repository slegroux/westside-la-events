"""
Unit tests for the California African American Museum scraper.

Offline: fetch_json returns a hand-built copy of the public programs feed. Dates
are relative to today.
"""
import pytest

from src.scrapers.caam import CAAMScraper
from tests.unit.museum_helpers import future


def _item(slug, title, day, start='7:00', end='9:00 p.m.', **content):
    return {
        'title': title,
        'url': f'https://caamuseum.org/programs/{slug}',
        'content': {
            'title': title,
            'date': f"{day:%A}, {day:%B} {day.day}, {day.year}",
            'start_time': start,
            'end_time': end,
            'text': 'A *great* program.',
            'category': 'Talks and Workshops',
            'virtual': '0',
            **content,
        },
        'files': [{'type': 'image', 'url': f'https://caamuseum.org/content/{slug}.jpg'}],
    }


def _run(items):
    scraper = CAAMScraper()
    scraper.fetch_json = lambda url, **kwargs: {'week': items}
    return scraper.scrape()


@pytest.mark.unit
def test_program_parse(mock_geocoding_service):
    day = future(4)
    (e,) = _run([_item('cinema', 'CAAM Cinema: Hanami', day)])
    assert e.title == 'CAAM Cinema: Hanami'
    assert e.event_date == day.replace(hour=19) and e.end_date == day.replace(hour=21)
    assert e.url == 'https://caamuseum.org/programs/cinema'
    assert e.description == 'A great program.'
    assert e.image_url == 'https://caamuseum.org/content/cinema.jpg'
    assert e.is_free and e.price is None and e.price_note == ''
    assert e.venue_name == 'California African American Museum'
    assert e.region == 'beyond'


@pytest.mark.unit
@pytest.mark.parametrize('start,end,hour,end_hour', [
    ('7:00', '9:00 p.m.', 19, 21),
    ('11:00', '1:00 p.m.', 11, 13),    # the start is a morning time
    ('12:00', '1:00 p.m.', 12, 13),    # noon
    ('10:00', '11:30 a.m.', 10, 11),
    ('2:30', '4:30 p.m.', 14, 16),
])
def test_start_time_takes_its_meridiem_from_the_end(mock_geocoding_service, start, end, hour, end_hour):
    day = future(3)
    (e,) = _run([_item('p', 'Program', day, start=start, end=end)])
    assert e.event_date.hour == hour and e.end_date.hour == end_hour


@pytest.mark.unit
def test_virtual_past_and_undated_items_are_dropped(mock_geocoding_service):
    items = [
        _item('keep', 'Keep', future(5)),
        _item('online', 'Online Talk', future(6), virtual='1'),
        _item('old', 'Old Talk', future(-3)),
        _item('nodate', 'No Date', future(7), date='Sometime soon'),
        _item('keep', 'Keep Again', future(5)),
    ]
    assert [e.title for e in _run(items)] == ['Keep']


@pytest.mark.unit
def test_missing_time_is_date_only(mock_geocoding_service):
    day = future(5)
    (e,) = _run([_item('all-day', 'Open House', day, start='', end='')])
    assert e.event_date == day and e.end_date is None


@pytest.mark.unit
def test_empty_or_unrecognised_feed_yields_nothing(mock_geocoding_service):
    scraper = CAAMScraper()
    for payload in (None, {}, {'week': []}, ['not', 'a', 'dict']):
        scraper.fetch_json = lambda url, _p=payload, **kwargs: _p
        assert scraper.scrape() == []
