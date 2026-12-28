# YAML Database Structure

This document describes the YAML database of the Ruarxive archive: collections, records (archived resources) and metadata lookup tables.

## Overview

The database was imported from Airtable and matched to the storage file lists; since then the YAML files are the source of truth and are edited directly. Each collection and each record is a separate YAML file, so changes are easy to review in git. `scripts/validate_yaml.py` checks the rules below and runs in CI on every pull request.

## Directory Structure

```
data/
├── collections/              # One YAML file per collection: <slug>.yaml
│   ├── memorial2021.yaml
│   └── ...
├── records/                  # One folder per collection, one YAML file per record: <slug>/<id>.yaml
│   ├── memorial2021/
│   │   ├── 1937-memo-ru.yaml
│   │   └── ...
│   └── ...
├── metadata/                 # Lookup tables referenced by records
│   ├── status.yaml
│   ├── sources.yaml
│   ├── resource_types.yaml
│   ├── formats.yaml
│   └── reasons.yaml
├── reference/dirlist.txt     # Top-level storage folders with web and data archives
├── datasets/                 # Built exports (builder.py, site_export.py)
└── filelists/                # Storage file lists, not committed
```

## Identifiers

Record and metadata IDs are slugs of lowercase Latin letters, digits and hyphens. Collection slugs follow the names of the storage folders and may also contain underscores (`artculturemedia_garage`).

- A collection ID equals its slug and its file name: `data/collections/memorial2021.yaml` has `id: memorial2021` and `slug: memorial2021`.
- A record ID is unique across the whole database and equals its file name: `data/records/memorial2021/1937-memo-ru.yaml` has `id: 1937-memo-ru`. A record lives in the folder of its collection.
- When the same site was captured several times, each capture is a separate record and the ID gets the capture date: `data-gov-ru-20140920`, `data-gov-ru-20170221`, `data-gov-ru-20220202`. Records imported from crawl folders keep the crawl suffix, e.g. `adygproc-ru-2017-04-03-9722fcd9`.
- Metadata IDs are English slugs: `status_id: collected`, `reason_id: prosecutor-liquidation`.

## Collection Schema

`data/collections/<slug>.yaml`

**Required fields:**
- `id`, `slug`: the collection slug (equal to the file name)
- `name`: display name, unique among the collections: the subject, then the period after a comma, e.g. `«Мемориал», 2021`. The slug never changes, because it is part of addresses; correct the name instead
- `num_records`: number of records in `data/records/<slug>/`
- `records`: summary of every record in the collection (`id`, `name`, and when known `url`, `domain`, `created`, `status`, `status_id`)

**Optional fields:**
- `created`: when the collection was created (ISO 8601)
- `description`
- `collection_type`: e.g. `единовременная`
- `collection_date`: YYYY-MM-DD
- `reason`, `reason_url`: why the collection was archived
- `storage_paths`: storage folders with the files of the collection, relative to `https://cdn.ruarxive.org/public/`, e.g. `webcollect2017/gov/`. Built from the records; the folder name may differ from the slug
- `files`: storage statistics recorded at import time — `total_count`, `total_size` (bytes), `directories` (top-level storage folders)

`records`, `num_records` and `storage_paths` must match the record files exactly; after adding, moving or deleting records run `python3 scripts/update_collections_from_records.py`.

**Example:**
```yaml
id: memorial2021
slug: memorial2021
name: «Мемориал», 2021
created: '2021-11-22T08:25:09.000Z'
description: Архив Мемориала
collection_type: единовременная
collection_date: '2021-11-22'
reason: Требование Генпрокуратуры РФ ликвидировать Международный Мемориал
reason_url: https://www.memo.ru/ru-ru/memorial/departments/intermemorial/news/626
storage_paths:
- webcollect2021/memorial2021/
num_records: 45
records:
- id: 1937-memo-ru
  name: 1937-год к 70 летию большого террора
  url: https://1937.memo.ru
  status: собран
  status_id: collected
  created: '2021-11-22T14:19:47.000Z'
  domain: 1937.memo.ru
```

## Record Schema

`data/records/<collection>/<id>.yaml` — one archived resource (usually one capture of a website).

**Required fields:**
- `id`: record ID (equal to the file name)
- `name`: name of the resource
- `collection`: `id`, `slug` and `name` of the collection; `id` and `slug` equal the folder name

**Optional fields:**
- `url`: original URL of the resource
- `domain`: host name of the resource
- `created`: when the record was created or, for records imported from storage, the capture date
- `date`: archive date (ISO 8601)
- `status`, `status_id`: archiving status (`data/metadata/status.yaml`)
- `resource_type`, `resource_type_id`: type of the resource (`data/metadata/resource_types.yaml`)
- `reason`, `reason_id`, `reason_url`: reason for archiving (`data/metadata/reasons.yaml`)
- `strategy`: archiving strategy, e.g. `стандартная веб архивация`
- `tools`: list of tools used, e.g. `[wpull]`
- `format`, `format_id`: archive format (`data/metadata/formats.yaml`)
- `source`: `id` and `name` of the organisation that asked for or provided the archive (`data/metadata/sources.yaml`)
- `priority`: e.g. `высокий`
- `resources`: archived files (see below)

Source, reason and resource type are filled for the records curated in Airtable (about 10% of the records, mostly since 2021). Records imported from the storage file lists (2010–2020 captures) usually have only `id`, `name`, `url`, `domain`, `created`, `status`, `collection` and `resources`. A record without a status has no archived content that could be recognised: an empty WARC, a list of addresses or files of the crawler only.

### Resources

`resources` lists the files of the capture in storage. Each resource has:

- `name`: file name
- `url`: download URL of the file, normally `https://cdn.ruarxive.org/public/...` (main storage)
- `mirrors`: addresses of copies of the same file, in Backblaze B2 or in another folder of the main storage (optional). A copy is never a resource of its own
- `type`: kind of file — `WARC`, `CDX`, `wpull database`, `wpull log`, `httrack archive`, `storage`, `service` (temporary and control files of the crawler, of no use to readers), `folder`, or empty when unknown
- `size`: size in bytes (optional)
- `modified`: modification time in storage (optional)
- `extension`: e.g. `.warc.gz` (optional)

A record of a data set may list only its main archives: the other files of the same folder are assigned to it automatically (see [SITE_EXPORT.md](SITE_EXPORT.md)).

Link files, not folders. `type: folder` with a `url` that ends with `/` is allowed only while the files in the folder are unknown; the validator reports it as a warning.

**Example:**
```yaml
id: 1937-memo-ru
name: 1937-год к 70 летию большого террора
url: https://1937.memo.ru
domain: 1937.memo.ru
created: '2021-11-22T14:19:47.000Z'
date: '2021-11-21T21:00:00.000Z'
status: собран
status_id: collected
resource_type: сайт проекта
resource_type_id: project-site
reason: Требование Генпрокуратуры РФ ликвидировать Международный Мемориал
reason_id: prosecutor-liquidation
strategy: стандартная веб архивация
tools:
- wpull
format: warc
format_id: warc
collection:
  id: memorial2021
  name: «Мемориал», 2021
  slug: memorial2021
source:
  id: international-memorial
  name: Международный мемориал
priority: высокий
resources:
- type: WARC
  name: 1937.memo.ru.warc.gz
  url: https://cdn.ruarxive.org/public/webcollect2021/memorial2021/1937.memo.ru/1937.memo.ru.warc.gz
  mirrors:
  - https://f001.backblazeb2.com/file/IKPUBLIC/webcollect2021/memorial2021/1937.memo.ru/1937.memo.ru.warc.gz
  size: 82428
  modified: '2021-11-13T10:55:51'
  extension: .warc.gz
```

## Metadata Schema

`data/metadata/*.yaml` — lookup tables; records refer to them by `*_id` (and `source.id`).

```yaml
items:
- id: planned
  name: запланирован
- id: collected
  name: собран
```

| File | Referenced by |
|---|---|
| `status.yaml` | `status_id` |
| `sources.yaml` | `source.id` |
| `resource_types.yaml` | `resource_type_id` |
| `formats.yaml` | `format_id` |
| `reasons.yaml` | `reason_id` |

## Validation

```bash
python3 scripts/validate_yaml.py
```

Errors (exit code 1):
- a collection without `id`, `slug` or `name`, or whose `id`/`slug` differ from the file name;
- a collection name used twice;
- `records`, `num_records` or `storage_paths` of a collection out of sync with `data/records/<slug>/`;
- a record without `id`, `name` or `collection`, a duplicate record ID, a file name different from the ID, a record folder without a collection file, or a `collection` reference different from the folder;
- unknown metadata IDs;
- malformed resources (no `name`/`url`, relative URL, non-integer `size`);
- a link to a folder without `type: folder`;
- a copy of a file listed as a resource of its own instead of `mirrors`.

Warnings: empty collections, collection names out of sync, folders with unknown files, a status that contradicts the files, and — when `data/filelists/` is present — URLs on `cdn.ruarxive.org` that are not found in any storage listing (skip with `--skip-storage`).

## Building Datasets

```bash
python3 builder.py build                          # into data/datasets/
python3 builder.py build --output-dir /tmp/out    # elsewhere
```

This generates:
- **JSONL** (zstandard-compressed): `collections.jsonl.zst`, `records.jsonl.zst`, `resources.jsonl.zst`
- **Parquet** (zstandard-compressed): `collections.parquet`, `records.parquet`, `resources.parquet`
- **DuckDB**: `ruarxive.duckdb` with the tables `collections`, `records` and `resources`

Records are flattened (`collection_id`, `collection_slug`, `collection_name`, `source_id`, `source_name`); resources become a separate table with a `record_id` column.

## Querying

**DuckDB:**
```sql
-- volume of each collection by resource type
SELECT r.collection_slug, res.type, count(*) AS files, sum(res.size) AS bytes
FROM records r JOIN resources res ON res.record_id = r.id
GROUP BY ALL ORDER BY bytes DESC;
```

**yq:**
```bash
# names of all collections
yq '.name' data/collections/*.yaml

# collected records of one collection
yq 'select(.status_id == "collected") | .id' data/records/memorial2021/*.yaml

# all records of a domain
yq 'select(.domain == "memo.ru") | .id' data/records/*/*.yaml
```

**Python:**
```python
from pathlib import Path
import yaml

records = [yaml.safe_load(p.read_text(encoding='utf-8')) for p in Path('data/records').glob('*/*.yaml')]
collected = [r['id'] for r in records if r.get('status_id') == 'collected']
```
