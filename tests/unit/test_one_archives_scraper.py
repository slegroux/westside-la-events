"""
Unit tests for the ONE Archives at USC scraper.

Offline: fetch_page serves a small copy of the Drupal event cards. Dates are
relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.one_archives import OneArchivesScraper


def _card(path, title, when_html):
    return f'''
<article class="card"><div class="card__media"><a href="{path}"><img src="/sites/img/{title[:3]}.png"></a></div>
<div class="card__content"><h2 class="heading"><a href="{path}"><span class="field">{title}</span></a></h2>
<div class="event-card__datetimes">{when_html}</div><div class="body-text"></div></div></article>'''


def _fmt(d):
    return f'{d:%b} {d.day} {d.year}'


def _run(*cards):
    scraper = OneArchivesScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body>' + ''.join(cards) + '</body></html>' if cards else None
    return scraper.scrape()


def _day(n):
    return datetime.now().date() + timedelta(days=n)


@pytest.mark.unit
def test_exhibition_run_and_timed_program(mock_geocoding_service):
    start, end, prog = _day(-30), _day(60), _day(8)
    show, program = _run(
        _card('/exhibition/being-beside', 'Being Beside',
              f'<span>On:</span> {_fmt(start)} - {_fmt(end)}'),
        _card('/program/walkthrough', 'Curatorial Walkthrough',
              f'<span>On:</span> {_fmt(prog)} <span>at:</span> 6:00 pm'),
    )
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.url == 'https://one.usc.edu/exhibition/being-beside'
    assert show.is_free and show.category == 'Art' and show.region == 'beyond'
    assert program.event_date == datetime(prog.year, prog.month, prog.day, 18, 0)
    assert program.end_date is None
    assert program.price_note == '' and not program.is_free
    assert program.address == '909 W Adams Blvd, Los Angeles, CA 90007'


@pytest.mark.unit
def test_closed_exhibitions_past_programs_and_undated_cards_are_dropped(mock_geocoding_service):
    events = _run(
        _card('/exhibition/old', 'Old Show', f'On: {_fmt(_day(-90))} - {_fmt(_day(-10))}'),
        _card('/program/old', 'Old Talk', f'On: {_fmt(_day(-5))} at: 6:00 pm'),
        _card('/program/tbd', 'Date TBD', 'Dates to be announced'),
        _card('/program/ok', 'Date Only', f'On: {_fmt(_day(3))}'),
    )
    assert [e.title for e in events] == ['Date Only']
    assert events[0].event_date == datetime.combine(_day(3), datetime.min.time())


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run() == []
    scraper = OneArchivesScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body>No events</body></html>'
    assert scraper.scrape() == []
