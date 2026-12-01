"""
Unit tests for the Catalina Jazz Club scraper.

Fully offline: fetch_page is replaced with a stub that serves a hand-built copy
of the home page's TicketWeb list (trimmed to the relevant markup). Dates are
generated relative to today; the page shows only month/day/weekday, so the
scraper has to resolve the year itself.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.catalina_jazz_club import CatalinaJazzClubScraper
from src.scrapers.weekly import la_now


def _section(when, title, slug, doors='7:00 pm', show='8:30 pm', price='$35.90 - $46.70'):
    price_html = (
        f'<a class="tw-buy-tix-btn" href="https://www.ticketweb.com/e/{slug}">Buy Tickets</a>'
        f'<span class="tw-price"> {price} </span>' if price else ''
    )
    return f"""
    <div class="tw-section"><div class="row">
      <div class="five columns img-section">
        <div class="date-month-wrapper">
          <div class="name-of-month"> {when:%b} </div>
          <div class="date-of-month"> {when.day} </div>
        </div>
        <div class="tw-image"><a href="https://catalinajazzclub.com/tm-event/{slug}/">
          <img class="event-img" src="https://img.example/{slug}.jpg"></a></div>
      </div>
      <div class="five columns text-section">
        <div class="tw-name"><a href="https://catalinajazzclub.com/tm-event/{slug}/"
             title="{title} - 02">{title}</a></div>
        <div class="tw-date-time">
          <span class="tw-day-of-week">{when:%A}</span>
          <span class="tw-event-door-time-complete"> Doors: <span class="tw-event-door-time">{doors}</span> / </span>
          <span class="tw-event-time-complete"><span class="tw-event-time"> Show: {show}</span></span>
        </div>
        <div class="tw-age-restriction">All Ages</div>
      </div>
      <div class="two columns"><div class="tw-info-price-buy-tix">{price_html}</div></div>
    </div></div>"""


def _page(*sections):
    return (
        '<html><body><div id="tw-responsive" class="event-list">'
        '<div class="tw-plugin-upcoming-event-list"><div class="container">'
        + ''.join(sections) + '</div></div></div></body></html>'
    )


def _run(html):
    scraper = CatalinaJazzClubScraper()
    requested = []

    def fetch_page(url, retry=3):
        requested.append(url)
        return html

    scraper.fetch_page = fetch_page
    return scraper.scrape(), requested


def _future(days=10):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_show_with_range_price(mock_geocoding_service):
    when = _future()
    events, requested = _run(_page(_section(when, 'The Hive brings "Jazz Meets Samba"', 'the-hive')))

    assert requested == ['https://catalinajazzclub.com/']  # home page only
    assert len(events) == 1
    e = events[0]
    assert e.title == 'The Hive brings "Jazz Meets Samba"'
    assert e.event_date == when.replace(hour=20, minute=30)
    assert e.description == 'Doors 7:00 pm, show 8:30 pm. All Ages.'
    assert e.url == f'https://catalinajazzclub.com/tm-event/the-hive/#{when:%Y-%m-%d}'
    assert e.image_url == 'https://img.example/the-hive.jpg'
    assert e.price == 35.9 and e.price_note == '$35.90 - $46.70'
    assert e.category == 'Music'
    assert e.venue_name == 'Catalina Jazz Club'
    assert abs(e.latitude - 34.0982237) < 1e-6
    assert e.region == 'beyond'


@pytest.mark.unit
def test_single_price_has_no_note_and_missing_price_is_unknown(mock_geocoding_service):
    events, _ = _run(_page(
        _section(_future(5), 'Veronica Swift', 'swift', price='$67.30'),
        _section(_future(6), 'Price TBA', 'tba', price=''),
    ))

    swift, tba = events
    assert swift.price == 67.3 and swift.price_note == ''
    assert tba.price is None and tba.price_note == ''


@pytest.mark.unit
def test_year_is_resolved_across_new_year(mock_geocoding_service):
    """A show listed for a January date from a December page lands next year."""
    when = _future(45)
    events, _ = _run(_page(_section(when, 'Winter Show', 'winter')))

    assert len(events) == 1
    assert events[0].event_date.date() == when.date()


@pytest.mark.unit
def test_past_show_dropped(mock_geocoding_service):
    today = _future(0)
    events, _ = _run(_page(_section(today, 'Over Already', 'over', doors='12:00 am', show='12:00 am')))

    assert events == []


@pytest.mark.unit
def test_date_with_inconsistent_weekday_is_skipped(mock_geocoding_service):
    when = _future()
    # +3 days can't match this year or next (a year shifts weekdays by 1 or 2).
    wrong = (when + timedelta(days=3)).strftime('%A')
    section = _section(when, 'Bad Date', 'bad').replace(f'{when:%A}', wrong)
    assert _run(_page(section))[0] == []


@pytest.mark.unit
def test_show_without_times_is_skipped(mock_geocoding_service):
    when = _future()
    html = _page(_section(when, 'No Times', 'nt', doors='', show=''))

    assert _run(html)[0] == []


@pytest.mark.unit
def test_unrecognised_page_and_blocked_home_page_return_nothing(mock_geocoding_service):
    assert _run('<html><body><p>No shows right now</p></body></html>')[0] == []
    assert _run(None)[0] == []
