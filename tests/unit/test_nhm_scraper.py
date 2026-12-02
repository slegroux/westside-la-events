"""
Unit tests for the Natural History Museum scraper (shared NHMLAC calendar parser).

Offline: fetch_page serves hand-built calendar pages. Dates are relative to today.
"""
import pytest

from src.scrapers.nhmlac import NaturalHistoryMuseumScraper
from tests.unit.museum_helpers import future
from tests.unit.nhmlac_helpers import card, day_block, page, through_text


def _run(*pages, scraper=None):
    """Serve `pages` for page=0,1,...; returns (events, urls requested)."""
    scraper = scraper or NaturalHistoryMuseumScraper()
    requested = []
    served = iter(pages)

    def fetch_page(url, retry=3):
        requested.append(url)
        return next(served, None)

    scraper.fetch_page = fetch_page
    return scraper.scrape(), requested


@pytest.mark.unit
def test_one_off_gets_an_event_per_start_time(mock_geocoding_service):
    day = future(6)
    html = page(day_block(day, card('Educator Workshop', labels=('Adults',), times=('10:30 am', '1:00 pm'),
                                    href='/calendar/educator-workshop')))
    events, _ = _run(html)
    assert [e.event_date for e in events] == [day.replace(hour=10, minute=30), day.replace(hour=13)]
    assert events[0].title == 'Educator Workshop'
    assert events[0].description == 'About the program.'
    assert events[0].url == f'https://nhm.org/calendar/educator-workshop#{day:%Y-%m-%d}T1030'
    assert events[0].url != events[1].url
    assert events[0].venue_name == 'Natural History Museum of Los Angeles County'
    assert events[0].address == '900 Exposition Blvd, Los Angeles, CA 90007'
    assert events[0].price is None and events[0].price_note == ''
    # Exposition Park is outside the Westside box: the beyond tab.
    assert events[0].region == 'beyond'


@pytest.mark.unit
def test_one_off_without_a_time_is_date_only(mock_geocoding_service):
    day = future(6)
    (e,), _ = _run(page(day_block(day, card('Open Day', times=()))))
    assert e.event_date == day and e.url.endswith(f'#{day:%Y-%m-%d}')


@pytest.mark.unit
def test_weekly_series_with_an_end_date_is_listed_on_each_dated_day(mock_geocoding_service):
    days = [future(5), future(6)]
    end = through_text(future(60))
    blocks = [day_block(d, card('Insider Tour', freq='weekly', through=end, times=('11:00 am',),
                                notes='Friday and Saturday', href='/calendar/insider-tour')) for d in days]
    events, _ = _run(page(*blocks))
    assert [e.event_date for e in events] == [d.replace(hour=11) for d in days]
    assert all(e.end_date is None for e in events)
    assert len({e.url for e in events}) == 2


@pytest.mark.unit
def test_bounded_nightly_run_is_one_event_with_an_end_date(mock_geocoding_service):
    days = [future(3), future(4), future(5)]
    last = future(40)
    blocks = [day_block(d, card('NightTales', freq='daily', through=through_text(last),
                                times=('6:00 pm', '6:45 pm'), notes='After dark',
                                href='/calendar/nighttales')) for d in days]
    events, _ = _run(page(*blocks[:2]), page(*blocks[1:]))   # overlapping pages repeat a day
    assert len(events) == 1
    e = events[0]
    assert e.event_date == days[0].replace(hour=18)
    assert e.end_date == last
    assert e.description == 'About the program. After dark'


@pytest.mark.unit
def test_standing_attractions_exhibitions_closures_and_school_programs_are_dropped(mock_geocoding_service):
    day = future(4)
    html = page(day_block(
        day,
        card('Meet a Live Animal', freq='daily', times=('3:00 pm',)),
        card('T. REX 3D Film', freq='weekly', labels=('Film',), times=('12:30 pm', '2:00 pm')),
        card('Orcas', freq='daily', through=through_text(future(90)), labels=('Special Exhibitions', 'Adults')),
        card('Orcas Preview', labels=('Special Exhibitions',)),
        card('Museum Closed for Private Event', times=('9:30 am',)),
        card('Sensory Field Trip Day', freq='monthly on Monday', through=through_text(future(90)),
             labels=('Kids & Family', 'Educators & Students')),
        card('Hart Museum Tour', tag='Hart'),
        card('Keeper', labels=('Adults',), times=('4:00 pm',)),
    ))
    events, _ = _run(html)
    assert [e.title for e in events] == ['Keeper']


@pytest.mark.unit
def test_days_already_past_are_not_guessed_into_next_year(mock_geocoding_service):
    """The page gives no year: a past month/day would roll a year ahead, which
    is over the 10-month horizon, so it is dropped rather than guessed."""
    events, _ = _run(page(day_block(future(-5), card('Old Talk'))))
    assert events == []


@pytest.mark.unit
def test_pages_are_capped_and_stop_at_an_empty_page(mock_geocoding_service):
    scraper = NaturalHistoryMuseumScraper()
    scraper.MAX_PAGES = 3
    pages = [page(day_block(future(2 + i), card(f'Talk {i}', href=f'/calendar/talk-{i}'))) for i in range(6)]
    events, requested = _run(*pages, scraper=scraper)
    assert requested == [f'https://nhm.org/calendar?page={n}' for n in range(3)]
    assert [e.title for e in events] == ['Talk 0', 'Talk 1', 'Talk 2']

    events, requested = _run(pages[0], '<html><body>nothing here</body></html>', pages[2],
                             scraper=NaturalHistoryMuseumScraper())
    assert len(requested) == 2 and [e.title for e in events] == ['Talk 0']


@pytest.mark.unit
def test_a_failed_page_is_skipped_not_fatal(mock_geocoding_service):
    scraper = NaturalHistoryMuseumScraper()
    scraper.MAX_PAGES = 3
    events, requested = _run(None, page(day_block(future(3), card('Talk'))), scraper=scraper)
    assert len(requested) == 3 and [e.title for e in events] == ['Talk']


@pytest.mark.unit
def test_empty_or_unrecognised_calendar_yields_nothing(mock_geocoding_service):
    assert _run()[0] == []
    assert _run('<html><body>Verifying your connection...</body></html>')[0] == []
