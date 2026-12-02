"""
Unit tests for the TreePeople scraper (hand-edited WordPress events page).

Offline: fetch_page is replaced with hand-built ``article.tp-c-event`` markup.
Dates are relative to today.
"""
from datetime import date, timedelta

import pytest

from src.scrapers.treepeople import TreePeopleScraper

TODAY = date.today()


def _article(title, day, time_text='7:00 pm', href='https://treepeople.tfaforms.net/5074205', extra=''):
    return (
        '<article class="tp-c-event h-entry"><div class="wrapper"><div class="thumb">'
        '<img src="https://treepeople.org/img.png"/></div><div class="info">'
        '<p class="p-name-presented">TreePeople and Living Earth Present:</p>'
        f'<h2 class="p-name">{title}</h2>'
        f'<p>Bring a picnic. {extra}</p>'
        '<div class="date-time-container"><div class="date-time-wrapper">'
        f'<span class="date"><p class="p-name">{day:%A}, {day:%B} {day.day}, {day.year}</p></span>'
        f'<span class="time"><p class="p-name">{time_text}</p></span></div></div></div>'
        f'<div class="buttons"><a class="u-url" href="{href}"><button>Buy Tickets</button></a></div>'
        '</div></article>'
    )


def _run(*articles, html=None):
    s = TreePeopleScraper()
    s.fetch_page = lambda url, retry=3: html if html is not None else f'<html>{"".join(articles)}</html>'
    return s.scrape()


@pytest.mark.unit
def test_event_parsed_with_clock_link_and_description():
    day = TODAY + timedelta(days=12)
    events = _run(_article('Moonlight Hike: Sonoda', day))
    assert len(events) == 1
    e = events[0]
    assert (e.event_date.date(), e.event_date.hour, e.end_date) == (day, 19, None)
    assert e.url == f'https://treepeople.tfaforms.net/5074205#{day.isoformat()}'
    assert e.description == 'Bring a picnic.'
    assert e.venue_name == 'TreePeople Coldwater Canyon Park'
    assert e.region == 'westside'
    assert e.image_url == 'https://treepeople.org/img.png'


@pytest.mark.unit
def test_online_programs_past_events_and_undated_articles_are_dropped():
    day = TODAY + timedelta(days=3)
    events = _run(
        _article('Climate Assessment', day, '1:30 pm', href='https://ucla.zoom.us/webinar/register/x',
                 extra='Join us for a special webinar.'),
        _article('Old hike', TODAY - timedelta(days=4)),
        _article('Real hike', day),
        '<article class="tp-c-event"><h2>No date</h2></article>',
    )
    assert [e.title for e in events] == ['Real hike']


@pytest.mark.unit
def test_page_without_events_returns_nothing():
    assert _run(html='<html><body><p>Check back soon</p></body></html>') == []
    assert _run(html='') == []
