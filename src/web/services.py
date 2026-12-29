"""
Service layer functions for LA Events Aggregator.
Handles business logic for fetching events and computing filter tallies.
"""
import hashlib
import time
import logging
from typing import List, NamedTuple, Optional, Union
from datetime import datetime, timedelta

import config
from src.data.database import is_daytime
from src.data.models import Event
from src.web.state import state, get_favorites


logger = logging.getLogger(__name__)


# In-memory TTL cache for filter tallies (avoids 3 GROUP BY queries per HTMX update)
_tally_cache: dict = {}
_TALLY_TTL = 30  # seconds

# Each side of the switch, as Database.search_events' exhibitions argument.
_EXHIBITIONS_MODE = {'events': 'moments', 'exhibitions': 'open'}


def _get_filter_tallies(
    date_filter: str = 'upcoming',
    category: List[str] = None,
    source: List[str] = None,
    venue: List[str] = None,
    free_only: str = '',
    specific_date: str = '',
    region: str = 'westside',
    show: str = 'events'
):
    """
    Get category and venue tallies based on current filters.

    This function calculates the count of events for each category and venue,
    taking into account the current date, category, venue, and free_only filters.
    When filtering by category, venue counts reflect only those categories.
    When filtering by venue, category counts reflect only those venues.
    """
    # Check TTL cache before running DB queries
    cache_key = hashlib.md5(
        repr(sorted({
            'date_filter': date_filter,
            'category': sorted(category) if category else [],
            'source': sorted(source) if source else [],
            'venue': sorted(venue) if venue else [],
            'free_only': free_only,
            'specific_date': specific_date,
            'region': region,
            'show': show,
        }.items())).encode()
    ).hexdigest()

    cached = _tally_cache.get(cache_key)
    if cached and time.time() - cached['ts'] < _TALLY_TTL:
        return cached['value']

    available_venues = []
    available_categories = {}

    try:
        available_categories, available_venues, free_events_count = state.db.get_filter_tallies(
            date_filter=date_filter,
            categories=category,
            sources=source,
            free_only=free_only,
            specific_date=specific_date,
            region=region,
            min_venue_count=3,
            exhibitions=_EXHIBITIONS_MODE[show]
        )
    except Exception as e:
        logger.error(f"Error getting filter tallies: {e}", exc_info=True)
        free_events_count = 0

    result = (available_categories, available_venues, free_events_count)
    _tally_cache[cache_key] = {'value': result, 'ts': time.time()}
    return result


def _fetch_events(
    q: str = '',
    date_filter: str = 'upcoming',
    category: List[str] = None,
    source: List[str] = None,
    venue: List[str] = None,
    free_only: str = '',
    specific_date: str = '',
    favorites_only: str = '',
    session=None,
    time_of_day: List[str] = None,
    region: str = 'westside',
    limit: int = 100,
    exhibitions: str = 'moments',
    count_only: bool = False
) -> Union[List[Event], int]:
    """
    Helper function to fetch events with consistent filter-building logic.

    Args:
        q: Search query string
        date_filter: Date filter (upcoming, today, this_week, etc.)
        category: List of category filters (from multiple checkboxes)
        source: List of source filters (from multiple checkboxes)
        venue: List of venue name filters (from multiple checkboxes)
        free_only: Free events filter ('true' or empty string)
        specific_date: Specific date in YYYY-MM-DD format (when date_filter is 'specific_date')
        favorites_only: Show favorites only ('true' or empty string)
        session: Session object for accessing favorites
        region: Which tab's events to return ('nearby', 'westside' or 'beyond')
        limit: Maximum number of events to return
        exhibitions: 'moments' (openings and last weeks) or 'open' (only the
            exhibitions open in the period), see Database.search_events
        count_only: Return how many match, whatever the limit

    Returns:
        List of Event objects matching the filters
    """
    # Handle category filtering - if no categories selected, show all
    categories = category if category and len(category) > 0 else None

    # Handle source filtering - if no sources selected, show all
    sources = source if source and len(source) > 0 else None

    # Handle venue filtering - if no venues selected, show all
    venues = venue if venue and len(venue) > 0 else None

    # Convert free_only to boolean
    is_free = True if free_only == 'true' else None

    # Time-of-day buckets (morning/afternoon/evening/night); None = all times
    times_of_day = time_of_day if time_of_day and len(time_of_day) > 0 else None

    filters = dict(
        query=q if q else None,
        date_filter=date_filter,
        specific_date=specific_date,
        categories=categories,
        sources=sources,
        venues=venues,
        is_free=is_free,
        times_of_day=times_of_day,
        region=region,
        exhibitions=exhibitions
    )
    if count_only:
        return state.search.count(**filters)
    events = state.search.search(limit=limit, **filters)

    # For today/tomorrow filters, adjust multi-day events' display date
    # so a run shows "today" instead of its original start date.
    if date_filter in ('today', 'tomorrow') and exhibitions == 'moments' and events:
        now = datetime.now()
        if date_filter == 'today':
            target = now.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            target = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

        for event in events:
            if event.event_date and event.end_date and not event.is_exhibition:
                # Strip tzinfo for safe comparison (all dates are LA local)
                evt_date = event.event_date.replace(tzinfo=None) if hasattr(event.event_date, 'tzinfo') and event.event_date.tzinfo else event.event_date
                if evt_date < target:
                    event.event_date = target
        # Re-sort so adjusted events don't appear before today's events.
        def _sort_key(e):
            d = e.listed_on or e.event_date or datetime.max
            return d.replace(tzinfo=None) if hasattr(d, 'tzinfo') and d.tzinfo else d
        events.sort(key=_sort_key)

    return events


class Results(NamedTuple):
    """What the page lists, and the totals on the Events / Exhibitions switch."""
    events: List[Event]
    show: str              # which side is listed: 'events' or 'exhibitions'
    date_filter: str
    event_count: int
    exhibition_count: int  # 0 for an evening or night out, when museums are shut


def _fetch_results(show: str = 'events', date_filter: str = 'upcoming', time_of_day: List[str] = None,
                   limit: int = 100, **filters) -> Results:
    """
    Fetch one side of the Events / Exhibitions switch, and count both.

    Exhibitions stay open for weeks or months, so they would bury what happens
    at a set time; each date view keeps the two apart. Takes the same filters
    as _fetch_events.
    """
    if date_filter == 'on_view':  # links from when exhibitions were a When option
        show, date_filter = 'exhibitions', 'upcoming'
    daytime = is_daytime(time_of_day)
    if show != 'exhibitions' or not daytime:
        show = 'events'
    filters.update(date_filter=date_filter, time_of_day=time_of_day)

    if show == 'exhibitions':
        events = _fetch_events(limit=config.MAP_MAX_EVENTS, exhibitions='open', **filters)
        return Results(events, show, date_filter, _fetch_events(count_only=True, **filters), len(events))
    events = _fetch_events(limit=limit, **filters)
    return Results(
        events, show, date_filter,
        len(events) if len(events) < limit else _fetch_events(count_only=True, **filters),
        _fetch_events(exhibitions='open', count_only=True, **filters) if daytime else 0,
    )
