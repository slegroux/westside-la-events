"""
Unit tests for the Philip Martin Gallery scraper (the original Artlogic grid
layout; art-fair booths are dropped; Glassell Park, so the "beyond" region).
Fully offline; dates are relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import PhilipMartinGalleryScraper
from tests.unit.artlogic_helpers import day, detail, grid, item, listing, run, span

LISTING = 'https://philipmartingallery.com/exhibitions/'


@pytest.mark.unit
def test_show_kept_fair_booth_dropped_region_beyond(mock_geocoding_service):
    text, start, end = span(-5, 25)
    rec = day(1)
    pages = {
        LISTING: listing(grid('current',
            item('Beginnings', text, '/exhibitions/319-beginnings/works/', subtitle='Seven artists'),
            item('Art Basel Miami Beach | Galleries | Booth A4', span(1, 5)[0],
                 '/exhibitions/317-art-basel-miami-beach/works/'))),
        # The grid links to /works/; the reception is read from /overview/.
        'https://philipmartingallery.com/exhibitions/319-beginnings/overview/': detail(
            f'Opening reception: {rec:%A}, {rec:%B} {rec.day}, 4-7pm.'),
    }

    events, fetched = run(PhilipMartinGalleryScraper(), pages)

    assert [e.title for e in events] == ['Beginnings: Seven artists', 'Opening Reception: Beginnings: Seven artists']
    assert events[0].event_date == datetime(start.year, start.month, start.day)
    assert events[0].end_date == datetime(end.year, end.month, end.day)
    assert events[1].event_date == datetime(rec.year, rec.month, rec.day, 16, 0)
    assert all(e.region == 'beyond' and e.venue_name == 'Philip Martin Gallery' for e in events)
    assert not any('317' in url for url in fetched)  # the dropped booth costs no request
