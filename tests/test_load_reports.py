"""Tests for loading the report lists. No network needed; uses a temporary database."""
import asyncio
import sqlite3

import pandas as pd
import pytest

from glider_tests_app import airturquoise_loader, db, dhv_loader, views

COLUMNS = ['report_date', 'item_name', 'report_link', 'report_class']


def table(*rows):
    return pd.DataFrame([(day, name, '?id=1', 'C') for day, name in rows], columns=COLUMNS)


def names(pages):
    return [name for page in pages for name in page['item_name']]


def test_all_pages_are_read_until_the_start_date(monkeypatch):
    site = {
        1: table(('2026-12-09', 'new 1'), ('2026-04-16', 'new 2')),
        2: table(('2026-04-16', 'new 3'), ('2025-08-27', 'late')),
        3: table(('2025-05-28', 'edge'), ('2024-01-01', 'old')),
    }

    async def get_table_data(classification, page):
        return site[page]  # a KeyError means that it read too far
    monkeypatch.setattr(airturquoise_loader, 'get_table_data', get_table_data)

    pages = asyncio.run(airturquoise_loader.get_reports('C', '2025-01-01'))
    assert names(pages) == ['new 1', 'new 2', 'new 3', 'late', 'edge']


def test_reading_stops_after_the_last_page(monkeypatch):
    async def get_table_data(classification, page):
        return table(('2026-01-01', 'only')) if page == 1 else table()
    monkeypatch.setattr(airturquoise_loader, 'get_table_data', get_table_data)

    assert names(asyncio.run(airturquoise_loader.get_reports('C', '2020-01-01'))) == ['only']


@pytest.mark.parametrize('newest, expected', [
    ('2026-12-09', '2024-12-09'),
    ('2020-06-01', '2020-01-01'),
    (None, '2020-01-01'),
])
@pytest.mark.parametrize('org, loader', [('air-turquoise', airturquoise_loader), ('dhv', dhv_loader)])
def test_loading_looks_back_for_late_reports(monkeypatch, org, loader, newest, expected):
    used = []

    async def get_start_date(org, classification):
        return newest

    async def get_reports(classification, start_date):
        used.append(start_date)
        return []
    monkeypatch.setattr(views.db, 'get_start_date', get_start_date)
    monkeypatch.setattr(loader, 'get_reports', get_reports)

    asyncio.run(views.load_reports(org, None))
    assert used == [expected] * 4


def test_renamed_manufacturer_is_not_stored_twice(monkeypatch, tmp_path):
    path = str(tmp_path / 'test.db')
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE air_turquoise_reports (report_date, item_name PRIMARY KEY, report_link, report_class)')
    con.execute("INSERT INTO air_turquoise_reports VALUES ('2025-02-18', 'Old GmbH Wing S', '?model=Glider&id=35&category=G&classification=D#main-content', 'D')")
    con.commit()
    monkeypatch.setattr(db, 'DB_NAME', path)

    page = pd.DataFrame([
        ('2025-02-18', 'New AG Wing S', '?model=Glider&id=35&category=G&classification=D&page=1#main-content', 'D'),
        ('2025-02-18', 'New AG Wing M', '?model=Glider&id=355&category=G&classification=D&page=1#main-content', 'D'),
    ], columns=COLUMNS)
    asyncio.run(db.save_tests('air-turquoise', page))

    assert [r[0] for r in con.execute('SELECT item_name FROM air_turquoise_reports ORDER BY rowid')] == ['Old GmbH Wing S', 'New AG Wing M']
