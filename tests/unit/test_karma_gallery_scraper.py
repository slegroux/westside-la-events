"""
Unit tests for the Karma Gallery scraper (WordPress page; Los Angeles shows
only). Fully offline; dates are relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.la_galleries import KarmaGalleryScraper
from tests.unit.artlogic_helpers import day, detail, run

LISTING = 'https://karmakarma.org/exhibitions/'


def show(artist, title, dates, address, slug):
    return (f'<div class="exhibition section-text"><div class="link-wrap"><span class="bb-link-hovered">{artist}<br />\n'
            f'<em>{title}</em><br />\n{dates}<br />\n{address}\n</span>'
            f'<a href="https://karmakarma.org/exhibitions/{slug}/" class="overlayLink addHovParent"></a></div></div>')


@pytest.mark.unit
def test_la_show_kept_new_york_and_past_dropped_reception_from_show_page(mock_geocoding_service):
    start, end = day(-3), day(40)
    dates = f'{start:%B} {start.day}–{end:%B} {end.day}, {end.year}'
    rec = day(6)
    html = (f'<html><body><div id="section-current" class="exhibition-list">'
            + show('Ann Craven', 'Moons (2009, 2012, 2022), 2026', dates, '7351 Santa Monica Boulevard, Los Angeles', 'ann-craven-la-2026')
            + show('Ouattara Watts', 'New Paintings', dates, '549 West 26th Street, New York', 'ouattara-watts')
            + f'</div><div id="section-past" class="exhibition-list">'
            + show('Randy Wray', 'Hothouse', dates, '7351 Santa Monica Boulevard, Los Angeles', 'randy-wray')
            + '</div></body></html>')
    pages = {
        LISTING: html,
        'https://karmakarma.org/exhibitions/ann-craven-la-2026/': detail(
            f'Opening reception {rec:%A}, {rec:%B} {rec.day}, 6-8pm at Karma.'),
    }

    events, fetched = run(KarmaGalleryScraper(), pages)

    assert fetched == [LISTING, 'https://karmakarma.org/exhibitions/ann-craven-la-2026/']
    assert [e.title for e in events] == [
        'Ann Craven: Moons (2009, 2012, 2022), 2026',
        'Opening Reception: Ann Craven: Moons (2009, 2012, 2022), 2026']
    assert events[0].event_date == datetime(start.year, start.month, start.day)
    assert events[0].end_date == datetime(end.year, end.month, end.day)
    assert events[1].event_date == datetime(rec.year, rec.month, rec.day, 18, 0)
    assert events[0].region == 'beyond' and events[0].venue_name == 'Karma'


@pytest.mark.unit
def test_page_without_a_current_section_returns_nothing(mock_geocoding_service):
    assert run(KarmaGalleryScraper(), {LISTING: '<html><body>maintenance</body></html>'})[0] == []
