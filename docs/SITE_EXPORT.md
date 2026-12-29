# Website export

`site_export.py` builds the data shown on [ruarxive.org](https://ruarxive.org): archive statistics on the homepage and the index of resources with links to files, also published on [db.ruarxive.org](https://db.ruarxive.org) ([WEBSITE.md](WEBSITE.md)). ruarxive.org copies the statistics (`npm run data:archive` in [ruarxive.github.io](https://github.com/ruarxive/ruarxive.github.io)).

```bash
python3 site_export.py          # or: python3 builder.py site
```

Requires `pyyaml` and `zstandard`. Output:

| File | Contents |
|---|---|
| `data/datasets/site/summary.json` | Schema 1. Aggregate statistics: totals, sources, volume by year, collections, formats |
| `data/datasets/site/resources.json` | Schema 1. Per-resource index for the website search, with links to folders |
| `data/datasets/site/v2/summary.json` | Schema 2. The same statistics by catalog collection, with the catalog coverage |
| `data/datasets/site/v2/resources.json` | Schema 2. Per-resource index with links to files |
| `data/datasets/files.jsonl.zst` | Every known file: address, size, type, collection, record |

All files are committed, so the website can fetch them from `https://raw.githubusercontent.com/ruarxive/ruarxive-db/main/data/datasets/site/`.

Schema 2 (`site_export_v2.py`) is for db.ruarxive.org and for the statistics on ruarxive.org. Schema 1 is kept only until the version of ruarxive.org that reads schema 2 is published: the older one refuses other versions. After that schema 1 can be removed.

## Sources

The export reads every storage file list in `data/filelists/` (the folder is not committed):

- `cdn_YYYYMMDD_HHMMSS.jsonl.zst` — crawls of the public listing [cdn.ruarxive.org/public/](https://cdn.ruarxive.org/public/) made by `scripts/collect_cdn.py` (`path` relative to the listing, `size` in bytes, `modified` in UTC);
- `files_YYYYMMDD_HHMMSS.jsonl.zst` — SFTP snapshots made by `scripts/collect_files.py`;
- `allarchives_YYYYMMDD.csv.zst` — copies of the registry [allarchives.csv](https://cdn.ruarxive.org/public/allarchives.csv).

The lists are read with or without the `.zst` compression; if both copies are present, the compressed one is used. The log warns about files with other names, except the CSV copies that the collectors write next to a JSONL list.

The crawl skips digitised document libraries (PDF/DjVu scans such as `neb`, `istmat`, `minfin`) and technical folders, so they are not counted.

For every top-level storage folder the **newest listing that contains it** is used. A partial snapshot therefore replaces only the folders it covers; other folders keep their figures from older listings. Folders listed in `data/reference/dirlist.txt` but absent from every listing are reported in `unknownDirs`: their volume is unknown and not counted.

The snapshot collector lists a file once per ancestor folder, and the registry repeats the files of some crawls, so rows are deduplicated by `path`.

The registry also lists folders as if they were files: at its depth limit it gives a folder with the number of its entries in place of the size, and leaves out the contents. `is_folder` recognises such rows by a small size and a name unlike a file, and they are not counted. The files inside those folders stay unknown until a newer listing covers them.

Collection names come from `data/collections/*.yaml`, the catalog size from `data/records/**/*.yaml`.

### Collection and resource of a file

Snapshots contain only paths, so the collection and resource are derived from the path relative to `/pool2/archive/public/`, following the conventions of `allarchives.csv`:

| Path | Collection | Resource |
|---|---|---|
| `<top>/<file>` | `<top>` | file name without the last extension |
| `<top>/<a>/<file>` | `<a>` | file name without the last extension |
| `<top>/<a>/<b>/...` | `<a>` | `<b>` without a crawl suffix `-YYYY-MM-DD-<8 hex>`; `<a>` when `<b>` is a date, as in `dataportals/<portal>/<date>/` |

When `<b>` is not a resource (e.g. `webcollect2024/bigenc/filedumps/old.bigenc/`), add the folder and its resource to `RESOURCE_DIRS` in `site_export.py`; otherwise the search does not find it.

Registry rows keep their own `collection` and `domain`; an empty `domain` is derived from the path the same way.

### Record and catalog collection of a file (schema 2)

A file belongs to the record that lists it, as a resource or as a copy in `mirrors`. Other files of the same capture folder (`<top>/<a>/<b>/`, or a deeper one) belong to that record too, unless several records share the folder; the deepest folder with a single record decides. In `datacollect/`, `OGDHub/` and `apibackuper/` a folder holds a data set, so `<top>/<a>/` is enough there (`DATASET_FOLDERS` in `site_export_v2.py`). A record can therefore list only the main archives of a data set with thousands of files.

The collection is the first that applies:

1. the collection of the record;
2. the only collection with the folder `<top>/<a>/` or `<top>/` in its `storage_paths`;
3. the catalog collection named like the folder `<a>`, e.g. `webcollect2022/duma/` belongs to `duma`;
4. none: the file is uncatalogued, and its folder `<top>/<a>/` is used instead of a slug.

Files that the catalog lists but no listing contains are added from the records; their source is `kind: catalog`.

## Updating

1. Put a new listing into `data/filelists/`: run `python3 scripts/collect_cdn.py` (no credentials needed), or add a fresh SFTP snapshot or a copy of `allarchives.csv` named `allarchives_YYYYMMDD.csv` (optionally compressed with `zstd`).
2. Run `python3 site_export.py` and check the log: which folders were taken from which listing, and which have no listing.
3. Commit and push `data/datasets/site/` and `data/datasets/files.jsonl.zst` to `main`.

Build the export again after changing records or collections as well: schema 2 refers to their IDs.

The rest is automatic:

1. `.github/workflows/site-export.yml` validates the export (`python3 site_export.py --check`: schema version, required fields, totals consistent across sources, collections, years and formats; for schema 2 also that every link leads to a file of `files.jsonl.zst` with the same size and that the records and collections exist) and sends `repository_dispatch` (`ruarxive-db-updated`, with the commit SHA) to `ruarxive/ruarxive.github.io`.
2. The website workflow `sync-archive-data.yml` fetches the export of that commit, commits the changed data files and starts the deployment.

The same check runs on pull requests that touch the export. Without automation, run `npm run data:archive -- --remote` in the website repository (or `--db ../ruarxive-db` for a local clone) and commit the result.

### One-time setup

- In ruarxive-db, add the secret `SITE_DISPATCH_TOKEN`: a fine-grained personal access token with access to `ruarxive/ruarxive.github.io` and the repository permission **Contents: Read and write** (required for `repository_dispatch`).
- In ruarxive.github.io, the sync workflow pushes to `main` with `GITHUB_TOKEN` and starts `deploy.yml`. This works while workflows may write (Settings → Actions → General → Workflow permissions) and `main` is not protected; if `main` gets branch protection, allow GitHub Actions to push or change the workflow to open a pull request.

## Schema (`schemaVersion: 1`)

Breaking changes increase `schemaVersion`; the website refuses unknown versions.

### summary.json

```json
{
  "schemaVersion": 1,
  "generatedAt": "2026-10-12",
  "sources": [
    {
      "kind": "snapshot",
      "file": "files_20251213_174144.jsonl.zst",
      "url": "https://github.com/ruarxive/ruarxive-db",
      "date": "2025-12-13",
      "dirs": ["datacollect", "webcollect2017"],
      "files": 62639,
      "bytes": 8022580225775,
      "skippedRows": 0
    }
  ],
  "unknownDirs": ["webcollect2024"],
  "catalog": { "url": "https://github.com/ruarxive/ruarxive-db", "collections": 88, "records": 2641, "uncatalogued": 108 },
  "totals": { "bytes": 13940464714244, "files": 88598, "domains": 3322, "collections": 182 },
  "byYear": [{ "year": "2017", "bytes": 6038031434063, "files": 28683 }],
  "collections": [
    { "name": "gov", "title": "Государственные сайты", "bytes": 2559466445839, "files": 7154, "domains": 196, "dir": "" }
  ],
  "formats": [{ "key": "warc", "label": "WARC", "bytes": 10615361474541 }]
}
```

- `sources` — listings that contributed at least one folder, newest first. `kind` is `cdn`, `snapshot` or `registry`; `url` is the public location of the listing (the public storage listing for `cdn`, the repository for snapshots, since `data/filelists/` is not committed); `dirs` are the top-level folders taken from this listing; `skippedRows` are malformed rows ignored.
- `catalog.uncatalogued` — collections with files that belong to no collection of `data/collections/`. A storage folder may belong to a catalog collection with another name, such as `mirrors/` or `dataportals/<portal>/`; such folders are not counted.
- `totals.domains` — number of distinct resources (domains or other resource names from paths).
- `byYear` — by the file modification date in storage, which is not always the capture date.
- `collections` — all collections, largest first. `title` is `null` for uncatalogued collections. `dir` is the common folder of the collection under `https://cdn.ruarxive.org/public/`, or `""` when its files are spread across folders.
- `formats` — volume by file type: `warc`, `db`, `index` (CDX), `packed` (7z, zip, xz…), `log`, `other`.

### resources.json

```json
{
  "schemaVersion": 1,
  "generatedAt": "2026-10-12",
  "publicPrefix": "https://cdn.ruarxive.org/public/",
  "collectionNames": { "deathwatch": "Мониторинг закрытия сайтов" },
  "domains": [
    ["sova-center.ru", [["deathwatch", "webcollect2023/deathwatch/sova-center.ru/", 6, 1692295556228, "2023-09-01", "2023-09-02"]]]
  ]
}
```

Each entry of `domains` is `[resource, [[collection, dir, files, bytes, firstDate, lastDate], ...]]`, collections sorted by volume. `dir` is relative to `publicPrefix` (`""` when there is no common folder); dates are file modification dates.

## Schema 2 (`schemaVersion: 2`)

### v2/resources.json

```json
{
  "schemaVersion": 2,
  "generatedAt": "2026-12-28",
  "publicPrefix": "https://cdn.ruarxive.org/public/",
  "collectionNames": { "echomskru2022": "Эхо Москвы 2022" },
  "resources": [
    {
      "name": "echo.msk.ru",
      "entries": [
        {
          "collection": "echomskru2022",
          "records": ["echo-msk-ru-1"],
          "files": [
            {
              "path": "webcollect2022/echomskru2022/echo.msk.ru/echo.msk.ru.warc.gz",
              "bytes": 186234035346,
              "date": "2022-03-04",
              "kind": "warc",
              "url": "https://f001.backblazeb2.com/file/IKPUBLIC/webcollect2022/echomskru2022/echo.msk.ru/echo.msk.ru.warc.gz",
              "mirrors": ["https://cdn.ruarxive.org/public/webcollect2022/echomskru2022/echo.msk.ru/echo.msk.ru.warc.gz"]
            }
          ],
          "totalFiles": 3,
          "totalBytes": 186339252252,
          "firstDate": "2022-03-04",
          "lastDate": "2022-03-04"
        }
      ]
    }
  ]
}
```

- `entries` — one per collection, largest first. `collection` is a slug of the catalog, or a folder ending in `/` when the files are uncatalogued. `records` are the IDs of the records that the files belong to; empty when there are none.
- `files` — the files to download, at most 50: WARC first, then archives, data, media and documents, larger files first. When a resource has none of these, its other files except the service ones are listed. The complete list is in `files.jsonl.zst`; `totalFiles` and `totalBytes` cover all files. There are no links to folders.
- `path` — percent-encoded, so `publicPrefix` + `path` is a working address. When `url` is present, use it instead: the file is stored elsewhere. `mirrors` are other copies.
- `bytes` is `null` when the size is unknown. `date` is the file modification date.

### v2/summary.json

The fields are those of schema 1, except:

- `sources` may include `kind: catalog`: files known only from the catalog.
- `catalog.files`, `catalog.bytes` — files that belong to a record. `catalog.uncatalogued` — uncatalogued folders in `collections`.
- `totals.sites` — sites and data sets that have a page on [db.ruarxive.org](https://db.ruarxive.org), the number to show to readers. Names come from the records, and from the paths only for files without a record; `www.`, file extensions and dates are dropped.
- `totals.resources` instead of `totals.domains`: entries of `v2/resources.json`, named after the paths. Some of them are folder or file names rather than sites, so the number differs from `totals.sites`.
- `totals.collections` counts the entries of `collections`, including uncatalogued folders; `catalog.collections` is the number of collections in the catalog, some of which have no files.
- `byYear`, `kinds` and `collections` have both `files` and `bytes`.
- `kinds` instead of `formats`: `warc`, `archive`, `data`, `media`, `document`, `index`, `log`, `crawl-db`, `service` (control and temporary files of the crawlers), `other`. A `-meta.warc.gz` file holds only the crawl log, so its kind is `log`.
- `collections` — `id` (slug or folder), `title`, `catalogued`, `folders` (storage folders with the files), `files`, `bytes`, `resources`, `records`.

### files.jsonl.zst

One JSON object per file, sorted by `path`:

| Field | Contents |
|---|---|
| `path` | Path relative to `https://cdn.ruarxive.org/public/`, not encoded |
| `url` | Address of the file, percent-encoded |
| `mirrors` | Addresses of other copies |
| `size` | Bytes, `null` when unknown |
| `modified` | Modification time in the listing; for files known only from the catalog, the date in the record |
| `kind` | As in `v2/summary.json` |
| `collection`, `record`, `resource` | As in `v2/resources.json`; `record` is `null` when there is none |
| `listed` | Date of the listing with the file, `null` for files known only from the catalog |

`scripts/validate_yaml.py` checks the links of the records against this file when `data/filelists/` is absent, as in CI.
