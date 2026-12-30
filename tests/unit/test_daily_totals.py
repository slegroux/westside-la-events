"""Tests for the public daily totals feed."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fasthtml.common import fast_app
from starlette.testclient import TestClient

from src.data.analytics import Analytics
from src.web.analytics_routes import setup_analytics_routes


class State:
    analytics = None


def _day(ago):
    return (datetime.now(timezone.utc) - timedelta(days=ago)).strftime('%Y-%m-%d')


@pytest.fixture
def analytics(tmp_path):
    path = str(tmp_path / 'analytics.db')
    a = Analytics(path)
    rows = [
        ('secret-session', 'hash-a', 'Safari', _day(1)), ('s2', 'hash-a', None, _day(1)),
        ('s3', 'hash-b', 'Firefox', _day(1)), ('s4', 'hash-c', 'Googlebot/2.1', _day(1)),
        ('s5', 'hash-a', 'Safari', _day(3)), ('s6', 'hash-d', 'Safari', _day(40)),
    ]
    conn = sqlite3.connect(path)
    conn.executemany(
        'INSERT INTO page_views (session_id, path, ip_hash, user_agent, created_at) VALUES (?, "/", ?, ?, ?)',
        [(s, h, ua, f'{day} 12:00:00') for s, h, ua, day in rows])
    conn.commit()
    conn.close()
    return a


def test_totals_split_bots_and_fill_quiet_days(analytics):
    totals = analytics.get_daily_totals(days=30)
    by_day = {d['day']: d for d in totals['days']}
    assert len(totals['days']) == 30
    assert by_day[_day(1)] == {'day': _day(1), 'views': 3, 'visitors': 2, 'bot_views': 1}
    assert by_day[_day(2)]['views'] == 0
    # hash-a came on two days and counts once; hash-d is too old
    assert totals['visitors'] == 2


def test_feed_is_public_cached_and_holds_totals_only(analytics):
    app, rt = fast_app()
    state = State()
    state.analytics = analytics
    setup_analytics_routes(app, rt, state)
    client = TestClient(app)

    response = client.get('/api/stats/daily')
    assert response.status_code == 200
    assert set(response.json()) == {'days', 'visitors'}
    assert not any(secret in response.text for secret in ('secret-session', 'hash-', 'Safari'))

    analytics.track_page_view('s9', '/', user_agent='Safari', ip_address='10.0.0.9')
    assert client.get('/api/stats/daily').json() == response.json()
