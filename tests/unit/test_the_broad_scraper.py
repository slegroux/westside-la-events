"""
Unit tests for The Broad scraper.

Offline: fetch_page returns hand-built Drupal event cards. Dates are relative
to today.
"""
import pytest

from src.scrapers.the_broad import TheBroadScraper
from tests.unit.museum_helpers import future, weekday_short


def _card(slug, title, date_lines, img='/sites/default/files/a.jpg'):
    paras = ''.join(f'<p>{line}</p>' for line in date_lines)
    return (
        f'<div class="flex-row-col"><a href="/events/{slug}" class="card-main">'
        f'<div class="card-main__image"><img src="{img}" alt=""></div>'
        f'<div class="card-main__details"><p class="text-cta"></p>'
        f'<h3 class="card-main__heading h4">\n      {title}\n    </h3>'
        f'<div class="card-main__date">{paras}</div></div></a></div>'
    )


def _stamp(day, hours='6:00 pm - 8:00 pm'):
    return f"{weekday_short(day)} | {hours}"


def _run(*cards):
    scraper = TheBroadScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body>' + ''.join(cards) + '</body></html>'
    return scraper.scrape()


@pytest.mark.unit
def test_single_event(mock_geocoding_service):
    day = future(6)
    (e,) = _run(_card('house-party', 'House Party at The Broad', [_stamp(day, '12:00 pm - 6:00 pm')]))
    assert e.title == 'House Party at The Broad'
    assert e.event_date == day.replace(hour=12)
    assert e.url == f'https://www.thebroad.org/events/house-party#{day:%Y-%m-%d}'
    assert e.image_url == 'https://www.thebroad.org/sites/default/files/a.jpg'
    assert e.venue_name == 'The Broad' and e.region == 'beyond'


@pytest.mark.unit
def test_series_gives_each_date_its_own_url(mock_geocoding_service):
    """One card lists several dates, some in a single <p> split by line breaks."""
    days = [future(10), future(40), future(70), future(100)]
    block = (
        f'<p>{_stamp(days[0])}</p>'
        f'<p>{_stamp(days[1])}\n{_stamp(days[2])}\n{_stamp(days[3])}</p>'
    )
    card = _card('ether', 'A venue in the ether', []).replace('</div></div></a>', f'{block}</div></div></a>')
    events = _run(card)
    assert [e.event_date.date() for e in events] == [d.date() for d in days]
    assert len({e.url for e in events}) == 4
    assert all(e.url.startswith('https://www.thebroad.org/events/ether#') for e in events)
    assert all(e.event_date.hour == 18 for e in events)


@pytest.mark.unit
def test_past_and_undated_lines_are_dropped(mock_geocoding_service):
    events = _run(_card('mixed', 'Mixed', [_stamp(future(-4)), 'To be announced', _stamp(future(5))]))
    assert len(events) == 1 and events[0].event_date.date() == future(5).date()


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = TheBroadScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run() == []
    assert _run('<p>Please verify you are human</p>') == []
