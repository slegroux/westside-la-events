"""
Unit tests for the shared Bergamot Station listing scraper.

Fully offline: fetch_page is monkeypatched with a hand-built listing. Focus is
the skip list for galleries that are now scraped directly from their own sites
(Nuart, Craig Krull, Peter Fetterman, Marshall, ROSEGALLERY, Richard Heller,
SPARC). A post is tied to a gallery by its name, its first paragraph or its
domain; artist names are never used.
"""
import pytest

from src.scrapers.bergamot_station import BergamotStationScraper


def _item(n, title, body='', first_p=None):
    return (
        f'<article class="event"><a href="/exhibitions/show-{n}"><h2>{title}</h2></a>'
        f'<time class="event-date" datetime="2099-01-{n:02d}">Jan {n}</time>'
        f'<p>{first_p if first_p is not None else f"Description {n}"}</p>{body}</article>'
    )


def _run(titles, items=None):
    html = '<html><body>' + (
        ''.join(items) if items else ''.join(_item(i + 1, t) for i, t in enumerate(titles))) + '</body></html>'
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
        'Peter Fetterman Gallery - Daniel Robinson',
        'Marshall Gallery (A6) - Through Another Lens',
        'ROSEGALLERY (B5b) - Graciela Iturbide',
        'Richard Heller Gallery (B5a): Joakim Ojanen',
        'SPARC - Pressure Points',
        # Kept: other galleries, the open houses, the theatre, and unlabeled items.
        'LESLIE SACKS GALLERY (B6) - WAYNE THIEBAUD',
        'Bergamot Station Fall Open',
        'Nuart Theatre - Midnight Movies',
        'Song Book | Peter Stephens',
    ]

    events, logs = _run(titles)

    assert [e.title for e in events] == titles[14:]
    assert any('Skipped 14 items' in line for line in logs)


@pytest.mark.unit
def test_unlabeled_post_is_tied_to_a_gallery_by_its_first_paragraph_or_domain(mock_geocoding_service):
    # The live "Song Book" post has no gallery in its title: "Nüart Gallery
    # presents ..." opens its first paragraph, and its contact email is on the
    # gallery's domain.
    title = 'Song Book, a solo exhibition of new paintings by Peter Stephens'
    items = [
        _item(1, title, first_p='Nüart Gallery presents <em>Song Book</em>, a solo exhibition.'),
        _item(2, 'Quiet Light', body='<p>Contact <a href="mailto:info@peterfetterman.com">us</a></p>'),
        # A "gallery website" link counts like a contact email.
        _item(5, 'Quiet Light 2', body='<a href="https://www.marshallgallery.art/">Gallery Website</a>'),
        # No signal at all: kept, even though the artist may show at a listed gallery.
        _item(3, 'Song Book | Peter Stephens', first_p='New paintings.'),
        _item(4, 'Unrelated', body='<p>Visit https://example.com/richardhellergallery</p>'),
    ]

    events, _ = _run(None, items)

    assert [e.title for e in events] == ['Song Book | Peter Stephens', 'Unrelated']


@pytest.mark.unit
def test_station_wide_posts_are_kept_despite_links_to_participating_galleries(mock_geocoding_service):
    links = ('<p><a href="https://www.nuartgallery.com/">Nüart</a> '
             '<a href="https://www.craigkrullgallery.com/">Craig Krull</a> '
             '<a href="mailto:info@peterfetterman.com">Fetterman</a></p>')
    items = [
        _item(1, 'Bergamot Station Fall Open', body=links, first_p='Nüart Gallery presents a day of openings.'),
        _item(2, 'Fall Open at the Station', body=links),
        _item(3, 'Annual Open House', body=links),
        _item(4, 'Quiet Light', body=links),  # a post of its own with the same links: skipped
    ]

    events, _ = _run(None, items)

    assert [e.title for e in events] == [
        'Bergamot Station Fall Open', 'Fall Open at the Station', 'Annual Open House']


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
