"""
Unit tests for the Jazz at The Soraya scraper.

Fully offline: fetch_page is monkeypatched to return a hand-built copy of the
series page's event cards. Dates are generated relative to today (naive local
dates, no PST/PDT dependence) so year inference is exercised deterministically.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.soraya_jazz import SorayaJazzScraper
from src.scrapers.weekly import la_now


def _stamp(dt, hour_label='8PM'):
    """The page's date line: 'Thu Feb 11 | 8PM' (no year, no zero padding)."""
    return f"{dt.strftime('%a %b')} {dt.day} | {hour_label}"


def _card(title_html, stamps, slug='some-show'):
    dates = '<br>'.join(stamps)
    return f'''
    <div class="o-grid__cell c-event-card__wrapper"><div class="c-event-card c-col">
      <a class="c-event-card__permalink" href="https://thesoraya.org/whats-on/en/{slug}/">
        <span class="u-hidden-visually">x</span></a>
      <figure><img src="https://images.example/{slug}.jpg?resize=16%2C10&gravity"
        data-srcset="https://images.example/{slug}.jpg?resize=160%2C100&gravity 160w, https://images.example/{slug}.jpg?resize=640%2C400&gravity 640w"></figure>
      <h3 class="c-event-card__title">{title_html}</h3>
      <span class="c-event-card__daterange"><i class="fas"></i> {dates}</span>
      <div class="c-event-card__buttons">
        <a href="https://thesoraya.org/whats-on/en/{slug}/" class="c-btn c-btn--secondary">More Info</a>
        <a class="c-btn c-btn--primary c-btn-book" href="https://tickets.example/x">Buy Tickets</a>
      </div></div></div>'''


def _page(*cards):
    return f'<html><body><div class="o-grid">{"".join(cards)}</div></body></html>'


def _run(html):
    scraper = SorayaJazzScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def _future(days=20):
    return la_now() + timedelta(days=days)


@pytest.mark.unit
def test_parses_card_and_infers_year(mock_geocoding_service):
    when = _future()
    html = _page(_card('Terence Blanchard<br>Centennial', [_stamp(when)], 'tb'))

    events = _run(html)

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Terence Blanchard - Centennial'
    assert e.event_date.date() == when.date()  # year inferred, possibly next year
    assert e.event_date.hour == 20
    assert e.category == 'Music'
    assert e.region == 'beyond'
    assert e.venue_name == 'The Soraya'
    assert e.latitude == SorayaJazzScraper.VENUE_LAT
    assert e.price is None and e.price_note == ''
    assert e.url == f'https://thesoraya.org/whats-on/en/tb/#{when:%Y-%m-%d}T20:00'
    assert e.image_url.endswith('resize=640%2C400&gravity')


@pytest.mark.unit
def test_multi_date_card_gets_one_event_per_night(mock_geocoding_service):
    first, second = _future(20), _future(21)
    html = _page(_card('Alfredo Rodriguez Band<br><i>Jazz Club</i>',
                       [_stamp(first), _stamp(second, '2PM')], 'ar'))

    events = _run(html)

    assert [e.event_date.date() for e in events] == [first.date(), second.date()]
    assert events[1].event_date.hour == 14
    assert len({e.url for e in events}) == 2
    assert events[0].title == 'Alfredo Rodriguez Band'  # "Jazz Club" tag is a label
    assert 'Jazz Club' in events[0].description


@pytest.mark.unit
def test_half_hour_start(mock_geocoding_service):
    when = _future()
    events = _run(_page(_card('Quartet', [_stamp(when, '7:30PM')])))
    assert (events[0].event_date.hour, events[0].event_date.minute) == (19, 30)


@pytest.mark.unit
def test_past_evening_is_dropped(mock_geocoding_service):
    """Yesterday still resolves to this year, then fails the past check."""
    yesterday = la_now() - timedelta(days=1)
    html = _page(_card('Gone', [_stamp(yesterday)], 'gone'),
                 _card('Soon', [_stamp(_future())], 'soon'))

    events = _run(html)

    assert [e.title for e in events] == ['Soon']


@pytest.mark.unit
def test_weekday_mismatch_is_skipped(mock_geocoding_service):
    """A wrong printed weekday means the year (or date) can't be trusted."""
    when = _future()
    wrong = (when + timedelta(days=1)).strftime('%a')
    bad = f"{wrong} {when.strftime('%b')} {when.day} | 8PM"
    html = _page(_card('Typo', [bad], 'typo'), _card('Fine', [_stamp(_future(30))], 'fine'))

    events = _run(html)

    assert [e.title for e in events] == ['Fine']


@pytest.mark.unit
@pytest.mark.parametrize('html', [
    '<html><body><p>Nothing scheduled</p></body></html>',
    _page(_card('No dates', ['TBA'])),
    None,
])
def test_empty_or_unrecognised_page_returns_nothing(mock_geocoding_service, html):
    assert _run(html) == []


@pytest.mark.unit
def test_matinee_and_evening_on_one_day_are_two_events(mock_geocoding_service):
    """Regression: a date-only URL fragment let `seen` drop the second show."""
    when = _future()
    html = _page(_card('Matinee Quartet', [_stamp(when, '2PM'), _stamp(when, '8PM')], 'mq'))

    events = _run(html)

    assert [e.event_date.hour for e in events] == [14, 20]
    assert len({e.url for e in events}) == 2
