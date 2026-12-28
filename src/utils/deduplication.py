"""
Event deduplication utilities.

This module provides functions to detect and handle duplicate events
from different sources.
"""
import math
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

from src.data.models import Event


# Minimum title overlap for the proximity rules (venue/geo) to treat two
# cross-source events as duplicates. Unrelated events that merely share a busy
# location + time score up to ~0.36 (e.g. a salon vs. a speed-dating night 80m
# away); genuinely-same events titled differently score higher (~0.57 for
# "Book Launch: Jane Doe" vs "Jane Doe Book Launch Party"). 0.45 sits between,
# with margin to absorb SequenceMatcher's mild order-dependence. The very-
# different-length "EVENT at VENUE" case is handled separately by rule 3.
# See rules 4 and 5 in events_are_duplicates().
_DIFF_TITLE_FLOOR = 0.45


def _geo_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine distance in km between two lat/lon points."""
    R = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# Generic leading phrases (normalized) that say what kind of event it is, not
# which one. Two titles sharing only such a phrase are compared on the rest.
# Deliberately a closed list: a shared performer or series name ("Santa Monica
# Symphony: ...") is the event's identity and must keep counting.
_GENERIC_TITLE_PREFIXES = frozenset({
    'opening reception', 'closing reception', 'artist reception', 'reception',
    'opening', 'closing', 'artist talk', 'artists talk', 'gallery talk',
    'book signing', 'book launch', 'screening', 'film screening',
    'workshop', 'class', 'panel', 'in conversation', 'live music',
})

_CONNECTOR_WORDS = frozenset({'with', 'for', 'featuring', 'feat', 'by', 'of', 'and', 'the'})


def _distinct_title_similarity(title1: str, title2: str) -> float:
    """Similarity of two normalized titles with a shared generic lead-in removed.

    Boilerplate prefixes inflate SequenceMatcher: "opening reception peter
    stephens" vs "opening reception daniel robinson 46 to harmony" scores 0.56,
    above _DIFF_TITLE_FLOOR, although the two receptions are different events
    (two galleries in one complex share coordinates and an hour). Only a shared
    leading run that is exactly one of _GENERIC_TITLE_PREFIXES is removed, and
    only when both titles have words left after it; otherwise the plain
    similarity is returned.
    """
    words1, words2 = title1.split(), title2.split()
    shared = 0
    while shared < min(len(words1), len(words2)) and words1[shared] == words2[shared]:
        shared += 1
    # Try the longest generic phrase within the shared run.
    for n in range(shared, 0, -1):
        if ' '.join(words1[:n]) in _GENERIC_TITLE_PREFIXES:
            # "in conversation with X" vs "... with Y": a shared connector after
            # the phrase is boilerplate too.
            while n < shared and words1[n] in _CONNECTOR_WORDS:
                n += 1
            if n < len(words1) and n < len(words2):
                return calculate_similarity(' '.join(words1[n:]), ' '.join(words2[n:]))
            break
    return calculate_similarity(title1, title2)


def calculate_similarity(text1: str, text2: str) -> float:
    """
    Calculate similarity ratio between two strings.

    Args:
        text1: First string
        text2: Second string

    Returns:
        Similarity ratio between 0.0 and 1.0
    """
    if not text1 or not text2:
        return 0.0
    return SequenceMatcher(None, text1.lower(), text2.lower()).ratio()


def normalize_title(title: str) -> str:
    """
    Normalize event title for comparison.

    Removes common variations like quotes, extra whitespace, etc.

    Args:
        title: Event title

    Returns:
        Normalized title
    """
    if not title:
        return ""

    # Convert to lowercase
    normalized = title.lower()

    # Remove different types of quotes
    for quote in ['"', "'", '"', '"', "'", "'"]:
        normalized = normalized.replace(quote, "")

    # Remove special characters but keep alphanumeric and spaces
    import re
    normalized = re.sub(r'[^\w\s]', ' ', normalized)

    # Normalize whitespace
    normalized = ' '.join(normalized.split())

    return normalized


def normalize_venue(venue: str) -> str:
    """
    Normalize venue name for comparison.

    Args:
        venue: Venue name

    Returns:
        Normalized venue name
    """
    if not venue:
        return ""

    # Convert to lowercase
    normalized = venue.lower()

    # Remove common suffixes
    suffixes = [
        ' - los angeles', ' los angeles', ' la',
        ' theater', ' theatre', ' museum', ' gallery',
        ' center', ' centre'
    ]
    for suffix in suffixes:
        if normalized.endswith(suffix):
            normalized = normalized[:-len(suffix)]

    # Normalize whitespace
    normalized = ' '.join(normalized.split())

    return normalized


# Two venues further apart than this are treated as genuinely different places
# when deciding whether similarly-titled events are the same event. Generous
# enough to tolerate imprecise geocoding of the same building.
_DIFFERENT_PLACE_KM = 1.0


# Below this similarity, two titles name different events -- a shared URL alone
# will not collapse them.
_TITLE_COMPATIBILITY = 0.5


def titles_compatible(title_a: str, title_b: str) -> bool:
    """Whether two titles are close enough to be the same listing.

    Venues routinely publish a whole week's programme under a single page URL,
    so the URL on its own cannot establish identity: "SIGNATURE SATURDAYS" was
    being absorbed into "WEEKEND KICK OFF" listed 20 hours earlier under the
    same URL. An absent title cannot contradict the URL, so it passes.
    """
    if not title_a or not title_b:
        return True

    return calculate_similarity(
        normalize_title(title_a), normalize_title(title_b)
    ) >= _TITLE_COMPATIBILITY


def _at_different_places(event1: Event, event2: Event, scores: dict) -> bool:
    """Whether coordinates prove two events are at different places.

    Used to stop a title-only match from merging same-named recurring nights
    held at different venues. Deliberately requires measured coordinates:
    venue *names* are unreliable evidence of difference, because one source
    may name the operator ("Center Theatre Group") where another names the
    room ("Ahmanson Theatre") for the very same event. With no coordinates on
    both sides this returns False, leaving the original behaviour intact.
    """
    lat1, lon1 = getattr(event1, 'latitude', None), getattr(event1, 'longitude', None)
    lat2, lon2 = getattr(event2, 'latitude', None), getattr(event2, 'longitude', None)
    if not (lat1 and lon1 and lat2 and lon2):
        return False

    distance = _geo_distance_km(lat1, lon1, lat2, lon2)
    scores['geo_distance_km'] = distance
    return distance > _DIFFERENT_PLACE_KM


def events_are_duplicates(
    event1: Event,
    event2: Event,
    title_threshold: float = 0.85,
    venue_threshold: float = 0.80,
    date_tolerance_hours: int = 24,
    same_venue_date_hours: int = 3,
) -> Tuple[bool, dict]:
    """
    Determine if two events are duplicates.

    Two events are considered duplicates if:
    1. Same URL (exact match) - HIGHEST PRIORITY
    2. Within date tolerance AND titles are highly similar (>= title_threshold)
    3. Within date tolerance AND titles somewhat similar (>= 0.7) AND venues match
    4. Within same_venue_date_hours AND venues are very similar (>= 0.85)
       — catches cross-source events with different titles at the same venue
    5. Within same_venue_date_hours AND both have GPS coords within 0.15 km
       — catches events where venue names differ but location is the same

    Args:
        event1: First event
        event2: Second event
        title_threshold: Minimum title similarity to consider duplicates (0-1)
        venue_threshold: Minimum venue similarity when combined with title (0-1)
        date_tolerance_hours: How many hours apart events can be (default 24)
        same_venue_date_hours: Tighter tolerance for venue/geo-based matching (default 3)

    Returns:
        Tuple of (is_duplicate: bool, scores: dict with similarity metrics)
    """
    scores = {
        'title_similarity': 0.0,
        'venue_similarity': 0.0,
        'distinct_title_similarity': None,
        'geo_distance_km': None,
        'date_diff_hours': None,
        'same_url': False,
        'same_source': False,
        'match_method': None,
    }

    # PRIORITY 1: exact URL match, provided the titles don't contradict it.
    # A shared URL is the strongest signal available, but it is not proof: many
    # venues hang every event on one page URL, and treating those as one event
    # silently deletes a night's programme.
    if event1.url and event2.url and event1.url.strip() == event2.url.strip():
        # Sharing both a URL and a start time means one event described twice,
        # whatever the titles say. Once the times diverge, the titles have to
        # agree too -- otherwise one night's programme absorbs the next night's
        # off a shared page URL.
        same_moment = (
            event1.event_date is not None
            and event2.event_date is not None
            and abs((event1.event_date - event2.event_date).total_seconds()) < 3600
        )
        if same_moment or titles_compatible(event1.title, event2.title):
            scores['same_url'] = True
            scores['same_source'] = event1.source == event2.source
            scores['match_method'] = 'url'
            return True, scores
        scores['same_url'] = True

    # Check if both events have dates
    if not event1.event_date or not event2.event_date:
        return False, scores

    # Calculate date difference
    # Handle timezone-aware vs naive datetimes
    try:
        date_diff = abs((event1.event_date - event2.event_date).total_seconds() / 3600)
    except TypeError:
        # If one is naive and one is aware, convert both to naive
        date1 = event1.event_date.replace(tzinfo=None) if event1.event_date.tzinfo else event1.event_date
        date2 = event2.event_date.replace(tzinfo=None) if event2.event_date.tzinfo else event2.event_date
        date_diff = abs((date1 - date2).total_seconds() / 3600)

    scores['date_diff_hours'] = date_diff

    # Must be within date tolerance
    if date_diff > date_tolerance_hours:
        return False, scores

    # Check if same source
    scores['same_source'] = event1.source == event2.source
    if scores['same_source']:
        # Same source + same title + same venue + same time = duplicate. Catches
        # a show listed under two URLs by one source (e.g. a venue's own page and
        # its Eventbrite link). Require the venue to match when both are known so
        # aggregator sources (Eventbrite, Meetup) don't merge same-titled events
        # at different venues; the <1h window keeps distinct recurring occurrences
        # on other days/times separate.
        title1 = normalize_title(event1.title)
        title2 = normalize_title(event2.title)
        venue1 = normalize_venue(event1.venue_name)
        venue2 = normalize_venue(event2.venue_name)
        # Require a known, matching venue on both sides. This collapses a show
        # listed by one source under two URLs while staying conservative: when
        # venue info is missing we leave same-source events alone (a scraper may
        # legitimately emit distinct same-titled events with no venue).
        if title1 and title1 == title2 and date_diff < 1 and venue1 and venue1 == venue2:
            scores['title_similarity'] = 1.0
            scores['venue_similarity'] = 1.0
            scores['match_method'] = 'exact_same_source'
            return True, scores
        return False, scores

    # PRIORITY 2: Calculate title similarity
    title1 = normalize_title(event1.title)
    title2 = normalize_title(event2.title)
    scores['title_similarity'] = calculate_similarity(title1, title2)

    # Calculate venue similarity if both have venues
    if event1.venue_name and event2.venue_name:
        venue1 = normalize_venue(event1.venue_name)
        venue2 = normalize_venue(event2.venue_name)
        scores['venue_similarity'] = calculate_similarity(venue1, venue2)

    # Decision logic:
    # 1. Very similar titles = duplicate -- unless the two events are plainly at
    #    different places. Recurring nights share names across venues ("Trivia
    #    Night", "Happy Hour", "Wino Wednesdays" vs "Wine Wednesdays"), and
    #    matching on title alone silently merged one venue's schedule into
    #    another's.
    if scores['title_similarity'] >= title_threshold:
        if not _at_different_places(event1, event2, scores):
            scores['match_method'] = 'title'
            return True, scores

    # 2. Somewhat similar titles + matching venues = duplicate
    if scores['title_similarity'] >= 0.7 and scores['venue_similarity'] >= venue_threshold:
        scores['match_method'] = 'title_venue'
        return True, scores

    # 3. Venue match + "EVENT at VENUE" pattern — catches aggregator listings
    # e.g. "TAUK" (Venice West direct) vs "TAUK at The Venice West" (Shore Hotel listing)
    if scores['venue_similarity'] >= 0.95 and date_diff <= date_tolerance_hours:
        t1, t2 = (title1, title2) if len(title1) <= len(title2) else (title2, title1)
        if len(t1) >= 4 and t2.startswith(t1) and t2[len(t1):].startswith(' at '):
            scores['match_method'] = 'venue_prefix_title'
            return True, scores

    # Rules 4 and 5 match on venue/location proximity instead of title, to catch
    # the same event listed by two sources under different titles. In dense areas
    # (e.g. the Third Street Promenade) that proximity is shared by *unrelated*
    # events too, so gate both on _DIFF_TITLE_FLOOR — otherwise a 7pm salon gets
    # merged with a 7pm speed-dating night 80m away (see the constant for the
    # threshold rationale). The "EVENT at VENUE" case is handled by rule 3 above.

    # 4. Same venue + tight date window — different-title cross-source events
    # Proximity rules compare only what distinguishes the titles, so a shared
    # boilerplate prefix ("Opening Reception: ...") can't carry them over the floor.
    distinct_similarity = _distinct_title_similarity(title1, title2)
    scores['distinct_title_similarity'] = distinct_similarity

    if (date_diff <= same_venue_date_hours
            and scores['venue_similarity'] >= 0.85
            and distinct_similarity >= _DIFF_TITLE_FLOOR):
        scores['match_method'] = 'venue_date'
        return True, scores

    # 5. Same GPS location + tight date window — venue names differ, location matches
    if date_diff <= same_venue_date_hours and distinct_similarity >= _DIFF_TITLE_FLOOR:
        lat1, lon1 = getattr(event1, 'latitude', None), getattr(event1, 'longitude', None)
        lat2, lon2 = getattr(event2, 'latitude', None), getattr(event2, 'longitude', None)
        if lat1 and lon1 and lat2 and lon2:
            dist = _geo_distance_km(lat1, lon1, lat2, lon2)
            scores['geo_distance_km'] = dist
            if dist <= 0.15:
                scores['match_method'] = 'geo_date'
                return True, scores

    return False, scores


def find_duplicate(
    event: Event,
    existing_events: List[Event],
    title_threshold: float = 0.85,
    venue_threshold: float = 0.80,
    date_tolerance_hours: int = 24
) -> Optional[Tuple[Event, dict]]:
    """
    Find if an event is a duplicate of any in the existing list.

    Args:
        event: Event to check
        existing_events: List of existing events to check against
        title_threshold: Minimum title similarity threshold
        venue_threshold: Minimum venue similarity threshold
        date_tolerance_hours: Date tolerance in hours

    Returns:
        Tuple of (duplicate_event, scores) if found, None otherwise
    """
    for existing in existing_events:
        is_dup, scores = events_are_duplicates(
            event, existing,
            title_threshold=title_threshold,
            venue_threshold=venue_threshold,
            date_tolerance_hours=date_tolerance_hours
        )
        if is_dup:
            return existing, scores

    return None


def _is_no_time(dt) -> bool:
    """True if a datetime carries no real time-of-day (midnight default)."""
    return dt is not None and dt.hour == 0 and dt.minute == 0 and dt.second == 0


def _prefer_timed(primary_dt, secondary_dt):
    """Merge two datetimes for the same event, preferring one with a real time.

    A re-scrape often supplies a proper start/end time for a record previously
    stored at midnight (no time parsed). In that case take the secondary so the
    time is corrected; otherwise keep the primary (falling back to secondary).
    """
    if _is_no_time(primary_dt) and secondary_dt is not None and not _is_no_time(secondary_dt):
        return secondary_dt
    return primary_dt or secondary_dt


def _merged_region(primary: Event, secondary: Event) -> str:
    """Region of a merged event.

    A re-scrape by the same source is the source's current word on its tab, so
    it wins: moving a scraper to another region (REGION) moves its stored
    events on the next scrape. Across sources the primary's region is kept,
    since its source is the one kept; falling back to the 'westside' default
    there would quietly move a curated out-of-area event into the main tab.
    """
    if primary.source == secondary.source and getattr(secondary, 'region', None):
        return secondary.region
    return getattr(primary, 'region', None) or getattr(secondary, 'region', None) or 'westside'


def _merged_logo(primary: Event, secondary: Event) -> str:
    """Logo of a merged event: a re-scrape by the same source replaces it, so a
    renamed or replaced logo file reaches the events already stored."""
    if primary.source == secondary.source and secondary.source_logo_url:
        return secondary.source_logo_url
    return primary.source_logo_url or secondary.source_logo_url


def merge_event_data(primary: Event, secondary: Event) -> Event:
    """
    Merge data from two duplicate events, preferring non-empty values.

    The primary event is kept as the base, but missing fields are filled
    from the secondary event.

    Args:
        primary: Primary event (will be updated)
        secondary: Secondary event (source of additional data)

    Returns:
        Merged event
    """
    # A re-scrape that reports "Sold out" with no price is replacing the price
    # with that note; carrying the stored price over would hide it, since cards
    # show a price in preference to the note.
    sold_out = secondary.price is None and 'sold out' in (secondary.price_note or '').lower()

    # Keep primary's ID and source
    merged = Event(
        id=primary.id,
        title=primary.title or secondary.title,
        description=primary.description or secondary.description,
        venue_name=primary.venue_name or secondary.venue_name,
        address=primary.address or secondary.address,
        latitude=primary.latitude if primary.latitude is not None else secondary.latitude,
        longitude=primary.longitude if primary.longitude is not None else secondary.longitude,
        event_date=_prefer_timed(primary.event_date, secondary.event_date),
        end_date=_prefer_timed(primary.end_date, secondary.end_date),
        category=primary.category or secondary.category,
        source=primary.source,  # Keep primary source
        url=primary.url or secondary.url,
        image_url=primary.image_url or secondary.image_url,
        source_logo_url=_merged_logo(primary, secondary),
        price=secondary.price if secondary.price is not None or sold_out else primary.price,
        is_free=secondary.is_free if secondary.is_free is not None else primary.is_free,
        price_note=secondary.price_note,  # Always use secondary's price_note (may be empty to clear old value)
        region=_merged_region(primary, secondary),
        created_at=primary.created_at,
        updated_at=datetime.now()
    )

    # Prefer longer description
    if secondary.description and len(secondary.description) > len(primary.description or ""):
        merged.description = secondary.description

    return merged
