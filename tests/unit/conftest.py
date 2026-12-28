import pytest


@pytest.fixture(autouse=True)
def no_exhibitions_pages(request, monkeypatch):
    """Museum scrapers also fetch an exhibitions page. The calendar tests fake
    only the calendar, so keep them offline; test_museum_exhibitions covers it."""
    if request.module.__name__.rsplit('.', 1)[-1] != 'test_museum_exhibitions':
        monkeypatch.setattr('src.scrapers.museum_exhibitions.collect_exhibitions', lambda *a, **k: [])
