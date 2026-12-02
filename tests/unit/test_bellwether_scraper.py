"""
Unit tests for The Bellwether scraper.

Fully offline: fetch_page is replaced with a hand-built copy of the WordPress
home page (a featured carousel, then the ``.upcoming-events-list`` of
``div.detail-information`` cards with schema.org microdata). Dates are
generated relative to today, in LA local time.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.bellwether import BellwetherScraper


def _la_now():
    return datetime.now(ZoneInfo('America/Los_Angeles')).replace(tzinfo=None)


def _future(days=10, hour=20):
    return (_la_now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _content(dt):
    """The microdata value: 'December 3, 2026 8:00pm'."""
    return f"{dt:%B} {dt.day}, {dt.year} {dt.hour % 12 or 12}:{dt:%M}{'am' if dt.hour < 12 else 'pm'}"


def _card(slug, title, when, topline='', support='', doors='7:00 pm', sold_out=False):
    url = f'https://thebellwetherla.com/events/{slug}'
    topline_html = f'<div class="topline">{topline}</div>' if topline else ''
    support_html = f'<div class="support">{support}</div>' if support else ''
    time_html = (
        f'<div class="time-show">Doors: <span class="event__doors-open">{doors} | </span>'
        f'<span class="event__start-time">Show: x</span></div>' if doors else '')
    button = ('<a href="https://tm.example/x" class="button ghost soldout">Sold Out!</a>'
              if sold_out else '<a href="https://tm.example/x" class="button">Buy Tickets</a>')
    return f'''
<div class="mix detail-information"><div class="content-information">
  <img src="https://img.example/{slug}.jpg" class="wp-post-image">
  <div class="date-show" itemprop="startDate" content="{_content(when)}">
    <span class="data-meta0">{when:%b}</span></div>
  <div class="entry"><a href="{url}">{topline_html}
    <h2 class="show-title" itemprop="name">{title}</h2>{support_html}</a></div>
  <div class="meta">{time_html}</div>
  <div class="event-data">{button}
    <a href="{url}" class="button ghost more-info">More Info</a></div>
</div></div>'''


def _page(*cards, carousel=''):
    return (f'<html><body><ul class="slides">{carousel}</ul>'
            '<div id="load-upcoming-events"><div class="upcoming-events-list list">'
            + ''.join(cards) + '</div></div></body></html>')


def _run(html):
    scraper = BellwetherScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_show_card(mock_geocoding_service):
    when = _future()
    page = _page(_card('zippers-261203', 'Squirrel Nut Zippers', when,
                       topline='An Evening With', support='Mariachi Gallos Reales',
                       doors='6:30 pm'))

    events = _run(page)

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Squirrel Nut Zippers'
    assert e.event_date == when and e.event_date.tzinfo is None
    assert e.description == 'An Evening With. With Mariachi Gallos Reales. Doors 6:30 pm.'
    assert e.url == 'https://thebellwetherla.com/events/zippers-261203'
    assert e.image_url == 'https://img.example/zippers-261203.jpg'
    assert e.category == 'Music'
    assert e.venue_name == 'The Bellwether'
    assert e.address == '333 S Boylston St, Los Angeles, CA 90017'
    assert e.price is None and e.price_note == '' and not e.is_free
    # Westlake is outside the Westside box: kept via the beyond tab.
    assert e.region == 'beyond'


@pytest.mark.unit
def test_show_without_optional_parts(mock_geocoding_service):
    page = _page(_card('plain', 'Plain Show', _future(), doors=''))

    events = _run(page)

    assert len(events) == 1
    assert events[0].description == ''


@pytest.mark.unit
def test_sold_out_flag(mock_geocoding_service):
    page = _page(_card('a', 'Sold Show', _future(), sold_out=True),
                 _card('b', 'Open Show', _future(days=11)))

    sold, open_ = _run(page)

    assert sold.price is None and sold.price_note == 'Sold out'
    assert open_.price_note == ''


@pytest.mark.unit
def test_carousel_is_ignored_and_past_shows_dropped(mock_geocoding_service):
    carousel = _card('featured', 'Featured Only', _future(days=5))
    page = _page(_card('old', 'Old Show', _future(days=-2)),
                 _card('new', 'New Show', _future(days=9)),
                 carousel=carousel)

    events = _run(page)

    assert [e.title for e in events] == ['New Show']


@pytest.mark.unit
def test_card_without_parsable_date_is_skipped(mock_geocoding_service):
    when = _future()
    bad = _card('bad', 'Bad Date', when).replace(_content(when), 'TBA')
    page = _page(bad, _card('ok', 'Good Show', _future(days=12)))

    events = _run(page)

    assert [e.title for e in events] == ['Good Show']


@pytest.mark.unit
def test_moved_show_skipped_unless_to_camilles_and_support_prefix(mock_geocoding_service):
    page = _page(
        _card('moved', 'Rayland Baxter', _future(days=8), topline='Show Moved to Teragram Ballroom!'),
        _card('camilles', 'Small Room Set', _future(days=9), topline='Show moved to Camille’s'),
        _card('withs', 'Club Night', _future(days=10), support='with Club 1BD DJs'),
    )

    events = _run(page)

    assert [e.title for e in events] == ['Small Room Set', 'Club Night']
    assert 'With Club 1BD DJs.' in events[1].description
    assert 'With with' not in events[1].description


@pytest.mark.unit
def test_two_shows_on_one_page_get_distinct_urls(mock_geocoding_service):
    first, second = _future(days=10, hour=18), _future(days=10, hour=21)
    page = _page(_card('two-shows', 'Holiday Homecoming', first),
                 _card('two-shows', 'Holiday Homecoming', second))

    events = _run(page)

    assert len(events) == 2
    assert events[0].url == 'https://thebellwetherla.com/events/two-shows'
    assert events[1].url == f'https://thebellwetherla.com/events/two-shows#{second:%Y-%m-%dT%H:%M}'


@pytest.mark.unit
def test_unrecognised_or_failed_page_returns_nothing(mock_geocoding_service):
    assert _run('<html><body><p>Under construction</p></body></html>') == []
    assert _run(_page()) == []
    assert _run(None) == []
