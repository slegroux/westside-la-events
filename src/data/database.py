"""
Database connection and operations for the LA Events Aggregator.
Uses SQLite with full-text search capabilities.
"""
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set, Union
from contextlib import contextmanager

from .models import EXHIBITION_CATEGORIES, PERMANENT_AFTER, Event
from src.utils.geo_filter import nearby_sql_condition
from src.utils.deduplication import (
    events_are_duplicates,
    find_duplicate,
    merge_event_data,
    normalize_title,
    normalize_venue,
    titles_compatible,
)
import config

from zoneinfo import ZoneInfo

_LA_TZ = ZoneInfo("America/Los_Angeles")

# An exhibition in SQL (Event.is_exhibition). Test it with IS / IS NOT 1: a
# missing category makes it NULL.
_EXHIBITION_SQL = (
    "(end_date IS NOT NULL AND substr(end_date, 1, 10) > substr(event_date, 1, 10) "
    f"AND category IN {EXHIBITION_CATEGORIES})"
)
_PERMANENT_SQL = (
    "(julianday(substr(end_date, 1, 10)) - julianday(substr(event_date, 1, 10)) "
    f"> {PERMANENT_AFTER.days})"
)
# Museums and galleries open in the day: an exhibition with no start time
# counts as a morning and afternoon outing, never an evening or night one.
_EXHIBITION_TIMES = ('morning', 'afternoon')

# event_date and end_date as plain days. Some values carry a timezone offset
# though all times are LA local; date() would shift those to UTC.
_D = "substr(event_date, 1, 10)"
_E = "substr(end_date, 1, 10)"
_TODAY = "date('now', 'localtime')"
# Floor for multi-day: only include events that started within 90 days
# to filter out recurring shows stored as year-long spans. Museum and
# gallery shows really do run that long, so art is exempt -- except
# an old copy of a show its source has since re-listed with a later
# start (Timeout LA does this).
_FLOOR = "date('now', 'localtime', '-90 days')"
_LONG_RUN_OK = (
    "(category IN ('Art', 'Art Shows & Galleries') AND NOT EXISTS ("
    "SELECT 1 FROM events AS newer WHERE newer.url = events.url "
    "AND newer.url != '' AND newer.source = events.source "
    "AND newer.event_date > events.event_date "
    "AND substr(newer.end_date, 1, 10) = substr(events.end_date, 1, 10)))"
)


def is_daytime(times_of_day) -> bool:
    """True when the chosen times of day (none = any) include museum hours."""
    return not times_of_day or bool(set(times_of_day) & set(_EXHIBITION_TIMES))


def _date_window(date_filter: Optional[str], specific_date: str = '') -> Tuple[str, Optional[str]]:
    """First and last day (SQL expressions) a date filter covers; no last day
    for an open-ended one."""
    if date_filter == 'specific_date' and specific_date:
        try:
            day = f"'{datetime.strptime(specific_date, '%Y-%m-%d'):%Y-%m-%d}'"
            return day, day
        except ValueError:
            pass
    tomorrow = "date('now', 'localtime', '+1 day')"
    return {
        'today': (_TODAY, _TODAY),
        'tomorrow': (tomorrow, tomorrow),
        'today_tomorrow': (_TODAY, tomorrow),
        'this_week': (_TODAY, "date('now', 'localtime', 'weekday 0')"),  # through Sunday
        # The coming Sunday (today, on a Sunday) and the day before, if it isn't past.
        'this_weekend': (f"MAX({_TODAY}, date('now', 'localtime', 'weekday 0', '-1 day'))",
                         "date('now', 'localtime', 'weekday 0')"),
        'this_month': (_TODAY, "date('now', 'localtime', 'start of month', '+1 month', '-1 day')"),
    }.get(date_filter or '', (_TODAY, None))


def _open_exhibitions_sql(first: str, last: Optional[str]) -> str:
    """Exhibitions open at some point in the window (on its first day when it
    has no end)."""
    return (f"({_EXHIBITION_SQL} AND ({_D} >= {_FLOOR} OR {_LONG_RUN_OK})"
            f" AND {_D} <= {last or first} AND {_E} >= {first})")


def _closing_sql(first: str, last: Optional[str]) -> str:
    """Exhibitions already open when the window starts and closing within a week."""
    return (f"({_open_exhibitions_sql(first, last)} AND {_D} < {first}"
            f" AND {_E} <= date({first}, '+6 days'))")


def _to_naive_local(dt: Optional[datetime]) -> Optional[datetime]:
    """
    Coerce a datetime to naive LA-local time.

    Stored event_date strings are a mix of naive (LA-local) and offset-aware
    values (e.g. '2026-03-20 19:00:00-07:00'), so datetime.fromisoformat()
    yields both shapes. Subtracting an aware datetime from a naive one raises
    TypeError, which previously crashed duplicate detection mid-insert. Strip
    everything to naive LA-local so date math is always comparable.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(_LA_TZ).replace(tzinfo=None)


def sanitize_fts_query(query: str) -> str:
    """
    Sanitize user input for FTS5 MATCH queries to prevent syntax errors.

    FTS5 has special characters and operators that can cause errors:
    - Quotes (", ') for phrase searches
    - Operators (AND, OR, NOT, NEAR, *)
    - Parentheses for grouping
    - Special prefixes (^, +, -)

    This function wraps the query in double quotes to treat it as a phrase search,
    escaping any internal quotes to prevent injection.

    Args:
        query: Raw user search query

    Returns:
        Sanitized query safe for FTS5 MATCH
    """
    if not query or not query.strip():
        return '""'

    # Turn control characters into spaces (a NUL makes FTS5 report an
    # unterminated string), then drop leading/trailing whitespace
    query = ''.join(' ' if ch < ' ' else ch for ch in query).strip()
    if not query:
        return '""'

    # Escape double quotes by doubling them (FTS5 phrase search syntax)
    query = query.replace('"', '""')

    # Wrap in quotes to treat as phrase search
    # This prevents special operators from being interpreted
    return f'"{query}"'


class Database:
    """Database manager for events."""

    def __init__(self, db_path: str = "data/events.db"):
        """Initialize database connection."""
        self.db_path = db_path
        # Ensure data directory exists
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def get_connection(self):
        """Context manager for database connections."""
        # Use longer timeout for better concurrent access
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row

        # Set busy timeout to 30 seconds
        conn.execute('PRAGMA busy_timeout=30000')

        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def _enable_wal_mode(self):
        """Enable WAL mode for better concurrent access. Call once during initialization."""
        try:
            conn = sqlite3.connect(self.db_path, timeout=30.0)
            # Enable WAL mode for concurrent reads and writes
            conn.execute('PRAGMA journal_mode=WAL')
            conn.commit()
            conn.close()
        except Exception as e:
            # WAL mode enablement failed, but continue anyway
            # (may not be supported on some filesystems)
            pass

    @staticmethod
    def snapshot_db(source_path: str, target_path: str) -> None:
        """
        Create a consistent WAL-safe snapshot of a SQLite database.

        Why: WAL mode keeps uncommitted-to-main pages in `<db>-wal`. A naive
        file copy of `<db>` alone can omit committed rows. SQLite's backup API
        produces a single self-contained file with all data flushed.
        """
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()

        src = sqlite3.connect(source_path, timeout=30.0)
        try:
            dst = sqlite3.connect(str(target), timeout=30.0)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()

    def init_db(self):
        """Initialize database schema."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Create events table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT,
                    venue_name TEXT,
                    address TEXT,
                    latitude REAL,
                    longitude REAL,
                    event_date TIMESTAMP,
                    end_date TIMESTAMP,
                    category TEXT,
                    source TEXT NOT NULL,
                    url TEXT,
                    image_url TEXT,
                    source_logo_url TEXT,
                    price REAL,
                    is_free INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Add columns if they don't exist (migration)
            try:
                cursor.execute("ALTER TABLE events ADD COLUMN source_logo_url TEXT")
            except sqlite3.OperationalError:
                pass  # Column already exists

            try:
                cursor.execute("ALTER TABLE events ADD COLUMN price REAL")
            except sqlite3.OperationalError:
                pass  # Column already exists

            try:
                cursor.execute("ALTER TABLE events ADD COLUMN is_free INTEGER DEFAULT 0")
            except sqlite3.OperationalError:
                pass  # Column already exists

            try:
                cursor.execute("ALTER TABLE events ADD COLUMN price_note TEXT DEFAULT ''")
            except sqlite3.OperationalError:
                pass  # Column already exists

            try:
                # 'westside' for the core coverage area, 'beyond' for curated
                # sources elsewhere in LA County shown in their own tab.
                cursor.execute(
                    "ALTER TABLE events ADD COLUMN region TEXT DEFAULT 'westside'"
                )
            except sqlite3.OperationalError:
                pass  # Column already exists

            # Create indexes for common queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_event_date
                ON events(event_date)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_category
                ON events(category)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_source
                ON events(source)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_location
                ON events(latitude, longitude)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_is_free
                ON events(is_free)
            """)

            # Composite indexes for common filter combinations
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_date_category
                ON events(event_date, category)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_date_source
                ON events(event_date, source)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_date_is_free
                ON events(event_date, is_free)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_url_event_date
                ON events(url, event_date)
            """)

            # Create full-text search virtual table
            cursor.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
                    title,
                    description,
                    venue_name,
                    content=events,
                    content_rowid=id
                )
            """)

            # Create triggers to keep FTS table in sync
            # Drop existing triggers to allow updates
            cursor.execute("DROP TRIGGER IF EXISTS events_ai")
            cursor.execute("DROP TRIGGER IF EXISTS events_ad")
            cursor.execute("DROP TRIGGER IF EXISTS events_bu")
            cursor.execute("DROP TRIGGER IF EXISTS events_au")

            cursor.execute("""
                CREATE TRIGGER events_ai AFTER INSERT ON events BEGIN
                    INSERT INTO events_fts(rowid, title, description, venue_name)
                    VALUES (new.id, new.title, new.description, new.venue_name);
                END
            """)

            cursor.execute("""
                CREATE TRIGGER events_ad AFTER DELETE ON events BEGIN
                    DELETE FROM events_fts WHERE rowid = old.id;
                END
            """)

            # For UPDATE, we need TWO triggers: BEFORE to delete, AFTER to insert
            # This avoids the "database disk image is malformed" error with FTS5
            cursor.execute("""
                CREATE TRIGGER events_bu BEFORE UPDATE ON events BEGIN
                    DELETE FROM events_fts WHERE rowid = old.id;
                END
            """)

            cursor.execute("""
                CREATE TRIGGER events_au AFTER UPDATE ON events BEGIN
                    INSERT INTO events_fts(rowid, title, description, venue_name)
                    VALUES (new.id, new.title, new.description, new.venue_name);
                END
            """)

        # Enable WAL mode after schema is created
        self._enable_wal_mode()

    def insert_event(
        self,
        event: Event,
        check_duplicates: bool = True,
        merge_if_duplicate: bool = True
    ) -> Tuple[int, bool]:
        """
        Insert a new event and return its ID.

        Args:
            event: Event to insert
            check_duplicates: Whether to check for duplicates before inserting
            merge_if_duplicate: If duplicate found, merge data and update instead

        Returns:
            Tuple of (event_id, was_duplicate)
            - event_id: ID of inserted or existing event
            - was_duplicate: True if duplicate was found and handled
        """
        # Normalize incoming dates to naive LA-local so duplicate detection and
        # storage never mix naive/aware datetimes (most scrapers already do this
        # via create_event, but guard here for any that build Event directly).
        event.event_date = _to_naive_local(event.event_date)
        event.end_date = _to_naive_local(event.end_date)

        # Check for duplicates if requested
        if check_duplicates:
            duplicate_result = self.find_duplicate_event(event)
            if duplicate_result:
                existing_event, scores = duplicate_result
                if merge_if_duplicate:
                    # Shore Hotel is low-priority: if the existing event is Shore Hotel
                    # and the new event is from a richer source, use new event as primary
                    # so its URL, image, and description take precedence.
                    LOW_PRIORITY_SOURCES = {'Shore Hotel'}
                    if existing_event.source in LOW_PRIORITY_SOURCES and event.source not in LOW_PRIORITY_SOURCES:
                        merged = merge_event_data(event, existing_event)
                        merged.id = existing_event.id
                        merged.created_at = existing_event.created_at
                    else:
                        merged = merge_event_data(existing_event, event)
                    self.update_event(merged)
                    return existing_event.id, True
                else:
                    # Don't insert, just return existing ID
                    return existing_event.id, True

        # No duplicate found, insert new event
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO events (
                    title, description, venue_name, address,
                    latitude, longitude, event_date, end_date,
                    category, source, url, image_url, source_logo_url,
                    price, is_free, price_note, region
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.title, event.description, event.venue_name, event.address,
                event.latitude, event.longitude, event.event_date, event.end_date,
                event.category, event.source, event.url, event.image_url, event.source_logo_url,
                event.price, event.is_free, event.price_note, event.region
            ))
            return cursor.lastrowid, False

    def update_event(self, event: Event) -> bool:
        """Update an existing event."""
        if not event.id:
            return False

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE events SET
                    title = ?, description = ?, venue_name = ?, address = ?,
                    latitude = ?, longitude = ?, event_date = ?, end_date = ?,
                    category = ?, source = ?, url = ?, image_url = ?, source_logo_url = ?,
                    price = ?, is_free = ?, price_note = ?, region = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (
                event.title, event.description, event.venue_name, event.address,
                event.latitude, event.longitude, event.event_date, event.end_date,
                event.category, event.source, event.url, event.image_url, event.source_logo_url,
                event.price, event.is_free, event.price_note, event.region,
                event.id
            ))
            return cursor.rowcount > 0

    def get_event(self, event_id: int) -> Optional[Event]:
        """Get a single event by ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM events WHERE id = ?", (event_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_event(row)
            return None

    def delete_event(self, event_id: int) -> bool:
        """Delete an event by ID."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM events WHERE id = ?", (event_id,))
            return cursor.rowcount > 0

    def update_event_category(self, event_id: int, category: str) -> bool:
        """Update the category of an event."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE events
                SET category = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (category, event_id))
            return cursor.rowcount > 0

    @staticmethod
    def _date_sql(date_filter: str, specific_date: str = '') -> Tuple[str, list]:
        """
        Build a SQL condition fragment for the given date filter.

        Some event_date values include timezone offsets (e.g.
        '2026-03-20 19:00:00-07:00') even though all times are LA local.
        SQLite's date() converts those to UTC before extracting the date,
        which shifts evening events to the next day.  Use substr() to
        extract the raw YYYY-MM-DD prefix so comparisons stay in local time.

        Returns:
            (sql_condition, params) – sql_condition contains no trailing AND;
            params is a list of values to bind (usually empty except for
            specific_date mode which binds two datetime objects).
        """
        # _on: event is active on a specific date.
        # Used for "today"/"tomorrow" — includes multi-day events (exhibitions)
        # so that days with no new single-day events still show content.
        def _on(date_expr):
            return (
                f"({_D} = {date_expr}"
                f" OR (({_D} >= {_FLOOR} OR {_LONG_RUN_OK}) AND {_D} <= {date_expr}"
                f" AND {_E} >= {date_expr} AND end_date IS NOT NULL))"
            )

        _FIXED = {
            'today':        _on("date('now', 'localtime')"),
            'tomorrow':     _on("date('now', 'localtime', '+1 day')"),
            'today_tomorrow': (
                f"{_D} BETWEEN date('now', 'localtime') "
                "AND date('now', 'localtime', '+1 day')"
            ),
            'this_week': "{} BETWEEN {} AND {}".format(_D, *_date_window('this_week')),
            'this_weekend': "{} BETWEEN {} AND {}".format(_D, *_date_window('this_weekend')),
            'this_month': (
                f"strftime('%Y-%m', {_D}) = strftime('%Y-%m', 'now', 'localtime')"
            ),
        }
        if date_filter == 'specific_date' and specific_date:
            try:
                date_obj = datetime.strptime(specific_date, '%Y-%m-%d')
                end_dt = date_obj + timedelta(days=1)
                return "event_date >= ? AND event_date < ?", [date_obj, end_dt]
            except ValueError:
                pass  # fall through to 'upcoming'
        return _FIXED.get(date_filter, f"{_D} >= date('now', 'localtime')"), []

    @classmethod
    def _listing_sql(cls, date_filter: str, specific_date: str = '', exhibitions: Optional[str] = None,
                     daytime: bool = True) -> Tuple[str, list]:
        """The date condition, with exhibitions treated as search_events describes."""
        window = _date_window(date_filter, specific_date)
        if exhibitions == 'open':
            return _open_exhibitions_sql(*window), []
        cond, params = cls._date_sql(date_filter, specific_date)
        if exhibitions == 'moments':
            cond = (f"({cond} AND ({_EXHIBITION_SQL} IS NOT 1"
                    f" OR ({_D} >= {window[0]} AND NOT {_PERMANENT_SQL})))")
            if daytime:
                cond = f"({cond} OR {_closing_sql(*window)})"
        return cond, params

    def search_events(
        self,
        query: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        date_filter: Optional[str] = None,
        categories: Optional[List[str]] = None,
        sources: Optional[List[str]] = None,
        venues: Optional[List[str]] = None,
        min_lat: Optional[float] = None,
        max_lat: Optional[float] = None,
        min_lng: Optional[float] = None,
        max_lng: Optional[float] = None,
        is_free: Optional[bool] = None,
        times_of_day: Optional[List[str]] = None,
        region: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
        specific_date: str = '',
        exhibitions: Optional[str] = None,
        count_only: bool = False
    ) -> Union[List[Event], int]:
        """
        Search events with various filters.

        Args:
            query: Full-text search query
            start_date: Start date (datetime object) - for backwards compatibility
            end_date: End date (datetime object) - for backwards compatibility
            date_filter: SQLite-based date filter ('today', 'tomorrow', 'this_week', etc.)
                        This takes precedence over start_date/end_date for consistency with tallies
            categories: List of category filters
            sources: List of source filters
            venues: List of venue_name filters
            min_lat: Minimum latitude
            max_lat: Maximum latitude
            min_lng: Minimum longitude
            max_lng: Maximum longitude
            is_free: Filter for free events
            limit: Maximum results
            offset: Pagination offset
            specific_date: The day (YYYY-MM-DD) for date_filter 'specific_date'
            exhibitions: How date_filter treats exhibitions. None lists them like
                any event. 'moments' keeps only those opening in the window or
                in their last week, so shows open for months don't crowd out
                dated events. 'open' returns only exhibitions, all those open
                in the window.
            count_only: Return how many events match, ignoring limit and offset
        """
        window = _date_window(date_filter, specific_date)
        closing = _closing_sql(*window)

        with self.get_connection() as conn:
            cursor = conn.cursor()

            conditions = []
            params = []

            # Full-text search
            if query:
                conditions.append("""
                    id IN (SELECT rowid FROM events_fts WHERE events_fts MATCH ?)
                """)
                params.append(sanitize_fts_query(query))

            # Date filtering
            if date_filter:
                cond, cond_params = self._listing_sql(
                    date_filter, specific_date, exhibitions, is_daytime(times_of_day))
                conditions.append(cond)
                params.extend(cond_params)
            elif start_date or end_date:
                # Fall back to Python datetime for backwards compatibility
                if start_date:
                    conditions.append("event_date >= ?")
                    params.append(start_date)
                if end_date:
                    conditions.append("event_date < ?")
                    params.append(end_date)

            # Categories
            if categories:
                placeholders = ','.join('?' * len(categories))
                conditions.append(f"category IN ({placeholders})")
                params.extend(categories)

            # Sources
            if region:
                # Events predating the region column default to the Westside
                # tab, so a NULL counts as 'westside' rather than vanishing.
                if region == 'westside':
                    conditions.append("(region IS NULL OR region = 'westside')")
                elif region == 'nearby':
                    # Distance from downtown Santa Monica, whatever the tab tag.
                    conditions.append(nearby_sql_condition())
                else:
                    conditions.append("region = ?")
                    params.append(region)

            if sources:
                placeholders = ','.join('?' * len(sources))
                conditions.append(f"source IN ({placeholders})")
                params.extend(sources)

            # Venues (venue_name filter)
            if venues:
                placeholders = ','.join('?' * len(venues))
                conditions.append(f"venue_name IN ({placeholders})")
                params.extend(venues)

            # Free events filter
            if is_free is not None:
                conditions.append("is_free = ?")
                params.append(1 if is_free else 0)

            # Time-of-day filter (by the event's local hour). Timeless 00:00
            # events (all-day / TBD) never match a time bucket, except
            # exhibitions, which count as daytime (see _EXHIBITION_TIMES).
            if times_of_day:
                _TOD_BUCKETS = {
                    'morning':   ['05', '06', '07', '08', '09', '10', '11'],
                    'afternoon': ['12', '13', '14', '15', '16'],
                    'evening':   ['17', '18', '19', '20'],
                    'night':     ['21', '22', '23'],
                }
                hours = [h for b in times_of_day for h in _TOD_BUCKETS.get(b, [])]
                if hours:
                    placeholders = ','.join('?' * len(hours))
                    by_hour = f"substr(event_date, 12, 2) IN ({placeholders})"
                    if is_daytime(times_of_day):
                        conditions.append(
                            f"({by_hour} OR (substr(event_date, 12, 5) = '00:00' AND {_EXHIBITION_SQL}))"
                        )
                    else:
                        conditions.append(by_hour)
                    params.extend(hours)

            # Geographic bounds
            # Note: Allow events with NULL coordinates to pass through (they can't be geographically filtered).
            # Explicitly-allowlisted venues (e.g. IO Music Academy LA) are exempt from the
            # bounding box so out-of-area venues included by the owner's choice still display.
            geo_parts = []
            geo_params = []
            if min_lat is not None and max_lat is not None:
                geo_parts.append("(latitude IS NULL OR latitude BETWEEN ? AND ?)")
                geo_params.extend([min_lat, max_lat])
            if min_lng is not None and max_lng is not None:
                geo_parts.append("(longitude IS NULL OR longitude BETWEEN ? AND ?)")
                geo_params.extend([min_lng, max_lng])
            if geo_parts:
                from src.utils.geo_filter import WESTSIDE_VENUE_ALLOWLIST
                in_bounds = " AND ".join(geo_parts)
                allow_parts = " OR ".join("LOWER(venue_name) LIKE ?" for _ in WESTSIDE_VENUE_ALLOWLIST)
                if allow_parts:
                    conditions.append(f"(({in_bounds}) OR ({allow_parts}))")
                    params.extend(geo_params)
                    params.extend(f"%{term}%" for term in WESTSIDE_VENUE_ALLOWLIST)
                else:
                    conditions.append(f"({in_bounds})")
                    params.extend(geo_params)

            if count_only:
                where = " AND ".join(conditions) or "1"
                return cursor.execute(f"SELECT COUNT(*) FROM events WHERE {where}", params).fetchone()[0]

            # Build query
            sql = "SELECT * FROM events"
            if exhibitions == 'moments':
                # A show in its last week is listed on its closing day (or the
                # window's last day), after that day's events.
                day = f"MIN({_E}, {window[1]})" if window[1] else _E
                sql = f"SELECT *, CASE WHEN {closing} THEN {day} || ' 23:59:59' END AS listed_on FROM events"
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            if exhibitions == 'open':
                # Closing soonest first; permanent exhibits, which never
                # close, after every temporary show.
                sql += f" ORDER BY {_PERMANENT_SQL}, {_E}, title LIMIT ? OFFSET ?"
            elif exhibitions == 'moments':
                sql += " ORDER BY COALESCE(listed_on, event_date) LIMIT ? OFFSET ?"
            else:
                sql += " ORDER BY event_date ASC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(sql, params)
            rows = cursor.fetchall()
            return [self._row_to_event(row) for row in rows]

    def get_filter_tallies(
        self,
        date_filter: str = 'upcoming',
        categories: Optional[List[str]] = None,
        sources: Optional[List[str]] = None,
        free_only: str = '',
        specific_date: str = '',
        region: Optional[str] = None,
        min_venue_count: int = 3,
        exhibitions: Optional[str] = None
    ) -> Tuple[Dict[str, int], List[Tuple[str, int]], int]:
        """
        Get filter tallies for categories/venues and count of free events.

        Returns:
            Tuple(category_counts, venue_counts, free_events_count)
        """
        available_categories: Dict[str, int] = {}
        available_venues: List[Tuple[str, int]] = []
        free_events_count = 0

        with self.get_connection() as conn:
            # Build WHERE clause based on filters
            conditions: List[str] = []
            params: List = []

            # Always filter out NULL sources and categories
            base_conditions = ["source IS NOT NULL", "category IS NOT NULL"]

            # Keep the tallies on the same side of the region split as the
            # results, so a tab never offers venue/category filters for events
            # it cannot show. base_conditions is reused by three queries that
            # each carry their own parameter list, so this condition is kept
            # parameter-free -- a bound value here would misalign the
            # placeholders in the free-count query.
            if region == 'westside':
                base_conditions.append("(region IS NULL OR region = 'westside')")
            elif region == 'beyond':
                base_conditions.append("region = 'beyond'")
            elif region == 'nearby':
                base_conditions.append(nearby_sql_condition())

            # The coarse Westside box only applies when no tab is chosen; a tab's
            # events were placed by the full location check at scrape time (see
            # EventSearch.search). NULL coordinates pass (can't be filtered).
            if config.ENABLE_GEOGRAPHIC_FILTERING and region is None:
                base_conditions.append(
                    f"(latitude IS NULL OR (latitude >= {config.WESTSIDE_BOUNDS['min_lat']} "
                    f"AND latitude <= {config.WESTSIDE_BOUNDS['max_lat']}))"
                )
                base_conditions.append(
                    f"(longitude IS NULL OR (longitude >= {config.WESTSIDE_BOUNDS['min_lng']} "
                    f"AND longitude <= {config.WESTSIDE_BOUNDS['max_lng']}))"
                )

            # Date filter
            date_cond, date_params = self._listing_sql(date_filter, specific_date, exhibitions)
            conditions.append(date_cond)
            params.extend(date_params)

            # Free events filter for category and venue tallies
            if free_only == 'true':
                conditions.append("is_free = 1")

            # Get category counts (filtered by selected sources if provided)
            category_conditions = list(conditions)
            category_params = list(params)
            if sources:
                placeholders = ','.join('?' * len(sources))
                category_conditions.append(f"source IN ({placeholders})")
                category_params.extend(sources)

            category_where = " AND ".join(base_conditions + category_conditions)
            cursor = conn.execute(f"""
                SELECT category, COUNT(*) as count
                FROM events
                WHERE {category_where}
                GROUP BY category
                ORDER BY category
            """, category_params)
            available_categories = {row[0]: row[1] for row in cursor.fetchall()}

            # Get venue counts (filtered by selected categories if provided)
            venue_conditions = list(conditions)
            venue_params = list(params)
            if categories:
                placeholders = ','.join('?' * len(categories))
                venue_conditions.append(f"category IN ({placeholders})")
                venue_params.extend(categories)

            venue_where = " AND ".join(base_conditions + venue_conditions)
            cursor = conn.execute(f"""
                SELECT venue_name, COUNT(*) as count
                FROM events
                WHERE {venue_where}
                  AND venue_name IS NOT NULL AND venue_name != ''
                GROUP BY venue_name
                HAVING count >= ?
                ORDER BY count DESC
            """, venue_params + [min_venue_count])
            available_venues = [(row[0], row[1]) for row in cursor.fetchall()]

            # Get free events count (ignore free_only toggle itself)
            free_cond, free_params_date = date_cond, date_params
            free_conditions: List[str] = [free_cond]
            free_params: List = list(free_params_date)

            if categories:
                placeholders = ','.join('?' * len(categories))
                free_conditions.append(f"category IN ({placeholders})")
                free_params.extend(categories)

            if sources:
                placeholders = ','.join('?' * len(sources))
                free_conditions.append(f"source IN ({placeholders})")
                free_params.extend(sources)

            free_conditions.append("is_free = 1")
            free_where = " AND ".join(base_conditions + free_conditions)
            cursor = conn.execute(f"""
                SELECT COUNT(*) as count
                FROM events
                WHERE {free_where}
            """, free_params)
            result = cursor.fetchone()
            free_events_count = result[0] if result else 0

        return available_categories, available_venues, free_events_count

    def prune_stale_events(self, source: str, keep_ids: Set[int]) -> int:
        """Drop a source's future events that its latest scrape no longer lists.

        Without this, an event that disappears from its source lives in the
        database forever: prod accumulated 14 copies of one Oktoberfest listing
        because each run added a fresh row and nothing ever retired the old
        ones.

        Only future events and permanent exhibits (whose closing date is a
        placeholder decades out, so nothing else would ever retire them) are
        considered -- past events are the archive and are left alone. Callers must not invoke this for a scrape that failed
        or returned nothing, or a transient outage would wipe the source.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            rows = cursor.execute(
                "SELECT id FROM events "
                "WHERE source = ? AND (event_date >= datetime('now', 'localtime') "
                "OR julianday(substr(end_date, 1, 10)) - julianday(substr(event_date, 1, 10)) > ?)",
                (source, PERMANENT_AFTER.days),
            ).fetchall()

            stale = [row[0] for row in rows if row[0] not in keep_ids]
            if not stale:
                return 0

            # Chunked to stay clear of SQLite's variable limit.
            removed = 0
            for start in range(0, len(stale), 500):
                chunk = stale[start:start + 500]
                placeholders = ','.join('?' * len(chunk))
                cursor.execute(
                    f"DELETE FROM events WHERE id IN ({placeholders})", chunk
                )
                removed += cursor.rowcount
            return removed

    def get_all_events(self, limit: Optional[int] = None, offset: int = 0) -> List[Event]:
        """Get all events with optional pagination."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            if limit is None:
                # Get all events without limit
                cursor.execute("""
                    SELECT * FROM events
                    ORDER BY event_date ASC
                """)
            else:
                cursor.execute("""
                    SELECT * FROM events
                    ORDER BY event_date ASC
                    LIMIT ? OFFSET ?
                """, (limit, offset))
            rows = cursor.fetchall()
            return [self._row_to_event(row) for row in rows]

    def get_upcoming_events(self, limit: int = 100) -> List[Event]:
        """Get upcoming events."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM events
                WHERE substr(event_date, 1, 10) >= date('now', 'localtime')
                ORDER BY event_date ASC
                LIMIT ?
            """, (limit,))
            rows = cursor.fetchall()
            return [self._row_to_event(row) for row in rows]

    def get_events_by_date_range(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> List[Event]:
        """Get events within a date range."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM events
                WHERE event_date BETWEEN ? AND ?
                ORDER BY event_date ASC
            """, (start_date, end_date))
            rows = cursor.fetchall()
            return [self._row_to_event(row) for row in rows]

    def event_exists(self, url: str, event_date: datetime) -> bool:
        """Check if an event already exists by URL and date."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM events
                WHERE url = ? AND event_date = ?
            """, (url, event_date))
            count = cursor.fetchone()[0]
            return count > 0

    def find_duplicate_event(
        self,
        event: Event,
        date_tolerance_hours: int = 24
    ) -> Optional[Tuple[Event, dict]]:
        """
        Find if an event is a duplicate of any existing event in the database.

        This method uses a two-phase approach for efficiency:
        1. First checks for exact URL match (fastest, most reliable)
        2. Falls back to date-based similarity matching if no URL match

        Args:
            event: Event to check for duplicates
            date_tolerance_hours: How many hours before/after to search

        Returns:
            Tuple of (duplicate_event, similarity_scores) if found, None otherwise
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # PHASE 1: Check for exact URL match first (fastest check).
            # We only consider a URL collision a duplicate when the event_date
            # is also within a day. Some venues (farmers markets, weekly
            # classes) emit every occurrence under a single canonical URL —
            # treating those as one event collapses an entire schedule into a
            # single row.
            if event.url:
                cursor.execute("""
                    SELECT * FROM events
                    WHERE url = ?
                """, (event.url.strip(),))

                for row in cursor.fetchall():
                    existing_event = self._row_to_event(row)
                    if existing_event.event_date and event.event_date:
                        diff_h = abs(
                            (existing_event.event_date - event.event_date).total_seconds()
                        ) / 3600.0
                        if diff_h >= 24:
                            continue  # different occurrence, keep looking

                    # A shared URL plus a shared start time is one event
                    # described twice. Once the times differ, the titles must
                    # agree too -- venues publish a whole week's programme
                    # under one page URL, and without this "SIGNATURE
                    # SATURDAYS" (Sat 4pm) was absorbed into "WEEKEND KICK OFF"
                    # (Fri 8pm) 20 hours earlier. Mirrors the rule in
                    # events_are_duplicates() so both paths agree.
                    same_moment = (
                        existing_event.event_date is not None
                        and event.event_date is not None
                        and abs(
                            (existing_event.event_date - event.event_date).total_seconds()
                        ) < 3600
                    )
                    if not same_moment and not titles_compatible(
                        existing_event.title, event.title
                    ):
                        continue

                    scores = {
                        'same_url': True,
                        'same_source': existing_event.source == event.source,
                        'match_method': 'url',
                        'title_similarity': 0.0,
                        'venue_similarity': 0.0,
                        'date_diff_hours': None
                    }
                    return existing_event, scores

            # PHASE 1.5: same-source multi-day events (ongoing exhibitions).
            # The Tribe Events API re-emits an ongoing show with its start_date
            # clamped to each scrape's query date, so the same exhibition keeps
            # reappearing with a drifting start/end and a date-stamped URL —
            # PHASE 1 (needs same URL within 24h) and PHASE 2 (excludes the same
            # source) both miss it. Collapse on (source, title, venue) with
            # overlapping date ranges. Restricted to genuinely multi-day events
            # (>= 2 days) so legitimate single-day recurring occurrences (weekly
            # classes, farmers markets) are left untouched.
            ev_start = _to_naive_local(event.event_date)
            ev_end = _to_naive_local(event.end_date)
            if ev_start and ev_end and (ev_end - ev_start).days >= 2:
                norm_title = normalize_title(event.title)
                norm_venue = normalize_venue(event.venue_name)
                if norm_title:
                    cursor.execute(
                        "SELECT * FROM events WHERE source = ? AND end_date IS NOT NULL AND end_date != ''",
                        (event.source,),
                    )
                    for row in cursor.fetchall():
                        existing = self._row_to_event(row)
                        ex_start, ex_end = existing.event_date, existing.end_date
                        if not (ex_start and ex_end) or (ex_end - ex_start).days < 2:
                            continue
                        if normalize_title(existing.title) != norm_title:
                            continue
                        if norm_venue and normalize_venue(existing.venue_name) != norm_venue:
                            continue
                        # Placeholder dates (permanent, no closing date) must not
                        # outlive news of the real ones: store the show afresh
                        # and let prune_stale_events retire this row.
                        if (existing.is_permanent or existing.is_open_ended) and (
                            (existing.is_permanent, existing.is_open_ended)
                            != (event.is_permanent, event.is_open_ended)
                        ):
                            continue
                        # Overlapping date ranges => same ongoing event.
                        if ex_start <= ev_end and ev_start <= ex_end:
                            scores = {
                                'same_url': False,
                                'same_source': True,
                                'match_method': 'multiday_overlap',
                                'title_similarity': 1.0,
                                'venue_similarity': 1.0,
                                'date_diff_hours': None,
                            }
                            return existing, scores

            # PHASE 2: No URL match, fall back to date-based similarity matching
            if not event.event_date:
                return None

            # Query events within date tolerance. Include the same source too:
            # events_are_duplicates() applies a strict same-source rule (identical
            # title + venue within 1h) so a show listed by one source under two
            # URLs is collapsed, while distinct recurring occurrences stay separate.
            start_date = event.event_date - timedelta(hours=date_tolerance_hours)
            end_date = event.event_date + timedelta(hours=date_tolerance_hours)

            cursor.execute("""
                SELECT * FROM events
                WHERE event_date BETWEEN ? AND ?
            """, (start_date, end_date))

            rows = cursor.fetchall()
            existing_events = [self._row_to_event(row) for row in rows]

        # Use deduplication utility to find duplicate by title/venue similarity
        return find_duplicate(
            event,
            existing_events,
            date_tolerance_hours=date_tolerance_hours
        )

    def _row_to_event(self, row: sqlite3.Row) -> Event:
        """Convert database row to Event object."""
        # Helper to safely get column with default
        def safe_get(col_name, default=None):
            try:
                return row[col_name] if row[col_name] is not None else default
            except (IndexError, KeyError):
                return default

        event = Event(
            id=row['id'],
            title=row['title'],
            description=row['description'],
            venue_name=row['venue_name'],
            address=row['address'],
            latitude=row['latitude'],
            longitude=row['longitude'],
            event_date=_to_naive_local(datetime.fromisoformat(row['event_date'])) if row['event_date'] else None,
            end_date=_to_naive_local(datetime.fromisoformat(row['end_date'])) if row['end_date'] else None,
            category=row['category'],
            source=row['source'],
            url=row['url'],
            image_url=row['image_url'],
            source_logo_url=safe_get('source_logo_url', ''),
            price=safe_get('price'),
            is_free=bool(safe_get('is_free', 0)),
            price_note=safe_get('price_note', ''),
            region=safe_get('region', 'westside') or 'westside',
            created_at=datetime.fromisoformat(row['created_at']) if row['created_at'] else None,
            updated_at=datetime.fromisoformat(row['updated_at']) if row['updated_at'] else None
        )
        listed_on = safe_get('listed_on')
        event.listed_on = datetime.fromisoformat(listed_on) if listed_on else None
        return event
