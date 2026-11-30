"""
Unit tests for the ROSEGALLERY scraper (shared Artlogic parser).

ROSEGALLERY has no exhibitions grid: /exhibitions/current/ and
/exhibitions/forthcoming/ each redirect to one show's page. Fully offline:
fetch_page serves hand-built copies of those pages. Dates are relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import RoseGalleryScraper
from tests.unit.artlogic_helpers import day, run

BASE = 'https://rosegallery.net'
CURRENT = f'{BASE}/exhibitions/current/'
FORTHCOMING = f'{BASE}/exhibitions/forthcoming/'


def _month_first(start_offset, end_offset):
    start, end = day(start_offset), day(end_offset)
    return start, end, f'{start:%B} {start.day} – {end:%B} {end.day}, {end.year}'


def _show_page(title, date_text, canonical, blurb):
    return (
        f'<html><head><link rel="canonical" href="{canonical}"/>'
        f'<meta property="og:image" content="https://static-assets.artlogic.net/i.png"/></head>'
        f'<body><div class="exhibition-header"><h1><span class="h1_heading">{title}</span></h1>'
        f'<div class="subtitle"><span class="subtitle_date">{date_text}</span></div></div>'
        f'<div class="content"><div class="prose"><p>{blurb}</p></div></div></body></html>'
    )


@pytest.mark.unit
def test_current_and_forthcoming_pages_become_events(mock_geocoding_service):
    cur_start, cur_end, cur_text = _month_first(-30, 20)
    nxt_start, nxt_end, nxt_text = _month_first(40, 45)
    pages = {
        CURRENT: _show_page('Graciela Iturbide: White Fence', cur_text,
                            f'{BASE}/exhibitions/103-iturbide/', 'Photographs made in East Los Angeles.'),
        FORTHCOMING: _show_page('Sam Next: New Work', nxt_text,
                                f'{BASE}/exhibitions/106-next/', 'A solo show at the gallery.'),
    }

    events, _ = run(RoseGalleryScraper(), pages)

    assert [e.title for e in events] == ['Graciela Iturbide: White Fence', 'Sam Next: New Work']
    cur, nxt = events
    assert cur.event_date == datetime(cur_start.year, cur_start.month, cur_start.day)
    assert cur.end_date == datetime(cur_end.year, cur_end.month, cur_end.day)
    assert cur.url == f'{BASE}/exhibitions/103-iturbide/'
    assert cur.image_url == 'https://static-assets.artlogic.net/i.png'
    assert nxt.event_date == datetime(nxt_start.year, nxt_start.month, nxt_start.day)
    assert cur.venue_name == 'ROSEGALLERY (Bergamot Station B5b)'
    assert cur.region == 'westside' and cur.is_free


@pytest.mark.unit
def test_forthcoming_redirecting_back_to_current_is_not_duplicated(mock_geocoding_service):
    _, _, text = _month_first(-5, 25)
    page = _show_page('Only Show', text, f'{BASE}/exhibitions/103-only/', 'Blurb.')

    events, _ = run(RoseGalleryScraper(), {CURRENT: page, FORTHCOMING: page})

    assert [e.title for e in events] == ['Only Show']


@pytest.mark.unit
def test_art_fair_show_is_skipped(mock_geocoding_service):
    # The live forthcoming show is on view at SHOW LA at the Reef, not at Bergamot.
    _, _, text = _month_first(10, 13)
    pages = {
        FORTHCOMING: _show_page('John Chiara: Agua Caliente', text, f'{BASE}/exhibitions/105-chiara/',
                                'On view for the first time at the second edition of SHOW LA at the Reef.'),
    }

    events, _ = run(RoseGalleryScraper(), pages)

    assert events == []


@pytest.mark.unit
def test_press_text_mentioning_a_fair_in_passing_does_not_drop_a_bergamot_show(mock_geocoding_service):
    _, _, text = _month_first(5, 40)
    pages = {CURRENT: _show_page(
        'A Bergamot Show', text, f'{BASE}/exhibitions/107-bergamot/',
        'Her work was shown at Art Basel and Frieze before this solo exhibition at the gallery.')}

    events, _ = run(RoseGalleryScraper(), pages)

    assert [e.title for e in events] == ['A Bergamot Show']


@pytest.mark.unit
@pytest.mark.parametrize('blurb', [
    'On view at ROSEGALLERY through January, following its debut at Art Basel.',
    'On view at the gallery, the series was first shown at Frieze.',
    'On view at Bergamot Station, after a run at SHOW LA.',
])
def test_on_view_at_the_gallery_with_a_later_fair_mention_is_kept(mock_geocoding_service, blurb):
    _, _, text = _month_first(5, 40)
    pages = {CURRENT: _show_page('Home Show', text, f'{BASE}/exhibitions/108-home/', blurb)}

    assert [e.title for e in run(RoseGalleryScraper(), pages)[0]] == ['Home Show']


@pytest.mark.unit
def test_closed_show_is_dropped(mock_geocoding_service):
    _, _, text = _month_first(-90, -3)
    pages = {CURRENT: _show_page('Closed', text, f'{BASE}/exhibitions/90-closed/', 'Blurb.')}

    assert run(RoseGalleryScraper(), pages)[0] == []


@pytest.mark.unit
def test_unrecognised_or_missing_pages_return_nothing(mock_geocoding_service):
    pages = {CURRENT: '<html><body><h1>Exhibitions</h1><p>No shows.</p></body></html>'}

    assert run(RoseGalleryScraper(), pages)[0] == []
    assert run(RoseGalleryScraper(), {})[0] == []
