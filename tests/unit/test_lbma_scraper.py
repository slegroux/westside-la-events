"""
Unit tests for the Long Beach Museum of Art scraper (Craft CMS HTML).

Fully offline: fetch_page is replaced with hand-built markup shaped like the
live events page (card per event) and detail pages. Dates are relative to today.
"""
from datetime import timedelta

import pytest

from src.scrapers.lbma import LBMAScraper
from src.scrapers.weekly import la_now

EVENTS_URL = 'https://www.lbma.org/events/'


def _day(days, hour=11, minute=0):
    return (la_now() + timedelta(days=days)).replace(
        hour=hour, minute=minute, second=0, microsecond=0)


def _line(dt):
    clock = dt.strftime('%I:%M %p').lstrip('0').lower()
    return f'{dt:%B} {dt.day}, {dt.year}  at {clock}'


def _card(slug, title, campus, line):
    return f'''
<div class="col-12">
  <a href="https://lbma.org/events/{slug}" class="d-block text-bg- ">
    <div class="row">
      <div class="col-12 col-md-6"><figure><img data-src="//lbma.org/img/{slug}.png" class="lazyload"></figure></div>
      <div class="col-12 col-md-6">
        <div class="d-flex column-gap-3"><div class="tag d-inline-block eyebrow">{campus}</div></div>
        <p class="paragraph-regular-4">
          {line}
        </p>
        <h3 class="header-regular-6 ">{title}</h3>
      </div>
    </div>
  </a>
</div>'''


def _page(*cards):
    return ('<html><body><nav><a href="/events/">Events</a></nav><main>'
            '<h2 class="visually-hidden">December 2026</h2><div class="row">'
            + ''.join(cards) + '</div></main><footer>2300 E Ocean Blvd</footer></body></html>')


def _detail(price='FREE', intro='A free drop-in workshop.'):
    price_html = f'<span class="header-regular-4">{price}</span>' if price else ''
    return (f'<html><body><main><h1>x</h1>{price_html}'
            f'<div class="introduction ps-3">{intro}</div></main></body></html>')


def _scraper(pages):
    s = LBMAScraper()
    calls = []

    def fetch_page(url, retry=3):
        calls.append(url)
        return pages.get(url)

    s.fetch_page = fetch_page
    s.calls = calls
    return s


@pytest.mark.unit
def test_parses_cards_with_campus_venue_and_detail(mock_geocoding_service):
    ocean, downtown = _day(3, 10, 30), _day(5, 11)
    s = _scraper({
        EVENTS_URL: _page(
            _card('stroller-tour', 'Stroller Tour (0-2)', 'LBMA Ocean', _line(ocean)),
            _card('downtown-draws', 'Downtown Draws', 'LBMA Downtown', _line(downtown))),
        'https://lbma.org/events/stroller-tour': _detail(price='$12', intro='Tour for babies.'),
        'https://lbma.org/events/downtown-draws': _detail(),
    })
    tour, draws = s.scrape()

    assert tour.title == 'Stroller Tour (0-2)'
    assert tour.event_date == ocean
    assert tour.venue_name == 'LBMA Ocean'
    assert tour.address == '2300 E Ocean Blvd, Long Beach, CA 90803'
    assert tour.url == 'https://lbma.org/events/stroller-tour'
    assert tour.image_url == 'https://lbma.org/img/stroller-tour.png'
    assert tour.description == 'Tour for babies.'
    assert tour.price == 12.0 and tour.price_note == '$12' and not tour.is_free
    assert tour.region == 'beyond'

    assert draws.event_date == downtown
    assert draws.venue_name == 'LBMA Downtown'
    assert draws.address == '356 E 3rd St, Long Beach, CA 90802'
    assert draws.is_free and draws.price_note == 'Free'


@pytest.mark.unit
def test_detail_page_failure_still_lists_the_event_with_no_price(mock_geocoding_service):
    when = _day(4)
    s = _scraper({EVENTS_URL: _page(_card('x', 'Family ArtMaking', 'LBMA Ocean', _line(when)))})
    [e] = s.scrape()
    assert e.title == 'Family ArtMaking' and e.description == ''
    assert e.price is None and not e.is_free and e.price_note == ''


@pytest.mark.unit
def test_past_events_are_dropped_without_a_detail_fetch(mock_geocoding_service):
    s = _scraper({EVENTS_URL: _page(_card('old', 'Old Tour', 'LBMA Ocean', _line(_day(-5))))})
    assert s.scrape() == []
    assert s.calls == [EVENTS_URL]


@pytest.mark.unit
def test_undated_card_is_skipped_not_invented(mock_geocoding_service):
    when = _day(4)
    s = _scraper({EVENTS_URL: _page(
        _card('tbd', 'Mystery Night', 'LBMA Ocean', 'Date to be announced'),
        _card('ok', 'Dated Tour', 'LBMA Ocean', _line(when)))})
    assert [e.title for e in s.scrape()] == ['Dated Tour']


@pytest.mark.unit
def test_empty_or_unrecognised_page_returns_nothing(mock_geocoding_service):
    assert _scraper({EVENTS_URL: '<html><body><main></main></body></html>'}).scrape() == []
    assert _scraper({}).scrape() == []


@pytest.mark.unit
def test_detail_fetches_are_capped(mock_geocoding_service):
    cards = [_card(f's{i}', f'Tour {i}', 'LBMA Ocean', _line(_day(2 + i))) for i in range(4)]
    s = _scraper({EVENTS_URL: _page(*cards)})
    s.MAX_DETAIL_FETCHES = 2
    events = s.scrape()
    assert len(events) == 4
    assert len(s.calls) == 3  # listing + 2 detail pages
