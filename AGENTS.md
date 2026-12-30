# paraglider-tests — agent guidance

FastAPI + Jinja2 app that collects DHV and Air Turquoise certification reports and
compares gliders.

## Running

- From the repo root: `.venv/bin/uvicorn main:app --reload --host 127.0.0.1 --port 3978`
- On the server the nginx subfolder comes from `GLIDER_TESTS_APP_ROOT_PATH`.
- Known gap: the POST form actions in `templates/reports.html` and the redirects in
  `views.py` use `/{org}` without the prefix. Don't copy that pattern.
- OCR fallback for broken Air Turquoise PDFs needs the system packages
  `tesseract-ocr` and `poppler-utils`.
- The app is also run on Android in Termux (see `README.md`). Mention it if a new
  dependency is heavy or needs native builds.

## Layout

- `main.py` → `glider_tests_app/routes.py` → `views.py` → `db.py`; schema in `init_db.sql`.
- Loaders: `glider_tests_app/dhv_loader.py`, `airturquoise_loader.py`.
- `manufacturer_data/`: wing areas and the report → wing mapping, see "Wing areas".
- In `routes.py`, `/{org}` is a catch-all. `api_router` must stay included first, and
  new fixed paths must not be shadowed by it.

## Data

- `glider_tests.db` at the repo root. The path is defined twice, in
  `glider_tests_app/db.py` and `manufacturer_data/import_wings.py`.
- The local database is the master. Report loaders and `import_wings.py` run only on this
  machine; the owner then copies `glider_tests.db` to the server. Data changes therefore
  need no script run on the server, only the new file.
- Back up as `glider_tests_backup_YYYYMMDD.db` before schema changes or bulk reloads.
  Don't delete older backups.
- `data/` holds downloaded reports.
- Air Turquoise download actions only consider reports from
  `AIR_TURQUOISE_PDF_CUTOFF_DATE` (in `db.py`) onwards.
- Reports can appear on the sites long after their date. The list loaders therefore start
  `LOOKBACK_DAYS` (in `views.py`) before the newest stored report. Known ones are ignored.

## Wing areas

- `wing_areas.csv` and `report_wings.csv` are the only source for areas and report links.
  `import_wings.py` copies them into the database. It is idempotent, previews by default
  and writes only with `--apply`, after a backup.
- The files are written by a model, not by scrapers or name-parsing code. Don't add either.
- To add new reports: run the preview, which lists unmapped reports, and add one line per
  report. For new wings, first collect the specs in `../paraglider-manufacturers` and add
  their areas to `wing_areas.csv`. Keep manufacturer and model names as they are there.
  For discontinued wings, put the URL of the manual or spec page in `source` instead. Leave
  out areas that are only on dealer pages.
- Before setting `matched`, compare the certified weight range of the report with the
  manufacturer's. If the model name differs and can't be confirmed, use `uncertain` and
  name the candidate in `note`.
- Manufacturers redirect pages of discontinued wings to the successor. Check that a spec
  page is for the model asked for (Koyot 5 once got the areas of the Koyot 6).

## Verification

- `.venv/bin/python -m pytest`
- The `client` fixtures in `tests/conftest.py` import the real app, so route tests run
  against the working `glider_tests.db`. Don't add tests that POST or otherwise write
  until the database path is redirected to a temporary file, in both places above.
- For parser changes, run the affected report through the loader and compare the
  extracted values with the source document.
