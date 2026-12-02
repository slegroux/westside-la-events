"""Date helpers for the museum scraper tests: every date is relative to today."""
from datetime import datetime, timedelta


def future(days=10):
    """A day `days` from now, at midnight (naive, LA-local)."""
    return (datetime.now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def long_date(d):
    """'December 4, 2026'"""
    return f"{d:%B} {d.day}, {d.year}"


def short_date(d, zero_pad=False):
    """'Dec 4, 2026' (or 'Dec 04, 2026')"""
    return f"{d:%b} {d:%d}, {d.year}" if zero_pad else f"{d:%b} {d.day}, {d.year}"


def weekday_short(d, zero_pad=True):
    """'Saturday, Dec 05, 2026'"""
    return f"{d:%A}, {short_date(d, zero_pad)}"


def range_text(first, last):
    """'Dec 11—Jan 2, 2027': month names on both ends so month and year rollovers parse."""
    return f"{first:%b} {first.day}—{last:%b} {last.day}, {last.year}"
