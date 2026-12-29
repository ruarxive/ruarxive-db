#!/usr/bin/env python3
"""
Build the static website of the database, https://db.ruarxive.org (docs/WEBSITE.md).

Reads the YAML catalog and the committed list of storage files (data/datasets/files.jsonl.zst), so no
other data is needed. Writes a page for every collection, record and site, the search index, the JSON
API and the downloads to build/website/.

Usage:
    python3 website/build.py [--base-url https://db.ruarxive.org] [--output-dir build/website]
"""

import argparse
import json
import logging
import re
import shlex
import shutil
import sys
from collections import Counter, defaultdict
from html import unescape
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import unquote, urlsplit

import jinja2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import site_export  # noqa: E402
import site_export_v2 as v2  # noqa: E402

BASE_URL = 'https://db.ruarxive.org'
REPO_URL = site_export.REPO_URL
# Files shown on a page; the API lists all of them.
MAX_FILES = 200
# ReplayWeb.page reads a whole WARC in the browser, so larger files need a server such as pywb.
MAX_BROWSER_WARC = 2 * 10**9
MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября',
          'декабря']
KIND_NAMES = {
    'warc': 'веб-архив', 'archive': 'архив', 'data': 'данные', 'media': 'аудио, видео, фото', 'document': 'документ',
    'index': 'индекс CDX', 'log': 'журнал сбора', 'crawl-db': 'база краулера', 'service': 'служебный', 'other': 'прочее',
}
KIND_ORDER = [*v2.MAIN_KINDS, 'other', 'index', 'crawl-db', 'log', 'service']
DOWNLOADS = [
    ('records.jsonl.zst', 'Записи: сведения о каждой съёмке'),
    ('records.parquet', 'Записи'),
    ('collections.jsonl.zst', 'Коллекции'),
    ('collections.parquet', 'Коллекции'),
    ('resources.jsonl.zst', 'Файлы, описанные в записях'),
    ('resources.parquet', 'Файлы, описанные в записях'),
    ('ruarxive.duckdb', 'База DuckDB с таблицами collections, records и resources'),
    (v2.FILES_NAME, 'Все известные файлы хранилища, включая файлы без записей'),
]
FILE_SUFFIX = re.compile(r'(\.(warc|wacz|cdx|log|7z|zip|gz|xz|zst|txt))+$')
DATE_SUFFIX = re.compile(r'_(\d{8}|\d{4})$')

logger = logging.getLogger('website')


# Names and addresses of sites

def convert_labels(host: str, convert) -> str:
    labels = []
    for label in host.split('.'):
        try:
            labels.append(convert(label))
        except UnicodeError:
            labels.append(label)
    return '.'.join(labels)


def site_name(name: str) -> str:
    """One name for all captures of a site: no www., Unicode instead of Punycode, no file extension or date."""
    name = name.lower().strip('\ufeff ').removeprefix('www.')
    name = DATE_SUFFIX.sub('', FILE_SUFFIX.sub('', name)) or name
    return convert_labels(name.strip('\ufeff '), lambda s: s.encode('ascii').decode('idna'))


def site_slug(name: str) -> str:
    """ASCII folder name; it must not start with a dot, because GitHub Pages leaves such folders out."""
    ascii_name = convert_labels(name, lambda s: s.encode('idna').decode('ascii') if s else s)
    return re.sub(r'[^a-z0-9._-]+', '-', ascii_name).strip('.-') or 'site'


# Text formatting

def format_size(size: Optional[int]) -> str:
    if size is None:
        return 'неизвестен'
    value = float(size)
    for unit in ('байт', 'КБ', 'МБ', 'ГБ', 'ТБ'):
        if value < 999.5 or unit == 'ТБ':
            break
        value /= 1000
    digits = 0 if unit == 'байт' else 2 if unit == 'ТБ' else 1 if value < 99.95 else 0
    return f'{value:.{digits}f}'.replace('.', ',') + '\u00a0' + unit


def format_number(value: int) -> str:
    return f'{value:,}'.replace(',', '\u00a0')


def format_date(value: Optional[str]) -> str:
    if not value or not re.match(r'\d{4}-\d{2}-\d{2}', value):
        return ''
    return f'{int(value[8:10])}\u00a0{MONTHS[int(value[5:7]) - 1]} {value[:4]}'


def plural(value: int, one: str, few: str, many: str) -> str:
    if value % 10 == 1 and value % 100 != 11:
        word = one
    elif 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        word = few
    else:
        word = many
    return f'{format_number(value)}\u00a0{word}'


def years(dates: List[str]) -> str:
    found = sorted({d[:4] for d in dates if d})
    return '' if not found else found[0] if len(found) == 1 else f'{found[0]}–{found[-1]}'


# Model of the pages

class Fields(dict):
    """Fields of a YAML file; the templates may ask for optional ones."""

    def __missing__(self, key):
        return None


def load_files(path: Path, catalog: Dict) -> List[Dict]:
    """Storage files assigned to the records as they are now, even if the list is older than the records."""
    rows = [
        {'path': f['path'], 'collection': site_export.classify_path(f['path'])['collection'], 'domain': f['resource'],
         'bytes': f['size'], 'modified': f['modified'], 'listed': f['listed']}
        for f in v2.read_files(path) if f['listed']
    ]
    return v2.index_files(rows, catalog)


def sort_files(files: List[Dict]) -> List[Dict]:
    return sorted(files, key=lambda f: (KIND_ORDER.index(f['kind']), -(f['size'] or 0), f['path']))


def short_names(files: List[Dict]) -> None:
    """File names relative to the folder that the files share."""
    if not files:
        return
    folder = files[0]['path'].rpartition('/')[0]
    for f in files:
        while folder and not f['path'].startswith(folder + '/'):
            folder = folder.rpartition('/')[0]
    for f in files:
        f['label'] = f['path'][len(folder):].lstrip('/')


def file_groups(files: List[Dict]) -> Dict:
    """Files for a page: what to download, then auxiliary and service files, folded."""
    files = [dict(f) for f in sort_files(files)]
    short_names(files)
    main = [f for f in files if f['kind'] in v2.MAIN_KINDS or f['kind'] == 'other']
    extra = [f for f in files if f['kind'] in ('index', 'crawl-db', 'log', 'service')]
    if not main:
        main, extra = extra, []
    return {
        'main': main[:MAX_FILES], 'main_total': len(main), 'main_size': v2.total(main),
        'extra': extra[:MAX_FILES], 'extra_total': len(extra), 'extra_size': v2.total(extra),
    }


def instructions(files: List[Dict]) -> Dict:
    """What to run to open the files of a capture; the largest file of each type serves as the example."""
    main = [f for f in sort_files(files) if f['kind'] in v2.MAIN_KINDS]

    def largest(pattern: str) -> Optional[Dict]:
        found = [f for f in main if re.search(pattern, f['path'], re.IGNORECASE)]
        return max(found, key=lambda f: f['size'] or 0, default=None)

    def example(f: Optional[Dict]) -> Optional[Dict]:
        return f and {'name': shlex.quote(f['path'].rpartition('/')[2]), 'size': f['size']}

    def download(f: Dict) -> Dict:
        name, url = f['path'].rpartition('/')[2], shlex.quote(f['url'])
        # curl -O would keep the %XX of the address in the name of the file
        same_name = f['url'].rpartition('/')[2] == name
        return {
            'name': name, 'url': url,
            'curl': f'curl -LO {url}' if same_name else f'curl -L -o {shlex.quote(name)} {url}',
            'is_warc': bool(re.search(r'\.warc(\.gz)?$', name)),
            'has_more': len(main) > 1,
        }

    warc = largest(r'\.(warc|warc\.gz|wacz)$')
    return {
        'warc': example(warc),
        'in_browser': bool(warc) and (warc['size'] or 0) <= MAX_BROWSER_WARC,
        'warc_xz': example(largest(r'\.warc\.xz$')),
        'archive': example(largest(r'\.(7z|zip|rar)$')),
        'download': download(main[0]) if main else None,
    }


class Website:
    """The catalog and the files, linked to each other the way the pages show them."""

    def __init__(self, project_root: Path):
        catalog = site_export.load_catalog(project_root)
        self.files = load_files(project_root / 'data' / 'datasets' / v2.FILES_NAME, catalog)
        self.updated = json.loads(
            (project_root / 'data/datasets/site/v2/summary.json').read_text(encoding='utf-8'))['generatedAt']
        by_record = v2.group([f for f in self.files if f['record']], lambda f: f['record'])
        self.records = sorted(
            (self.make_record(r, by_record.get(r['id'], [])) for r in catalog['records']), key=lambda r: r['id'])
        self.sites = self.make_sites()
        self.collections = self.make_collections(catalog['collections'])
        self.names = catalog['names']
        self.folders = self.make_folders()

    def make_record(self, data: Dict, files: List[Dict]) -> Dict:
        # A copy in the same storage is shown as a link next to the original, not as one more file.
        # A copy in Backblaze has the path of the original.
        copies = {path for f in files for url in f['mirrors'] if (path := v2.storage_path(url)) != f['path']}
        files = [f for f in files if f['path'] not in copies]
        domain = data.get('domain') or next((f['resource'] for f in files), '')
        # `created` is the capture date of the records imported from the storage; the curated ones have a source.
        captured = str(data.get('date') or ('' if data.get('source') else data.get('created')) or '')[:10]
        url = (data.get('url') or '').strip()
        return {
            'id': data['id'], 'data': Fields(data), 'name': data['name'], 'site': site_name(domain) if domain else '',
            'url': url if url.startswith(('http://', 'https://')) else '',
            'captured': captured, 'created': str(data.get('created') or '')[:10],
            'collection': data['collection']['slug'], 'files': files, 'size': v2.total(files),
            'folders': self.unknown_folders(data, files),
            'status': data.get('status') or 'содержимое не распознано', 'status_id': data.get('status_id') or 'unknown',
        }

    @staticmethod
    def unknown_folders(data: Dict, files: List[Dict]) -> List[str]:
        """Folders that a record links to because no listing shows their files."""
        folders = [r['url'] for r in data.get('resources') or [] if r.get('type') == 'folder']
        return [url for url in folders if not any(f['path'].startswith(v2.storage_path(url) or url) for f in files)]

    def make_sites(self) -> Dict[str, Dict]:
        sites: Dict[str, Dict] = {}

        def site(name: str) -> Dict:
            return sites.setdefault(name, {'name': name, 'records': [], 'files': []})

        for r in self.records:
            if r['site']:
                site(r['site'])['records'].append(r)
        for f in self.files:
            if not f['record'] and f['resource']:
                site(site_name(f['resource']))['files'].append(f)

        taken = set()
        for name in sorted(sites):
            own = sites[name]
            slug = base = site_slug(name)
            n = 1
            while slug in taken:
                n += 1
                slug = f'{base}-{n}'
            taken.add(slug)
            own['slug'] = slug
            own['records'].sort(key=lambda r: (r['captured'] or r['created'], r['id']))
            own['size'] = sum(r['size'] for r in own['records']) + v2.total(own['files'])
            own['years'] = years([r['captured'] for r in own['records']] + [f['modified'] for f in own['files']])
        return dict(sorted(sites.items()))

    def loose_sites(self, files: List[Dict]) -> List[Dict]:
        """Sites with files that belong to no record."""
        found = []
        for name, own in v2.group([f for f in files if f['resource']], lambda f: site_name(f['resource'])).items():
            found.append({'site': self.sites[name], 'files': len(own), 'size': v2.total(own),
                          'years': years([f['modified'] for f in own])})
        return sorted(found, key=lambda s: s['site']['name'])

    def make_collections(self, collections: List[Dict]) -> List[Dict]:
        records = v2.group(self.records, lambda r: r['collection'])
        files = v2.group([f for f in self.files if f['catalogued']], lambda f: f['collection'])
        made = []
        for c in collections:
            own = sorted(records.get(c['slug'], []), key=lambda r: (r['site'] or r['name'].lower(), r['captured']))
            stored = files.get(c['slug'], [])
            made.append({
                'slug': c['slug'], 'name': c['name'], 'data': Fields(c), 'records': own, 'files': len(stored),
                'size': v2.total(stored), 'loose': self.loose_sites([f for f in stored if not f['record']]),
                'years': years([r['captured'] for r in own]) or years([f['modified'] for f in stored]),
            })
        return sorted(made, key=lambda c: c['name'].lower().strip('«"'))

    def make_folders(self) -> List[Dict]:
        """Storage folders that belong to no collection of the catalog."""
        folders = []
        for name, own in v2.group([f for f in self.files if not f['catalogued']], lambda f: f['collection']).items():
            folders.append({'name': name, 'files': len(own), 'size': v2.total(own), 'sites': self.loose_sites(own),
                            'listed': file_groups(own)})
        return sorted(folders, key=lambda f: -f['size'])

    def moved_folders(self) -> Dict[str, str]:
        """Folder of the catalog -> page of its record, or of its collection when it has several records.

        A link made before the folder was described must still work.
        """
        own = {f['name'] for f in self.folders}
        moved = {}
        for folder, found in v2.group([f for f in self.files if f['catalogued']], lambda f: v2.folder_of(f['path'])).items():
            records = {f['record'] for f in found}
            if folder in own:
                continue
            if len(records) == 1 and None not in records:
                moved[folder] = f'/records/{records.pop()}/'
            else:
                moved[folder] = f"/collections/{Counter(f['collection'] for f in found).most_common(1)[0][0]}/"
        return moved

    def search_index(self) -> Dict:
        """Rows [site, slug or '', record ID, name, collection, date, bytes, address when it is not a home page]."""
        labels = [*((c['slug'], c['name']) for c in self.collections), *(('', f['name']) for f in self.folders)]
        position = {slug or name: i for i, (slug, name) in enumerate(labels)}
        rows = []
        for r in self.records:
            slug = self.sites[r['site']]['slug'] if r['site'] else ''
            address = urlsplit(r['url'])
            row = [r['site'], '' if slug == r['site'] else slug, r['id'], '' if r['name'] == r['site'] else r['name'],
                   position[r['collection']], r['captured'], r['size']]
            if address.path.strip('/'):
                row.append(address.netloc.removeprefix('www.') + unquote(address.path).rstrip('/'))
            rows.append(row)
        for site in self.sites.values():
            for collection, own in v2.group(site['files'], lambda f: f['collection']).items():
                rows.append([site['name'], '' if site['slug'] == site['name'] else site['slug'], '', '',
                             position[collection], max(f['modified'][:10] for f in own), v2.total(own)])
        return {'collections': labels, 'rows': rows}


# Output

def api_file(f: Dict) -> Dict:
    return {key: f[key] for key in ('path', 'url', 'mirrors', 'size', 'modified', 'kind', 'listed')}


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')


def write_api(website: Website, project_root: Path, api: Path) -> None:
    def brief(r: Dict) -> Dict:
        return {'id': r['id'], 'name': r['name'], 'site': r['site'], 'captured': r['captured'] or None,
                'status_id': r['data'].get('status_id'), 'files': len(r['files']), 'size': r['size']}

    for r in website.records:
        data = {key: value for key, value in r['data'].items() if key != 'resources'}
        write_json(api / 'records' / f"{r['id']}.json", {
            **data, 'site': r['site'], 'files': [api_file(f) for f in sort_files(r['files'])], 'folders': r['folders']})
    listed = []
    for c in website.collections:
        data = {key: value for key, value in c['data'].items() if key not in ('records', 'files')}
        listed.append({**data, 'num_files': c['files'], 'size': c['size']})
        write_json(api / 'collections' / f"{c['slug']}.json",
                   {**listed[-1], 'records': [brief(r) for r in c['records']]})
    write_json(api / 'collections.json', listed)
    for name in ('summary.json', 'resources.json'):
        shutil.copyfile(project_root / 'data/datasets/site/v2' / name, api / name)


def write_sitemap(paths: List[str], base_url: str, output_dir: Path) -> None:
    urls = ''.join(f'<url><loc>{base_url}{path}</loc></url>\n' for path in paths)
    (output_dir / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n', encoding='utf-8')
    (output_dir / 'robots.txt').write_text(
        f'User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n', encoding='utf-8')


def build(project_root: Path, output_dir: Path, base_url: str = BASE_URL) -> Website:
    base_url = base_url.rstrip('/')
    base_path = urlsplit(base_url).path
    website = Website(project_root)

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(Path(__file__).resolve().parent / 'templates'), autoescape=True,
        undefined=jinja2.StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters.update(size=format_size, number=format_number, date=format_date)
    env.globals.update(
        plural=plural, link=lambda path: base_path + path, base_url=base_url, repo_url=REPO_URL, updated=website.updated,
        kind_names=KIND_NAMES, cdn_prefix=v2.PUBLIC_PREFIX, b2_prefix=v2.B2_PREFIX, collection_names=website.names)

    if output_dir.exists():
        if any(output_dir.iterdir()) and not (output_dir / 'static' / 'search.js').is_file():
            raise ValueError(f'{output_dir} holds something other than a build of the website, not replaced')
        shutil.rmtree(output_dir)
    shutil.copytree(Path(__file__).resolve().parent / 'static', output_dir / 'static')
    paths = []

    def page(path: str, template: str, listed: bool = True, **context) -> None:
        target = output_dir / path.lstrip('/')
        if path.endswith('/'):
            target /= 'index.html'
            if listed:
                paths.append(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(env.get_template(template).render(path=path, **context), encoding='utf-8')

    page('/', 'index.html', website=website, size=v2.total(website.files),
         largest=sorted(website.collections, key=lambda c: -c['size'])[:12])
    page('/collections/', 'collections.html', website=website)
    for c in website.collections:
        page(f"/collections/{c['slug']}/", 'collection.html', collection=c, sites=website.sites)
    for folder in website.folders:
        page(f"/folders/{folder['name']}", 'folder.html', folder=folder, max_files=MAX_FILES)
    for folder, target in website.moved_folders().items():
        page(f'/folders/{folder}', 'moved.html', listed=False, target=target)
    for r in website.records:
        site = website.sites.get(r['site'])
        page(f"/records/{r['id']}/", 'record.html', record=r, site=site, files=file_groups(r['files']),
             how=instructions(r['files']), max_files=MAX_FILES)
    for site in website.sites.values():
        loose = [{'collection': key, 'catalogued': own[0]['catalogued'], 'files': file_groups(own)}
                 for key, own in v2.group(site['files'], lambda f: f['collection']).items()]
        page(f"/sites/{site['slug']}/", 'site.html', site=site, loose=loose, max_files=MAX_FILES)

    (output_dir / 'data').mkdir(exist_ok=True)
    downloads = []
    for name, title in DOWNLOADS:
        source = project_root / 'data' / 'datasets' / name
        shutil.copyfile(source, output_dir / 'data' / name)
        downloads.append({'name': name, 'title': title, 'size': source.stat().st_size})
    page('/data/', 'data.html', downloads=downloads, example=website.records[0], collection=website.collections[0])
    page('/help/', 'help.html')
    page('/404.html', '404.html')
    write_json(output_dir / 'search.json', website.search_index())
    write_api(website, project_root, output_dir / 'api' / 'v1')
    write_sitemap(paths, base_url, output_dir)

    broken = broken_links(output_dir, base_path)
    if broken:
        raise ValueError('Broken internal links: ' + ', '.join(broken[:10]))
    logger.info(f'{len(website.collections)} collections, {len(website.records)} records, {len(website.sites)} sites '
                f'written to {output_dir}')
    return website


def broken_links(output_dir: Path, base_path: str = '') -> List[str]:
    """Internal links of the pages that lead nowhere."""
    targets = defaultdict(set)
    for page in output_dir.rglob('*.html'):
        for link in re.findall(r'(?:href|src)="(/[^"#?]*)', page.read_text(encoding='utf-8')):
            targets[unescape(link)].add(page)
    broken = []
    for link, pages in sorted(targets.items()):
        path = unquote(link)
        target = output_dir / path[len(base_path):].lstrip('/')
        if not path.startswith(base_path + '/') or not (target / 'index.html' if path.endswith('/') else target).is_file():
            broken.append(f'{link} ({min(pages).relative_to(output_dir)})')
    return broken


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Build the static website of the database')
    parser.add_argument('--base-url', default=BASE_URL, help=f'Address of the website (default: {BASE_URL})')
    parser.add_argument('--output-dir', default='build/website', help='Output directory, replaced as a whole')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    build(PROJECT_ROOT, PROJECT_ROOT / args.output_dir, args.base_url)
    return 0


if __name__ == '__main__':
    sys.exit(main())
