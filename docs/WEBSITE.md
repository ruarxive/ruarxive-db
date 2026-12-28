# Website of the database

`website/build.py` builds a static website of the catalog for `https://db.ruarxive.org`: a search, a page for every collection, record and site, the datasets and a JSON API. It needs no server and no database.

```bash
python3 website/build.py
python3 -m http.server 8000 --directory build/website
```

Requires `pyyaml`, `zstandard` and `jinja2`. The build takes a few seconds, writes about 11,000 files to `build/website/` and stops with an error when an internal link leads nowhere.

## Sources

- `data/collections/`, `data/records/` — the catalog;
- `data/datasets/files.jsonl.zst` — every known file of the storage ([SITE_EXPORT.md](SITE_EXPORT.md)). Files are assigned to the records as they are at the time of the build, so the website stays correct when the records are newer than the list;
- `data/datasets/` — the downloads, and `site/v2/` for the date of the data and two files of the API.

All of them are committed. Rebuild the datasets (`builder.py build`, `site_export.py`) before publishing changed records, otherwise the downloads are older than the pages.

## Addresses

| Address | Contents |
|---|---|
| `/`, `/?q=<query>` | Search, totals, the largest collections |
| `/collections/`, `/collections/<slug>/` | Collections and their records; files without records; the list of folders that are not catalogued |
| `/folders/<folder>/` | Files of a storage folder that is not catalogued, e.g. `/folders/apibackuper/domgoslic/`; for a folder of the catalog, a redirect to its collection, or to its record when there is only one |
| `/records/<id>/` | One capture: facts, files with sizes and copies, how to open and import them |
| `/sites/<site>/` | All captures of a site, including files without records |
| `/data/` | Datasets and a description of the API |
| `/help/` | How to find, download, check, open, import and cite an archive |
| `/api/v1/collections.json`, `/api/v1/collections/<slug>.json` | Collections and their records |
| `/api/v1/records/<id>.json` | A record with all its files |
| `/api/v1/summary.json`, `/api/v1/resources.json` | Schema 2 of the export |
| `/search.json` | Search index of the home page; internal, its structure may change |

Addresses of records contain their IDs, so **do not rename records that are already published**. Folders need no such care: when a folder is described in the catalog, its address starts to redirect to the collection or the record. The knowledge base of ruarxive.org links to both.

A site is the `domain` of the record, or the resource name of a file without a record. `site_name` brings different spellings together: it drops `www.`, file extensions and dates such as `_04012015`, and turns Punycode into Cyrillic. The address of a Cyrillic site is in Punycode: `/sites/xn--b1aew.xn--p1ai/`.

## Search

`website/static/query.js` searches in the browser. A query may be an address, a link to a page, a part of an address, a title or a collection. The order is: the exact site, its subdomains, sites that start with the query, parent sites, other matches; larger archives come first among equals. `node --test tests/query.test.mjs` tests it.

## Publishing

`.github/workflows/website.yml` builds the website on every pull request and push to `main` that touches it. It publishes from `main` only, and only when GitHub Pages is on.

One-time setup:

1. **Settings → Pages → Source: GitHub Actions** in this repository.
2. Add a `CNAME` record `db` → `ruarxive.github.io` in the DNS of `ruarxive.org`. In Cloudflare set it to **DNS only** at least until GitHub issues the certificate.
3. **Settings → Pages → Custom domain:** `db.ruarxive.org`, then **Enforce HTTPS** when the certificate is ready.
4. Run the workflow **Database website** by hand (**Actions → Run workflow**): the build takes the address from the Pages settings, so it must run after the domain changes.

Before step 3 the website opens in the folder `/ruarxive-db/` of the main website, and its links are built for that folder.
