# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- **Instructions on the website** for `cdn.ruarxive.org`, which no longer checks the browser: every record with files has commands for curl and maruvan, not only the 81 with a copy in Backblaze.
- **Instructions for maruvan**, checked with 0.5.1: every record has its own project name and project file, because maruvan puts archives with the same file name into one project and does not overwrite a project file. The help page says how `maruvan serve` lists the records of a WARC.
- **Statuses**: 29 records with an empty WARC are no longer `collected`. Stage 1 of the audit had set the status by mistake: its size limit was below the header of a WARC.
- **Files of a record** in schema 2 and on the website: files in nested folders, unpacked files of a data set and copies in another storage folder belong to the record too.
- **Addresses `/folders/<folder>/`** redirect to the record when the folder has only one, otherwise to the collection.
- **Collection names**: 27 names that were wrong, repeated or too general are corrected, e.g. `newtimes2022` is The New Times, not The Moscow Times. Slugs are unchanged.
- **Links to files**: 8 links to storage folders are replaced with links to their files, and 30 records without files got theirs. `t-me-6` pointed to a file that does not exist and now links the one in the same folder.
- **Mirrors**: a copy in Backblaze B2 is listed in `mirrors` of the resource, not as a second resource. The `resources` dataset has a new column `mirrors` and one row per file.
- **Resource types**: temporary and control files of the crawlers have `type: service`; a folder with unknown files has `type: folder`.
- **Statuses**: 2,350 records with archived content and no status, and 14 that waited for an upload that has happened, are `collected`.
- 126 missing file sizes are filled from the storage file lists.
- **Website export**: uncompressed file lists are read too, which adds 46,399 files of `apibackuper`. The export no longer counts 8,746 repeated rows and 5,679 folders that the 2023 registry lists as files, so the archive volume is 14.50 TB instead of 14.54 TB. `.warc.xz` files are counted as WARC, not as other archives.
- **`catalog.uncatalogued`** counts only collections with files outside the catalog: 74 instead of 109.
- **Validator** checks links against `data/datasets/files.jsonl.zst` when there are no file lists, so CI checks them too.

### Added

- **18 collections and 792 records** for storage folders that had no description, among them government websites of 2018–2022, Rosstat, WorldSkills, Nagorno-Karabakh, `datacollect` and `OGDHub`. Files without a record went down from 84,202 (5.65 TB) to 49,631 (0.075 TB). Made by `dev/migrations/audit_2026_12_stage5.py`.
- `nkr` in `data/reference/dirlist.txt`: the collectors skipped this folder.
- **Website of the database (`website/`)** for `db.ruarxive.org`: a search by address and title, pages of collections, records and sites with links to files, instructions for opening the archives and importing them into maruvan, downloads and a JSON API. Described in `docs/WEBSITE.md`.
- **Permanent pages of storage folders** that are not catalogued, `/folders/<folder>/`. When a folder gets a collection, its address redirects there.
- **Workflow `website.yml`**: builds the website on pull requests and publishes it from `main` once GitHub Pages is on.
- **Website export, schema 2**: `data/datasets/site/v2/` links to files instead of folders and assigns them to records and collections of the catalog. `data/datasets/files.jsonl.zst` lists every known file. Schema 1 is still built for ruarxive.org. `site_export.py --check` validates both.
- **`storage_paths`** in collections and in the `collections` dataset: storage folders with the files of the collection, kept in sync by `scripts/update_collections_from_records.py`.
- **Validator rules**: repeated collection names, links to folders, copies listed as separate resources and `storage_paths` out of sync are errors; a status that contradicts the files is a warning.
- **Audit** of the repository: `docs/AUDIT-2026-12-28.md`. The data changes above were made by `dev/migrations/audit_2026_12_stage1.py`.
- **Website export (`site_export.py`, `builder.py site`)**: builds `data/datasets/site/summary.json` and `resources.json` for ruarxive.org from the storage file lists. Each top-level storage folder is taken from the newest listing that contains it (SFTP snapshot or a copy of `allarchives.csv`); snapshot duplicates are removed; collection names come from the catalog. Schema in `docs/SITE_EXPORT.md`. `site_export.py --check` validates an existing export without the source file lists.
- **Workflow `site-export.yml`**: validates `data/datasets/site/` on pushes and pull requests and notifies the website repository via `repository_dispatch` (needs the `SITE_DISPATCH_TOKEN` secret).
- **Dataset Builder (`builder.py`)**: New script to build datasets in multiple formats from the YAML database
  - Export to compressed JSONL format (using zstandard compression)
  - Export to Parquet format (using zstandard compression)
  - Export to DuckDB database with separate tables for collections, records, and resources
  - Supports normalization of collections, records, and resources data
  - Extracts resources from records into a separate dataset
- **Requirements file (`requirements.txt`)**: Added dependency management file with all required packages:
  - `paramiko>=3.0.0` - SFTP client for file collection
  - `pyyaml>=6.0` - YAML parsing and generation
  - `zstandard>=0.21.0` - Compression for JSONL exports
  - `duckdb>=0.9.0` - Database export functionality
  - `polars>=0.19.0` - Data processing for Parquet export (with pandas fallback)
  - `requests>=2.28.0` - HTTP client for API interactions
  - `beautifulsoup4>=4.11.0` - HTML parsing utilities
- **Documentation (`docs/YAML_DATABASE.md`)**: Comprehensive documentation covering:
  - Database schema definitions for collections, records, files, and metadata
  - Directory structure
  - Usage examples with `yq` and Python
  - Querying patterns and best practices

### Changed

- **README.md**: Significantly expanded with:
  - Detailed project overview
  - Directory structure documentation
  - Quick start guide with prerequisites
  - Instructions for generating and validating the database
  - Documentation links
  - Complete script listing
  - Data sources information

### Documentation

- Added comprehensive YAML database documentation
- Updated README with build instructions for datasets
- Documented all export formats and their use cases
