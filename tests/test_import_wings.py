"""Tests for the wing import. They use a temporary database only."""
import sqlite3

import pytest

from manufacturer_data import import_wings as iw

AREAS = {('Ozone', 'Rush 6', 'S'): (22.54, 19.11), ('Niviuk', 'Hook 6', '22'): (22.0, 18.87)}
REPORTS = {
    ('air-turquoise', 'Ozone Gliders Rush 6 S'): ('Ozone', 'Rush 6', 'S'),
    ('dhv', 'UP Rimo S'): ('UP', 'Rimo', 'S'),
}


@pytest.fixture
def db():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        CREATE TABLE air_turquoise_reports (item_name TEXT PRIMARY KEY, manufacturer TEXT, model TEXT, size TEXT);
        CREATE TABLE dhv_reports (item_name TEXT PRIMARY KEY, manufacturer TEXT, model TEXT, size TEXT);
        CREATE TABLE glider_specs_normalized (
            manufacturer TEXT, model TEXT, size TEXT, area_projected_m2 REAL, area_flat_m2 REAL,
            cells INTEGER, updated_at DATETIME, UNIQUE(manufacturer, model, size));
        INSERT INTO air_turquoise_reports (item_name) VALUES ('Ozone Gliders Rush 6 S'), ('Brand New Wing M');
        INSERT INTO dhv_reports (item_name) VALUES ('UP Rimo S');
        INSERT INTO glider_specs_normalized VALUES ('Niviuk', 'Hook 6', '22', 1887, 22, 47, NULL);
        INSERT INTO glider_specs_normalized VALUES ('Niviuk', 'Koyot 5', '22', 1900, 22, 38, NULL);
    """)
    yield db
    db.close()


def area(db, model):
    return db.execute('SELECT area_flat_m2, area_projected_m2, cells FROM glider_specs_normalized '
                      'WHERE model = ?', (model,)).fetchone()


def test_import_is_idempotent(db):
    changes = iw.find_changes(db, AREAS, REPORTS)
    assert iw.has_writes(changes)
    iw.write_changes(db, changes)

    assert area(db, 'Rush 6') == (22.54, 19.11, None)
    assert area(db, 'Hook 6') == (22.0, 18.87, 47)  # corrected, other columns kept
    assert area(db, 'Koyot 5') == (None, None, 38)  # not in the file: cleared, row kept
    assert db.execute('SELECT manufacturer, model, size FROM dhv_reports').fetchone() == ('UP', 'Rimo', 'S')

    again = iw.find_changes(db, AREAS, REPORTS)
    assert not iw.has_writes(again)
    assert again['unmapped'] == [('air-turquoise', 'Brand New Wing M')]


def test_edited_line_replaces_old_value(db):
    iw.write_changes(db, iw.find_changes(db, AREAS, REPORTS))
    areas = {**AREAS, ('Ozone', 'Rush 6', 'S'): (22.6, 19.2)}
    changes = iw.find_changes(db, areas, REPORTS)
    assert changes['update'] == [(('Ozone', 'Rush 6', 'S'), (22.6, 19.2))]
    assert not (changes['insert'] or changes['clear'] or changes['link'])


def test_preview_leaves_file_untouched_and_apply_backs_up(tmp_path, monkeypatch, db):
    path = tmp_path / 'test.db'
    with sqlite3.connect(path) as copy:
        db.backup(copy)
    copy.close()
    before = path.read_bytes()
    monkeypatch.setattr(iw, 'load_areas', lambda: AREAS)
    monkeypatch.setattr(iw, 'load_reports', lambda areas: REPORTS)

    iw.main(['--db', str(path)])
    assert path.read_bytes() == before and len(list(tmp_path.iterdir())) == 1

    iw.main(['--db', str(path), '--apply'])
    assert path.read_bytes() != before and len(list(tmp_path.glob('test_backup_*.db'))) == 1

    iw.main(['--db', str(path), '--apply'])  # nothing to do: no second backup
    assert len(list(tmp_path.glob('test_backup_*.db'))) == 1


def test_committed_files_are_consistent():
    areas = iw.load_areas()
    assert iw.load_reports(areas)


@pytest.mark.parametrize('line', ['Niviuk,Hook 6,22,22,1887,x', 'Niviuk,Hook 6,22,18.87,22,x'])
def test_implausible_areas_are_rejected(tmp_path, line):
    path = tmp_path / 'areas.csv'
    path.write_text('manufacturer,model,size,area_flat_m2,area_projected_m2,source\n' + line + '\n')
    with pytest.raises(ValueError, match='implausible'):
        iw.load_areas(path)
