"""
Unit tests for the Sofitel Riviera 31 Monday jazz scraper.

Offline: fetch_page is replaced with a trimmed copy of the happenings copy.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.sofitel_riviera31 import SofitelRiviera31Scraper

URL = 'https://www.sofitel-los-angeles.com/dining-lounge/happenings/'

JAZZ = '''
<h2>JAZZ NIGHT</h2><p><strong>Every Monday night</strong>, Sofitel becomes the Jazz Temple.</p>
<p>The place to be. Every Monday at Sofitel. Doors open at 5PM. Show start at 8:30pm.
No Cover. Seating available only with bottle service.</p>'''
BURLESQUE = '''
<h2>BURLESQUE FRIDAYS</h2><p><strong>Every Friday night</strong>, get bold.
Show start at 10pm. Cover applies.</p>'''


def _run(html):
    scraper = SofitelRiviera31Scraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_generates_next_eight_mondays(mock_geocoding_service):
    events = _run(f'<html><body>{JAZZ}{BURLESQUE}</body></html>')

    assert 7 <= len(events) <= 8
    today = datetime.now().date()
    for e in events:
        assert e.event_date.weekday() == 0
        assert (e.event_date.hour, e.event_date.minute) == (20, 30)
        assert today <= e.event_date.date() <= today + timedelta(days=56)
        assert e.is_free and e.price is None
        assert e.category == 'Music'
        assert e.region == 'westside'
        assert e.url == f'{URL}#{e.event_date:%Y-%m-%d}'
    assert len({e.url for e in events}) == len(events)
    assert events[0].title == 'Jazz Night at Riviera 31'
    assert events[0].address == '8555 Beverly Blvd, Los Angeles, CA 90048'


@pytest.mark.unit
def test_not_free_when_no_cover_is_no_longer_stated(mock_geocoding_service):
    html = JAZZ.replace('No Cover.', 'Cover charge applies.')

    events = _run(f'<html><body>{html}</body></html>')

    assert events and not any(e.is_free for e in events)


@pytest.mark.unit
def test_burlesque_copy_alone_does_not_make_a_monday_show(mock_geocoding_service):
    assert _run(f'<html><body>{BURLESQUE}</body></html>') == []


@pytest.mark.unit
@pytest.mark.parametrize('html', ['<html><body><p>Closed for renovation.</p></body></html>', None])
def test_missing_sentence_or_page_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []
