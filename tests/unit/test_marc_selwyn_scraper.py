"""
Unit tests for the Marc Selwyn Fine Art scraper (newer Artlogic layout).
Fully offline; dates are relative to today.
"""
import pytest

from src.scrapers.artlogic import ArtlogicGalleryScraper, MarcSelwynFineArtScraper
from tests.unit.artlogic_helpers import container, container_page, detail, entry, long_span, past_grid, run

LISTING = 'https://www.marcselwynfineart.com/exhibitions'


@pytest.mark.unit
def test_shows_without_a_reception_are_one_event_each(mock_geocoding_service):
    text = long_span(-3, 40)[0]
    pages = {
        LISTING: container_page(container(
            entry('Leon Polk Smith: Line, Color, and the Concept of Space', text, '/exhibitions/leon-polk-smith'),
            entry('Antonio Ballester Moreno', text, '/exhibitions/antonio-ballester-moreno')),
            past_grid(text)),
        'https://www.marcselwynfineart.com/exhibitions/leon-polk-smith': detail('Gallery hours 10 am - 5 pm.'),
    }

    events, _ = run(MarcSelwynFineArtScraper(), pages)

    assert [e.title for e in events] == [
        'Leon Polk Smith: Line, Color, and the Concept of Space', 'Antonio Ballester Moreno']
    assert events[0].venue_name == 'Marc Selwyn Fine Art' and events[0].region == 'westside'


@pytest.mark.unit
def test_detail_fetches_stay_capped(mock_geocoding_service):
    text = long_span(-3, 40)[0]
    shows = [entry(f'Show {i}', text, f'/exhibitions/show-{i}') for i in range(ArtlogicGalleryScraper.MAX_DETAIL_FETCHES + 4)]
    pages = {LISTING: container_page(container(*shows))}

    events, fetched = run(MarcSelwynFineArtScraper(), pages)

    assert len(events) == len(shows)  # every show is kept; only reception hunting is capped
    assert len(fetched) == 1 + ArtlogicGalleryScraper.MAX_DETAIL_FETCHES
