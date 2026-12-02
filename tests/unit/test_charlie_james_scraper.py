"""
Unit tests for the Charlie James Gallery scraper.

Offline: fetch_page serves hand-built copies of the Squarespace blog JSON
(`items` + `pagination`), one item per page. Dates are relative to today.
"""
import json
from datetime import datetime, timedelta

import pytest

from src.scrapers.charlie_james import CharlieJamesGalleryScraper

URL = 'https://www.cjamesgallery.com/exhibitions?format=json'


def _fmt(d):
    return f'{d:%B} {d.day}, {d.year}'


def _item(slug, title, artist, start, end, reception=''):
    body = (f'<style>.x {{ color: red }}</style><h1>{artist}<br><em>{title}</em></h1>'
            f'<p>969 Chung King Road<br>{_fmt(start).lower()} - {_fmt(end)}<br>{reception}</p>'
            '<p><a href="/s/x.pdf">PRESS RELEASE (PDF)</a></p>')
    return {'title': title, 'urlId': slug, 'fullUrl': f'/exhibitions/{slug}',
            'assetUrl': f'https://img.example/{slug}.jpg',
            'excerpt': f'<p><a href="/exhibitions/{slug}"><strong>{artist}</strong><br><em>{title}</em></a></p>',
            'body': body}


def _run(pages):
    """pages: list of (items, next_url or None), served in order."""
    scraper = CharlieJamesGalleryScraper()
    urls = [URL] + [f'https://www.cjamesgallery.com/exhibitions?offset={i}&format=json' for i in range(1, 9)]
    served = {}
    for i, (items, nxt) in enumerate(pages):
        served[urls[i]] = json.dumps({'items': items, 'pagination': {'nextPageUrl': f'/exhibitions?offset={i + 1}'} if nxt else {}})
    scraper.fetch_page = lambda url, retry=3: served.get(url)
    return scraper.scrape()


def _today():
    return datetime.now().date()


@pytest.mark.unit
def test_show_with_future_reception_gets_two_events(mock_geocoding_service):
    start, end = _today() + timedelta(days=5), _today() + timedelta(days=60)
    reception = f'OPENING RECEPTION: {_fmt(start).lower()}, 5-8pm'
    events = _run([([_item('atthatmoment', 'At That Moment', 'James McClung', start, end, reception)], False)])
    show, rec = events
    assert show.title == 'James McClung: At That Moment'
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.url == 'https://www.cjamesgallery.com/exhibitions/atthatmoment'
    assert show.is_free and show.price_note == 'Free admission'
    assert show.category == 'Art' and show.region == 'beyond'
    assert rec.title == 'Opening Reception: James McClung: At That Moment'
    assert rec.event_date == datetime(start.year, start.month, start.day, 17, 0)
    assert rec.url == f'{show.url}#opening-reception-{start:%Y-%m-%d}T1700'


@pytest.mark.unit
def test_past_reception_is_dropped_but_show_on_view_stays(mock_geocoding_service):
    start, end = _today() - timedelta(days=10), _today() + timedelta(days=30)
    reception = f'OPENING RECEPTION: {_fmt(start).lower()}, 5-8pm'
    events = _run([([_item('s', 'Now Showing', 'A Artist', start, end, reception)], False)])
    assert [e.title for e in events] == ['A Artist: Now Showing']


@pytest.mark.unit
def test_closed_and_undated_items_are_skipped_and_pages_followed(mock_geocoding_service):
    past = _item('old', 'Old Show', 'B', _today() - timedelta(days=90), _today() - timedelta(days=40))
    undated = {'title': 'About', 'urlId': 'about', 'body': '<p>No dates here</p>', 'excerpt': ''}
    page2 = _item('next', 'Next Show', 'C', _today() + timedelta(days=20), _today() + timedelta(days=70))
    events = _run([([past], True), ([undated], True), ([page2], False)])
    assert [e.title for e in events] == ['C: Next Show']


@pytest.mark.unit
def test_empty_or_unrecognised_response_yields_nothing(mock_geocoding_service):
    scraper = CharlieJamesGalleryScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    scraper.fetch_page = lambda url, retry=3: '<html>Not JSON</html>'
    assert scraper.scrape() == []
    assert _run([([], False)]) == []


@pytest.mark.unit
def test_pages_past_new_announcements_until_two_long_closed_shows(mock_geocoding_service):
    t = _today()
    upcoming = [_item(f'new{i}', f'New {i}', 'A', t + timedelta(days=30 + i), t + timedelta(days=90)) for i in range(3)]
    on_view = _item('onview', 'Still On View', 'B', t - timedelta(days=20), t + timedelta(days=10))
    closed = [_item(f'old{i}', f'Old {i}', 'C', t - timedelta(days=200), t - timedelta(days=100 + i)) for i in range(3)]
    after = _item('never', 'Never Reached', 'D', t - timedelta(days=5), t + timedelta(days=5))
    pages = [([it], True) for it in upcoming + [on_view] + closed] + [([after], False)]

    titles = [e.title for e in _run(pages)]

    assert 'B: Still On View' in titles  # fourth post down is still read
    assert 'D: Never Reached' not in titles  # stopped after two long-closed posts
