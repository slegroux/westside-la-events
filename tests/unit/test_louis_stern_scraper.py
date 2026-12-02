"""
Unit tests for the Louis Stern Fine Arts scraper (newer Artlogic layout, whose
<h2> is a sentence-long blurb rather than a title). Fully offline.
"""
import pytest

from src.scrapers.artlogic import LouisSternFineArtsScraper
from tests.unit.artlogic_helpers import container, container_page, entry, long_span, run

LISTING = 'https://www.louissternfinearts.com/exhibitions'


@pytest.mark.unit
def test_long_h2_is_the_description_not_the_title(mock_geocoding_service):
    text = long_span(-30, 40)[0]
    blurb = ("Johnston&#039;s captivating visual language evolved from an amalgamation of ancient and "
             "modern cross-cultural influences, emerging as a fully-fledged phenomenon all its own.")
    pages = {LISTING: container_page(container(
        entry('Ynez Johnston: In Search of the Oracle', text, '/exhibitions/ynez-johnston', subtitle=blurb)))}

    events, _ = run(LouisSternFineArtsScraper(), pages)

    assert len(events) == 1
    assert events[0].title == 'Ynez Johnston: In Search of the Oracle'
    assert events[0].description.startswith("Johnston's captivating visual language")
    assert events[0].region == 'westside'
