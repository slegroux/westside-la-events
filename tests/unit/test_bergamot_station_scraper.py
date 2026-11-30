"""
Unit tests for the shared Bergamot Station listing scraper.

Fully offline: fetch_page is monkeypatched with a hand-built listing. Focus is
the skip list for galleries that are now scraped directly from their own sites
(Nuart Gallery, Craig Krull Gallery).
"""
import pytest

from src.scrapers.bergamot_station import BergamotStationScraper


def _item(n, title):
    return (
        f'<article class="event"><a href="/exhibitions/show-{n}"><h2>{title}</h2></a>'
        f'<time class="event-date" datetime="2099-01-{n:02d}">Jan {n}</time>'
        f'<p>Description {n}</p></article>'
    )


def _run(titles):
    html = '<html><body>' + ''.join(_item(i + 1, t) for i, t in enumerate(titles)) + '</body></html>'
    scraper = BergamotStationScraper()
    scraper.fetch_page = lambda url, retry=3: html
    logs = []
    scraper.log = logs.append
    return scraper.scrape(), logs


@pytest.mark.unit
def test_skips_galleries_scraped_directly(mock_geocoding_service):
    titles = [
        'Nüart Gallery (B4) - SHAR COULSON: MINDBENDERS',
        'NÜART GALLERY - An LA Invitational Exhibition | MEASURED FORMS',
        'Nüart Gallery|FLORILEGIUM',
        'Nuart Gallery - Claire B. Cotts | Unfolding',
        'Craig Krull Gallery (B3) – Valiente Pastel | Small World',
        'CRAIG KRULL GALLERY (B3) – HOLLY ROBERTS | WITNESS',
        'Craig Krull Gallery (B3): Gronk | X Reason',
        'Craig Krull Galery - 6th Street | Javier Carrillo',
        'Craig Krull Gallery',
        # Kept: other galleries, the open houses, the theatre, and unlabeled items.
        'LESLIE SACKS GALLERY (B6) - WAYNE THIEBAUD',
        'Bergamot Station Fall Open',
        'Nuart Theatre - Midnight Movies',
        'Song Book | Peter Stephens',
    ]

    events, logs = _run(titles)

    assert [e.title for e in events] == titles[9:]
    assert any('Skipped 9 items' in line for line in logs)


@pytest.mark.unit
def test_nothing_skipped_keeps_every_item(mock_geocoding_service):
    events, logs = _run(['Copro Gallery Opening', 'SANTA MONICA AUCTIONS (A5) - Fall Auction'])
    assert len(events) == 2
    assert any('Skipped 0 items' in line for line in logs)


@pytest.mark.unit
def test_skip_list_is_a_class_constant_and_matches_name_prefix_only():
    assert isinstance(BergamotStationScraper.DIRECTLY_SCRAPED_GALLERIES, tuple)
    is_skipped = BergamotStationScraper.is_directly_scraped
    assert is_skipped('  NÜART   gallery (B4) - X')            # case, accents, spacing
    assert is_skipped('Some title', venue_name='Nüart Gallery')    # venue prefix counts too
    assert not is_skipped('A show at Craig Krull Gallery')         # name must lead
    assert not is_skipped('Nuart Theatre')
    assert not is_skipped('')


@pytest.mark.unit
def test_empty_page_yields_nothing(mock_geocoding_service):
    scraper = BergamotStationScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body><p>nothing</p></body></html>'
    assert scraper.scrape() == []
