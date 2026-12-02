"""
Unit tests for the Fahey Klein Gallery scraper (newer Artlogic layout with a
separate Upcoming block). Fully offline; dates are relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import FaheyKleinGalleryScraper
from tests.unit.artlogic_helpers import (container, container_page, day, detail, entry,
                                         long_span, run)

LISTING = 'https://www.faheykleingallery.com/exhibitions'
CURRENT = 'https://www.faheykleingallery.com/exhibitions/ruven-afanador3'
UPCOMING = 'https://www.faheykleingallery.com/exhibitions/russell-james'


@pytest.mark.unit
def test_current_and_upcoming_blocks_are_both_read(mock_geocoding_service):
    cur_text, cur_start, _ = long_span(2, 50)
    up_text, up_start, _ = long_span(60, 110)
    rec = day(3)
    pages = {
        LISTING: container_page(
            container(entry('Ruven Afanador', cur_text, '/exhibitions/ruven-afanador3',
                            subtitle='GRAND ILLUSION PHOTOGRAPHS')),
            container(entry('Russell James', up_text, '/exhibitions/russell-james',
                            subtitle='It&#039;s About Time'), heading='Upcoming')),
        # "Artist Reception" carries no opening/closing kind; only the start time is given.
        CURRENT: detail(f'Artist Reception: {rec:%A}, {rec:%B} {rec.day}th - 7pm to 9pm Fahey/Klein Gallery is pleased'),
        UPCOMING: detail('Fahey/Klein Gallery is pleased to present Russell James.'),
    }

    events, _ = run(FaheyKleinGalleryScraper(), pages)

    assert [e.title for e in events] == [
        'Ruven Afanador: GRAND ILLUSION PHOTOGRAPHS',
        'Reception: Ruven Afanador: GRAND ILLUSION PHOTOGRAPHS',
        "Russell James: It's About Time",
    ]
    assert events[0].event_date == datetime(cur_start.year, cur_start.month, cur_start.day)
    assert events[1].event_date == datetime(rec.year, rec.month, rec.day, 19, 0)
    assert events[2].event_date == datetime(up_start.year, up_start.month, up_start.day)
    assert all(e.region == 'westside' and e.venue_name == 'Fahey Klein Gallery' for e in events)


@pytest.mark.unit
def test_entry_with_unparseable_dates_is_skipped(mock_geocoding_service):
    pages = {LISTING: container_page(container(entry('Soon', 'Spring 2099', '/exhibitions/soon')))}

    assert run(FaheyKleinGalleryScraper(), pages)[0] == []
