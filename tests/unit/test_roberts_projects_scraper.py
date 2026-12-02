"""
Unit tests for the Roberts Projects scraper (newer Artlogic layout, shared parser).

Fully offline: fetch_page is replaced with hand-built markup. Dates are
generated relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import RobertsProjectsScraper
from tests.unit.artlogic_helpers import (container, container_page, day, detail, entry,
                                         long_span, past_grid, run)

LISTING = 'https://www.robertsprojectsla.com/exhibitions'
SHOW = 'https://www.robertsprojectsla.com/exhibitions/collins-obijiaku3'


@pytest.mark.unit
def test_show_and_detail_page_reception(mock_geocoding_service):
    text, start, end = long_span(3, 40)
    rec = day(5)
    pages = {
        LISTING: container_page(
            container(entry('Collins Obijiaku', text, '/exhibitions/collins-obijiaku3',
                            subtitle='Wherever You Are, Remember Me')),
            past_grid(text)),
        SHOW: detail(f'Back Opening Reception {rec:%A}, {rec:%B} {rec.day}, 5-7pm Roberts Projects is pleased to present'),
    }

    events, fetched = run(RobertsProjectsScraper(), pages)

    assert fetched == [LISTING, SHOW]  # the Past grid (dated in the future here) is not read
    assert len(events) == 2
    show, reception = events
    assert show.title == 'Collins Obijiaku: Wherever You Are, Remember Me'
    assert show.url == SHOW
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.category == 'Art' and show.is_free
    assert show.venue_name == 'Roberts Projects'
    assert show.region == 'westside'
    assert show.image_url == 'https://static-assets.artlogic.net/w_1600/exhibit-e/abc/p.jpeg'
    assert reception.title == 'Opening Reception: Collins Obijiaku: Wherever You Are, Remember Me'
    assert reception.event_date == datetime(rec.year, rec.month, rec.day, 17, 0)
    assert reception.end_date is None
    assert reception.url == f'{SHOW}#opening-reception-{reception.event_date:%Y-%m-%dT%H%M}'


@pytest.mark.unit
def test_ended_show_is_dropped(mock_geocoding_service):
    text = long_span(-60, -10)[0]
    pages = {LISTING: container_page(container(entry('Gone', text, '/exhibitions/gone')))}

    assert run(RobertsProjectsScraper(), pages)[0] == []


@pytest.mark.unit
def test_page_without_a_container_returns_nothing(mock_geocoding_service):
    assert run(RobertsProjectsScraper(), {LISTING: '<html><body>maintenance</body></html>'})[0] == []
    assert run(RobertsProjectsScraper(), {})[0] == []  # fetch failed
