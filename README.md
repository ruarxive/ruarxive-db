# ruarxive-db

Public database of the archived files in Ruarxive.

## Overview

This repository contains a unified YAML database structure that merges metadata from Airtable (collections, plans, status) with file metadata from SFTP storage. The database is organized as individual YAML files for better version control and maintainability.

## Structure

```
data/
├── airtable/          # Source Airtable JSON exports
├── filelists/         # Source file metadata (compressed)
├── normalized/         # Intermediate normalized JSON data
├── collections/       # Collection YAML files (one per collection)
├── records/           # Record YAML files organized by collection
│   ├── memorial2021/  # Records for memorial2021 collection
│   ├── media2022/     # Records for media2022 collection
│   └── ...            # Other collection subdirectories
├── files/              # File list YAML files (one per record with files)
└── metadata/          # Metadata lookup tables (status, sources, etc.)
```

## Quick Start

### Prerequisites

```bash
pip install -r requirements.txt
```

### Editing the Database

The YAML files in `data/collections/`, `data/records/` and `data/metadata/` are the source of truth and are edited directly. After adding or moving records, sync the collection files:

```bash
python3 scripts/update_collections_from_records.py   # records lists and num_records in collections
python3 scripts/update_record_collections.py         # collection names in records
```

The database was originally generated from Airtable and then migrated to slug-based IDs; those one-off scripts are kept in `dev/migrations/` for reference. Do not re-run them: `dev/migrations/merge_datasets.py` overwrites `data/collections/` and `data/metadata/` with the old Airtable IDs.

### Validate Database

```bash
python3 scripts/validate_yaml.py
```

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

Build the statistics and search index used by [ruarxive.org](https://ruarxive.org):

```bash
python3 site_export.py   # or: python3 builder.py site
```

This writes `data/datasets/site/summary.json` and `data/datasets/site/resources.json` from the storage file lists in `data/filelists/`. See [docs/SITE_EXPORT.md](docs/SITE_EXPORT.md) for sources, merge rules and the schema.

## Documentation

See [docs/YAML_DATABASE.md](docs/YAML_DATABASE.md) for detailed documentation on:
- Database schema
- File formats
- Usage examples
- Querying the database

## Scripts

### Main Scripts

- `builder.py` - Build datasets in multiple formats (JSONL, Parquet, DuckDB) from YAML database
- `site_export.py` - Build the website export (`data/datasets/site/`)
- `scripts/validate_yaml.py` - Validate YAML database structure
- `scripts/update_collections_from_records.py` - Rebuild record lists and counts in collection files
- `scripts/update_record_collections.py` - Sync collection names into record files
- `scripts/collect_files.py` - Collect file metadata from the SFTP storage into `data/filelists/`
- `scripts/collect_files_local.py` - The same, run directly on the storage server

`collect_files.py` reads the connection settings from the environment: `SFTP_HOST`, `SFTP_PORT` (default 22), `SFTP_USERNAME` and either `SFTP_PASSWORD` or `SFTP_KEY_FILE`. It writes uncompressed `files_YYYYMMDD_HHMMSS.jsonl`; compress it with `zstd` before running `site_export.py`, which reads `*.jsonl.zst`.

### Historical Scripts

`dev/migrations/` contains the one-off scripts that imported the database from Airtable (`fetch_airtable.py`, `transform_airtable.py`, `match_files.py`, `generate_yaml.py`, `merge_datasets.py`) and later migrated its schema and IDs. They have already been applied and are not part of the regular workflow.

## Data Sources

- **Airtable**: Metadata about collections, archive plans, status, sources, etc.
- **SFTP Storage**: File metadata from archived storage directories

## License

See LICENSE file.
