"""
Unit tests for the Matthew Marks Gallery scraper (Los Angeles shows only; the
opening date comes from each show's page). Fully offline.
"""
from datetime import datetime

import pytest

from src.scrapers.la_galleries import MatthewMarksGalleryScraper
from tests.unit.artlogic_helpers import day, run

CURRENT = 'https://matthewmarks.com/exhibitions/current'
UPCOMING = 'https://matthewmarks.com/exhibitions/upcoming'


def figure(slug, city, title, through):
    return (f'<figure id="past_{slug}" class="exhibition_thumb {city} 1062-north-orange-grove ">'
            f'<a href="/exhibitions/{slug}"><figcaption class="exhibition_thumb_title">'
            f'<h1><p><em>{title}</em></p></h1><h2>through {through}</h2></figcaption></a></figure>')


def page(*figures):
    return f'<html><body><main id="exhibitions_current"><section class="exhibitions grid">{"".join(figures)}</section></main></body></html>'


def show_page(title, start, end):
    return (f'<html><head><meta name="description" content=" {title}    will be on view at 1062 North Orange Grove '
            f'from {start:%B} {start.day}, {start.year}, through {end:%B} {end.day}, {end.year}, Tuesday through '
            f'Saturday, from 10:00 AM to 6:00 PM.  "></head><body></body></html>')


@pytest.mark.unit
def test_la_show_dated_from_its_page_new_york_and_past_dropped(mock_geocoding_service):
    start, end = day(-4), day(50)
    old_start, old_end = day(-90), day(-20)
    pages = {
        CURRENT: page(
            figure('wade-guyton', 'new-york', 'WADE GUYTON', 'January 23, 2027'),
            figure('her-trail', 'los-angeles', 'HER TRAIL WAS CRIMSON', f'{end:%B} {end.day}, {end.year}'),
            figure('old-show', 'los-angeles', 'OLD SHOW', 'a while ago')),
        UPCOMING: '<html><body><h2>check back later</h2></body></html>',
        'https://matthewmarks.com/exhibitions/her-trail': show_page('Her Trail Was Crimson', start, end),
        'https://matthewmarks.com/exhibitions/old-show': show_page('Old Show', old_start, old_end),
    }

    events, fetched = run(MatthewMarksGalleryScraper(), pages)

    assert [e.title for e in events] == ['HER TRAIL WAS CRIMSON']
    assert events[0].event_date == datetime(start.year, start.month, start.day)
    assert events[0].end_date == datetime(end.year, end.month, end.day)
    assert events[0].url == 'https://matthewmarks.com/exhibitions/her-trail'
    assert events[0].region == 'beyond' and events[0].category == 'Art'
    assert 'https://matthewmarks.com/exhibitions/wade-guyton' not in fetched  # New York: no request


@pytest.mark.unit
def test_show_page_without_a_start_date_is_skipped_not_guessed(mock_geocoding_service):
    pages = {
        CURRENT: page(figure('mystery', 'los-angeles', 'MYSTERY', 'January 30, 2099')),
        UPCOMING: page(),
        'https://matthewmarks.com/exhibitions/mystery':
            '<html><head><meta name="description" content="Opening soon."></head></html>',
    }

    assert run(MatthewMarksGalleryScraper(), pages)[0] == []
