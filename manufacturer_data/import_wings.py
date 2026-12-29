"""
Import wing areas and report links from the two CSV files next to this script.

    .venv/bin/python -m manufacturer_data.import_wings            # preview, writes nothing
    .venv/bin/python -m manufacturer_data.import_wings --apply    # back up, then write

wing_areas.csv    manufacturer, model, size -> flat and projected area
report_wings.csv  report name -> manufacturer, model, size and a status:
                  matched    the wing is in wing_areas.csv
                  no_specs   no area known for this wing
                  uncertain  possible match, see note; shown without an area

The CSV files are the only source for areas and links. Running the script again changes
nothing; after editing a CSV line it writes only that difference. Areas in the database
that are not in wing_areas.csv are cleared, the rows themselves stay. Reports that are not
in report_wings.csv are left alone and listed.
"""

import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = HERE.parent / 'glider_tests.db'
AREAS_CSV = HERE / 'wing_areas.csv'
REPORTS_CSV = HERE / 'report_wings.csv'

TABLES = {'air-turquoise': 'air_turquoise_reports', 'dhv': 'dhv_reports'}
STATUSES = {'matched', 'no_specs', 'uncertain'}


def load_areas(path=AREAS_CSV):
    """Return {(manufacturer, model, size): (flat, projected)}."""
    areas = {}
    with open(path, newline='', encoding='utf-8') as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            key = (row['manufacturer'], row['model'], row['size'])
            flat, projected = float(row['area_flat_m2']), float(row['area_projected_m2'])
            if not all(key):
                raise ValueError(f'{path.name}:{line}: empty manufacturer, model or size')
            if key in areas:
                raise ValueError(f'{path.name}:{line}: duplicate wing {key}')
            # catches lost decimal points and swapped columns
            if not (8 <= flat <= 60 and 0.75 <= projected / flat <= 0.95):
                raise ValueError(f'{path.name}:{line}: implausible areas {flat} / {projected}')
            areas[key] = (flat, projected)
    return areas


def load_reports(areas, path=REPORTS_CSV):
    """Return {(org, item_name): (manufacturer, model, size)}."""
    reports = {}
    with open(path, newline='', encoding='utf-8') as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            key = (row['org'], row['item_name'])
            wing = (row['manufacturer'], row['model'], row['size'])
            if row['org'] not in TABLES or row['status'] not in STATUSES:
                raise ValueError(f'{path.name}:{line}: unknown org or status')
            if key in reports:
                raise ValueError(f'{path.name}:{line}: duplicate report {key}')
            if (row['status'] == 'matched') != (wing in areas):
                raise ValueError(f"{path.name}:{line}: status is {row['status']}, but {wing} is "
                                 f"{'in' if wing in areas else 'not in'} {AREAS_CSV.name}")
            reports[key] = tuple(value or None for value in wing)
    return reports


def find_changes(db, areas, reports):
    """Compare the files with the database. Reads only."""
    current = {tuple(row[:3]): tuple(row[3:]) for row in db.execute(
        'SELECT manufacturer, model, size, area_flat_m2, area_projected_m2 FROM glider_specs_normalized')}
    changes = {
        'insert': [(key, area) for key, area in areas.items() if key not in current],
        'update': [(key, area) for key, area in areas.items() if key in current and current[key] != area],
        'clear': [key for key, area in current.items() if key not in areas and area != (None, None)],
        'link': [],
        'unmapped': [],
    }
    for org, table in TABLES.items():
        for name, *wing in db.execute(f'SELECT item_name, manufacturer, model, size FROM {table} ORDER BY item_name'):
            target = reports.get((org, name))
            if target is None:
                changes['unmapped'].append((org, name))
            elif tuple(wing) != target:
                changes['link'].append((org, name, target))
    return changes


def has_writes(changes):
    return any(changes[kind] for kind in ('insert', 'update', 'clear', 'link'))


def write_changes(db, changes):
    """Write all changes in one transaction."""
    with db:
        db.executemany(
            'INSERT INTO glider_specs_normalized (manufacturer, model, size, area_flat_m2, area_projected_m2) '
            'VALUES (?, ?, ?, ?, ?)',
            [(*key, *area) for key, area in changes['insert']])
        db.executemany(
            'UPDATE glider_specs_normalized SET area_flat_m2 = ?, area_projected_m2 = ?, '
            'updated_at = CURRENT_TIMESTAMP WHERE manufacturer = ? AND model = ? AND size = ?',
            [(*area, *key) for key, area in changes['update']]
            + [(None, None, *key) for key in changes['clear']])
        for org, table in TABLES.items():
            db.executemany(
                f'UPDATE {table} SET manufacturer = ?, model = ?, size = ? WHERE item_name = ?',
                [(*wing, name) for o, name, wing in changes['link'] if o == org])


def back_up(db, db_path):
    """Copy the database next to the original, never overwriting an older backup."""
    now = datetime.now()
    target = db_path.with_name(f'{db_path.stem}_backup_{now:%Y%m%d}.db')
    if target.exists():
        target = db_path.with_name(f'{db_path.stem}_backup_{now:%Y%m%d_%H%M%S}.db')
    if target.exists():
        raise FileExistsError(target)
    with closing(sqlite3.connect(target)) as copy:
        db.backup(copy)
    return target


def print_changes(changes):
    print(f"areas:   {len(changes['insert'])} new, {len(changes['update'])} changed, {len(changes['clear'])} cleared")
    for manufacturer, model in sorted({key[:2] for key in changes['clear']}):
        print(f'         cleared: {manufacturer} {model}')
    print(f"reports: {len(changes['link'])} links to write, {len(changes['unmapped'])} not in {REPORTS_CSV.name}")
    for org, name in changes['unmapped']:
        print(f'         not mapped: {org}: {name}')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Import wing areas and report links from the CSV files.')
    parser.add_argument('--apply', action='store_true', help='write to the database (default: preview only)')
    parser.add_argument('--db', type=Path, default=DB_PATH, help='database file (default: %(default)s)')
    args = parser.parse_args(argv)

    if not args.db.is_file():
        sys.exit(f'Database not found: {args.db}')
    areas = load_areas()
    reports = load_reports(areas)

    # mode=ro: a preview cannot write, whatever the code does
    uri = f"{args.db.resolve().as_uri()}?mode={'rw' if args.apply else 'ro'}"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        changes = find_changes(db, areas, reports)
        print_changes(changes)
        if not has_writes(changes):
            print('Database is up to date.')
        elif not args.apply:
            print('Preview only, nothing written. Use --apply to write.')
        else:
            print(f'Backup:  {back_up(db, args.db)}')
            write_changes(db, changes)
            print('Done.')


if __name__ == '__main__':
    main()
