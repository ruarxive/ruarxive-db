# ruarxive-db

Public database of the archived files in Ruarxive.

## Overview

This repository is the catalog of the Ruarxive archive: collections and archived resources as YAML files, merged from the former Airtable base and the storage file lists. It also builds the datasets (JSONL, Parquet, DuckDB) and the statistics shown on [ruarxive.org](https://ruarxive.org).

## Structure

```
data/
├── collections/       # Collection YAML files: <slug>.yaml
├── records/           # Record YAML files: <collection>/<id>.yaml
├── metadata/          # Lookup tables (status, sources, reasons, formats, resource types)
├── reference/         # dirlist.txt: top-level storage folders with web and data archives
├── datasets/          # Built datasets and the website export (site/)
└── filelists/         # Storage file lists (not committed)
scripts/               # Maintenance, validation and file list collectors
dev/migrations/        # One-off import and migration scripts (already applied)
tests/                 # Unit tests
```

## Quick Start

### Prerequisites

```bash
pip install -r requirements.txt       # validation, datasets, website export
pip install -r requirements-dev.txt   # also the file list collectors and migrations
```

### Editing the Database

The YAML files in `data/collections/`, `data/records/` and `data/metadata/` are the source of truth and are edited directly. After adding or moving records, sync the collection files:

```bash
python3 scripts/update_collections_from_records.py   # records, num_records and storage_paths in collections
python3 scripts/update_record_collections.py         # collection names in records
```

The database was originally generated from Airtable and then migrated to slug-based IDs; those one-off scripts are kept in `dev/migrations/` for reference. Do not re-run them: `dev/migrations/merge_datasets.py` overwrites `data/collections/` and `data/metadata/` with the old Airtable IDs.

### Validate Database

```bash
python3 scripts/validate_yaml.py
python3 -m unittest discover -s tests
```

Both run in CI (`.github/workflows/validate.yml`) on pull requests and pushes that change the data or the code, followed by a test build of the datasets.

### Build Datasets

Build datasets in multiple formats (JSONL, Parquet, DuckDB) from the YAML database:

```bash
python3 builder.py build
```

This will generate:
- **JSONL files** (compressed with zstandard): `collections.jsonl.zst`, `records.jsonl.zst`, `resources.jsonl.zst`
- **Parquet files**: `collections.parquet`, `records.parquet`, `resources.parquet`
- **DuckDB database**: `ruarxive.duckdb` with separate tables for collections, records, and resources

Output files are written to `data/datasets/` by default. Use `--output-dir` to specify a different location.

### Build the Website Export

Build the statistics and the index of resources used by [db.ruarxive.org](https://db.ruarxive.org) and [ruarxive.org](https://ruarxive.org):

```bash
python3 site_export.py   # or: python3 builder.py site
```

This writes from the storage file lists in `data/filelists/`:
- `data/datasets/site/` - statistics and search index, schema 1 (links to folders, until ruarxive.org switches) and `v2/` (links to files)
- `data/datasets/files.jsonl.zst` - every known file with its address, size, type, collection and record

See [docs/SITE_EXPORT.md](docs/SITE_EXPORT.md) for sources, merge rules and the schema.

### Build the Website of the Database

```bash
python3 website/build.py
python3 -m http.server 8000 --directory build/website
```

This builds the static website for `db.ruarxive.org`: a search, pages of collections, records and sites, the datasets and a JSON API. See [docs/WEBSITE.md](docs/WEBSITE.md) for the addresses and publishing.

## Documentation

See [docs/YAML_DATABASE.md](docs/YAML_DATABASE.md) for detailed documentation on:
- Database schema
- File formats
- Usage examples
- Querying the database

## Scripts

### Main Scripts

- `builder.py` - Build datasets in multiple formats (JSONL, Parquet, DuckDB) from YAML database
- `site_export.py` - Build the website export (`data/datasets/site/`); `site_export_v2.py` is its part with links to files
- `website/build.py` - Build the static website of the database
- `scripts/validate_yaml.py` - Validate YAML database structure
- `scripts/update_collections_from_records.py` - Rebuild record lists, counts and storage folders in collection files
- `scripts/update_record_collections.py` - Sync collection names into record files
- `scripts/collect_cdn.py` - Collect file metadata from the public listing https://cdn.ruarxive.org/public/ into `data/filelists/`
- `scripts/collect_files.py` - Collect file metadata from the SFTP storage into `data/filelists/`
- `scripts/collect_files_local.py` - The same, run directly on the storage server

`collect_cdn.py` needs no credentials. The listing rounds sizes, so exact sizes are reused from earlier file lists when a file is unchanged and requested with `HEAD` otherwise. Digitised document libraries (`neb`, `istmat`, `minfin` and other PDF/DjVu collections) and technical folders are skipped; see `EXCLUDED_DIRS` in the script. If the server answers with its bot protection page, the script exits with code 1 and writes no list; use the SFTP collector or run `collect_files_local.py` on the server instead.

`collect_files.py` reads the connection settings from the environment: `SFTP_HOST`, `SFTP_PORT` (default 22), `SFTP_USERNAME` and either `SFTP_PASSWORD` or `SFTP_KEY_FILE`. Use `--dirs webcollect2024 webcollect2025` to collect only some top-level folders. If the connection is lost, it stops with exit code 1 and writes only the folders completed before that. It writes uncompressed `files_YYYYMMDD_HHMMSS.jsonl`; `site_export.py` reads it as is or compressed with `zstd`.

### Historical Scripts

`dev/migrations/` contains the one-off scripts that imported the database from Airtable (`fetch_airtable.py`, `transform_airtable.py`, `match_files.py`, `generate_yaml.py`, `merge_datasets.py`) and later migrated its schema and IDs. They have already been applied and are not part of the regular workflow.

## Data Sources

- **Airtable** (until the migration to YAML): metadata about collections, archive plans, status, sources, etc.
- **Storage**: file metadata of the archive storage, from the public listing, SFTP snapshots and the `allarchives.csv` registry

## License

See LICENSE file.
