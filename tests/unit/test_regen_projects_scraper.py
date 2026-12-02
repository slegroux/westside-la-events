"""
Unit tests for the Regen Projects scraper (newer Artlogic layout; Upcoming is a
separate page; Hollywood, so the "beyond" region). Fully offline.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import RegenProjectsScraper
from tests.unit.artlogic_helpers import container, container_page, entry, long_span, run

CURRENT = 'https://www.regenprojects.com/exhibitions'
UPCOMING = 'https://www.regenprojects.com/exhibitions/upcoming'


@pytest.mark.unit
def test_current_and_upcoming_pages_are_both_read_and_region_is_beyond(mock_geocoding_service):
    cur_text, cur_start, _ = long_span(-10, 20)
    up_text, up_start, _ = long_span(40, 90)
    pages = {
        CURRENT: container_page(container(entry('Sable Elyse Smith', cur_text,
                                                '/exhibitions/sable-elyse-smith2', subtitle='SKY FENCE GROUND'))),
        UPCOMING: container_page(container(entry('Brandon D. Landers', up_text, '/exhibitions/brandon-d-landers'))),
    }

    events, fetched = run(RegenProjectsScraper(), pages)

    assert fetched[:2] == [CURRENT, UPCOMING]
    assert [e.title for e in events] == ['Sable Elyse Smith: SKY FENCE GROUND', 'Brandon D. Landers']
    assert events[1].event_date == datetime(up_start.year, up_start.month, up_start.day)
    assert all(e.region == 'beyond' for e in events)


@pytest.mark.unit
def test_empty_upcoming_page_is_fine(mock_geocoding_service):
    cur_text = long_span(-10, 20)[0]
    pages = {
        CURRENT: container_page(container(entry('Only Show', cur_text, '/exhibitions/only'))),
        UPCOMING: '<html><body>nothing yet</body></html>',
    }

    assert [e.title for e in run(RegenProjectsScraper(), pages)[0]] == ['Only Show']
