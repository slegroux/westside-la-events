"""
Offline test for the Santa Monica Playhouse scraper (a Tockify subclass).
Tockify's own parsing is covered by test_tockify_scrapers.py; this checks the
venue constants, the Family/Theater category rule and the region.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.smplayhouse import SantaMonicaPlayhouseScraper

LA = ZoneInfo('America/Los_Angeles')


def _item(title, local, uid, desc='', link='https://tickets.example/x'):
    millis = int(local.replace(tzinfo=LA).timestamp() * 1000)
    when = {'millis': millis, 'tzid': 'America/Los_Angeles'}
    return {
        'eid': {'uid': uid, 'seq': 0, 'tid': millis, 'rid': 0},
        'when': {'start': when, 'end': when, 'allDay': False},
        'content': {'summary': {'text': title}, 'description': {'text': desc},
                    'customButtonLink': link},
        'status': {'name': 'scheduled'}, 'kind': 'repeat',
    }


def _scrape(items):
    scraper = SantaMonicaPlayhouseScraper()
    scraper.fetch_json = lambda url, **kw: {'events': items, 'metaData': {'hasNext': False}}
    return scraper.scrape()


@pytest.mark.unit
def test_shows_are_theater_and_family_matinees_are_family():
    base = (datetime.now() + timedelta(days=9)).replace(hour=19, minute=0, second=0, microsecond=0)
    events = _scrape([
        _item('Drunk Theatre', base, '1', 'An improvised play with five sober comedians.'),
        _item('All About Santa', base + timedelta(days=1, hours=-5), '2',
              "It's the Rudie-DeCarlo Family Theatre Musical Matinee favorite!"),
    ])
    by_title = {e.title: e for e in events}
    assert by_title['Drunk Theatre'].category == 'Theater'
    assert by_title['All About Santa'].category == 'Family'
    e = by_title['Drunk Theatre']
    assert e.event_date == base
    assert e.venue_name == 'Santa Monica Playhouse'
    assert e.region == 'westside'
    assert e.url == 'https://tickets.example/x#' + base.strftime('%Y-%m-%dT%H:%M')


@pytest.mark.unit
def test_past_items_and_empty_calendar():
    past = (datetime.now() - timedelta(days=3)).replace(hour=19, minute=0, second=0, microsecond=0)
    assert _scrape([_item('Old Show', past, '3')]) == []
    assert _scrape([]) == []
