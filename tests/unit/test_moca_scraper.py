"""
Unit tests for the MOCA scraper.

Offline: fetch_page returns hand-built copies of the event cards the Next.js
page server-renders. Dates are generated relative to today.
"""
from datetime import timedelta

import pytest

from src.scrapers.moca import MOCAScraper
from tests.unit.museum_helpers import future, range_text, short_date


def _card(slug, date_text, time_text, title_html, kind='Conversation',
          venue='MOCA Grand Avenue', member=False):
    tag = '<div class="c1 cM_neq_tag cM_neq_absolute">Member Only</div>' if member else ''
    time_span = f'<span>{time_text}</span>' if time_text else ''
    return (
        f'<a class="cM_neq_root" href="/events/{slug}">'
        f'<div class="cM_neq_imageWrap"><figure class="cM_neq_image"></figure>{tag}</div>'
        f'<div class="cM_neq_info"><div class="c1 cM_neq_dateTime"><span>{date_text}</span>{time_span}</div>'
        f'<span class="c1">{venue}</span>'
        f'<span class="h3 cM_neq_title">{title_html}</span>'
        f'<span class="c1">{kind}</span></div></a>'
    )


def _run(*cards):
    scraper = MOCAScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body>' + ''.join(cards) + '</body></html>'
    return scraper.scrape()


@pytest.mark.unit
def test_card_with_date_and_time(mock_geocoding_service):
    day = future(7)
    (e,) = _run(_card('talking-tour-1', short_date(day), '5:05pm', 'MOCA Grand Avenue Talking Tour'))
    assert e.title == 'MOCA Grand Avenue Talking Tour'
    assert e.event_date == day.replace(hour=17, minute=5) and e.end_date is None
    assert e.url == 'https://www.moca.org/events/talking-tour-1'
    assert e.description == 'Conversation'
    assert e.venue_name == 'MOCA Grand Avenue'
    assert e.address == '250 S Grand Ave, Los Angeles, CA 90012'
    # Downtown is outside the Westside box: the beyond tab.
    assert e.region == 'beyond'


@pytest.mark.unit
def test_time_range_uses_start_and_geffen_venue(mock_geocoding_service):
    day = future(8)
    (e,) = _run(_card('artnight', short_date(day), '5pm–8pm', 'ArtNight', kind='Performance',
                      venue='The Geffen Contemporary at MOCA'))
    assert e.event_date == day.replace(hour=17)
    assert e.venue_name == 'The Geffen Contemporary at MOCA'
    assert e.address == '152 N Central Ave, Los Angeles, CA 90012'
    assert abs(e.longitude - -118.2389) < 1e-4


@pytest.mark.unit
def test_date_range_and_subtitle(mock_geocoding_service):
    first, last = future(20), future(21)
    (e,) = _run(_card('figuring-space', range_text(first, last), '',
                      '<p><em>Figuring Space</em><br/>Featuring AMMA and friends</p>', kind='Performance'))
    assert e.title == 'Figuring Space'
    assert e.description == 'Featuring AMMA and friends - Performance'
    # No clock time on the card: dated by day only, spanning the range.
    assert e.event_date == first and e.end_date == last


@pytest.mark.unit
def test_member_only_past_and_undated_cards_are_dropped(mock_geocoding_service):
    day = short_date(future(9))
    events = _run(
        _card('keep', day, '11am', 'Open Talk'),
        _card('members', day, '11am', 'Members Walkthrough', kind='Member Event', member=True),
        _card('old', short_date(future(-5)), '11am', 'Old Talk'),
        _card('nodate', 'TBA', '', 'Mystery'),
        _card('dup', day, '11am', 'Open Talk Again'),
        _card('dup', day, '11am', 'Open Talk Again'),
    )
    assert [e.title for e in events] == ['Open Talk', 'Open Talk Again']


@pytest.mark.unit
def test_range_running_today_is_kept_and_ended_range_dropped(mock_geocoding_service):
    running = range_text(future(-1), future(2))
    over = range_text(future(-6), future(-3))
    events = _run(_card('running', running, '', 'Still Running'), _card('over', over, '', 'Over'))
    assert [e.title for e in events] == ['Still Running']


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = MOCAScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run() == []
    scraper.fetch_page = lambda url, retry=3: '<html><body>Just a moment...</body></html>'
    assert scraper.scrape() == []
