#!/usr/bin/env python3
"""
Schema 2 of the website export: links to files instead of storage folders.

Called by site_export.py, which reads the storage file lists. Every file is assigned to a record and
a collection of the catalog; files that only the catalog knows are added. Output (docs/SITE_EXPORT.md):
- data/datasets/site/v2/summary.json   — statistics with catalog collections and coverage;
- data/datasets/site/v2/resources.json — resources with links to their main files;
- data/datasets/files.jsonl.zst        — every known file.
"""

import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set
from urllib.parse import quote

import zstandard as zstd

from site_export import CRAWL_DIR_SUFFIX, PUBLIC_PREFIX, classify_path, load_catalog

SCHEMA_VERSION = 2
B2_PREFIX = 'https://f001.backblazeb2.com/file/IKPUBLIC/'
FILES_NAME = 'files.jsonl.zst'
# Files of one entry in resources.json; the complete list is in files.jsonl.zst.
MAX_FILES = 50

PACK = r'(\.(gz|xz|zst|bz2|7z))?$'
# The first match wins, letter case is ignored.
KINDS = [
    ('service', 'Служебные файлы краулера',
     r'\.(tmp|db-shm|db-wal|db-journal|gz-wpullinc|DAV)$|/(temp|dupes_db)/|/(stop|input_file)$'),
    ('log', 'Журналы сбора', r'\.log' + PACK + r'|-meta\.warc(\.gz)?$|/nohup\.out$'),
    ('warc', 'WARC', r'\.(warc|wacz)' + PACK),
    ('index', 'Индексы CDX', r'\.(cdx|cdxj|idx)' + PACK),
    ('crawl-db', 'Базы краулеров', r'/(wpull|warcindex)\.db' + PACK + r'|/sitearchive-[^/]*\.db' + PACK),
    ('data', 'Данные',
     r'\.(csv|tsv|json|jsonl|xml|sdmx|xlsx?|ods|dbf|mdb|sql|db|sqlite3?|duckdb|parquet|mbox)' + PACK),
    ('document', 'Документы', r'\.(docx?|rtf|odt|pdf|djvu|epub|fb2|pptx?)' + PACK),
    ('media', 'Аудио, видео, изображения', r'\.(mp3|mp4|ogg|wav|flac|avi|mkv|webm|mov|jpe?g|png|gif|tiff?)$'),
    ('archive', 'Архивы (7z, xz, zip и др.)', r'\.(7z|zip|xz|gz|tgz|tar|bz2|lz4|lzo|srep|zst|rar|arj|iso)(\.\d{3})?$'),
]
OTHER_KIND = ('other', 'Прочее')
KIND_LABELS = {**{key: label for key, label, _ in KINDS}, OTHER_KIND[0]: OTHER_KIND[1]}
# Top folders with a folder per data set, not per crawl and site.
DATASET_FOLDERS = {'apibackuper', 'datacollect', 'OGDHub'}
MAIN_KINDS = ['warc', 'archive', 'data', 'media', 'document']
# Control files that grab-site keeps in a crawl folder.
CONTROL_FILES = {
    'delay', 'igoff', 'id', 'ignores', 'start_url', 'igsets', 'max_content_length', 'concurrency', 'skipped_videos',
    'all_start_urls', 'skipped_max_content_length', 'video', 'scrape', 'cookies.txt', 'custom_hooks.py',
    'warc-extractor.py',
}

FILE_SUFFIX = re.compile(r'(\.(warc|wacz|cdx|log|7z|zip|gz|xz|zst|txt))+$')
DATE_SUFFIX = re.compile(r'_(\d{8}|\d{4})$')


def file_kind(path: str) -> str:
    folders, _, name = path.rpartition('/')
    if name in CONTROL_FILES and any(CRAWL_DIR_SUFFIX.search(folder) for folder in folders.split('/')):
        return 'service'
    for key, _, pattern in KINDS:
        if re.search(pattern, f'/{path}', re.IGNORECASE):
            return key
    return OTHER_KIND[0]


def url_path(path: str) -> str:
    return quote(path, safe="/~!$&'()*+,;=:@")


def storage_path(url: str) -> Optional[str]:
    for prefix in (PUBLIC_PREFIX, B2_PREFIX):
        if url.startswith(prefix):
            return url[len(prefix):]
    return None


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


def folder_of(path: str) -> str:
    """Folder of an uncatalogued collection: webcollect2020/gov2020/, or the top folder for files in it."""
    return '/'.join(path.split('/')[:-1][:2]) + '/'


def capture_folders(path: str) -> List[str]:
    """Folders that a record may own, the deepest first: a folder of a site or, in DATASET_FOLDERS, of a data set."""
    folders = path.split('/')[:-1]
    top = 2 if folders and folders[0] in DATASET_FOLDERS else 3
    return ['/'.join(folders[:depth]) for depth in range(len(folders), top - 1, -1)]


class Catalog:
    """Finds the record and the collection of a storage path."""

    def __init__(self, catalog: Dict):
        self.names = catalog['names']
        self.record_of_file: Dict[str, Dict] = {}
        self.resource_of_file: Dict[str, Dict] = {}
        self.record_of_copy: Dict[str, Dict] = {}
        folders = defaultdict(dict)
        for record in catalog['records']:
            for resource in record.get('resources') or []:
                path = storage_path(resource['url'])
                if path is None or resource.get('type') == 'folder':
                    continue
                self.record_of_file[path] = record
                self.resource_of_file[path] = resource
                # A copy in another folder of the storage belongs to the record too.
                copies = {storage_path(url) for url in resource.get('mirrors') or []} - {path, None}
                self.record_of_copy.update({copy: record for copy in copies})
                for folder in capture_folders(path):
                    folders[folder][record['id']] = record
        # The other files of a capture lie next to the listed ones, unless several records share the folder.
        self.record_of_folder = {f: next(iter(rs.values())) for f, rs in folders.items() if len(rs) == 1}
        self.claims = defaultdict(set)
        for collection in catalog['collections']:
            for prefix in collection.get('storage_paths') or []:
                self.claims[prefix].add(collection['slug'])

    def record(self, path: str) -> Optional[Dict]:
        folders = (self.record_of_folder.get(folder) for folder in capture_folders(path))
        return self.record_of_file.get(path) or self.record_of_copy.get(path) or next(filter(None, folders), None)

    def collection(self, path: str, derived: str) -> Optional[str]:
        record = self.record(path)
        if record:
            return record['collection']['slug']
        folders = path.split('/')[:-1]
        for depth in (2, 1):
            claims = self.claims.get('/'.join(folders[:depth]) + '/', set()) if len(folders) >= depth else set()
            if len(claims) == 1:
                return next(iter(claims))
        # Folders of other years: webcollect2022/duma/ belongs to duma.
        return derived if len(folders) >= 2 and derived in self.names else None


def index_files(rows: List[Dict], catalog: Dict) -> List[Dict]:
    finder = Catalog(catalog)
    files, listed = [], set()

    def add(path: str, folder: str, resource: str, size: Optional[int], modified: str, seen: Optional[str]) -> None:
        record = finder.record(path)
        slug = finder.collection(path, folder)
        entry = finder.resource_of_file.get(path, {})
        files.append({
            'path': path,
            'url': (B2_PREFIX if entry.get('url', '').startswith(B2_PREFIX) else PUBLIC_PREFIX) + url_path(path),
            'mirrors': entry.get('mirrors') or [],
            'size': size,
            'modified': modified,
            'kind': file_kind(path),
            'collection': slug or folder_of(path),
            'catalogued': slug is not None,
            'record': record['id'] if record else None,
            'resource': resource,
            'listed': seen,
            'folder': folder,
        })

    for r in rows:
        listed.add(r['path'])
        add(r['path'], r['collection'], r['domain'], r['bytes'], r['modified'], r['listed'])
    for path, record in finder.record_of_file.items():
        if path in listed:
            continue
        resource = finder.resource_of_file[path]
        place = classify_path(path)
        modified = str(resource.get('modified') or record.get('date') or record.get('created') or '')[:19]
        add(path, place['collection'], place['domain'].lower(), resource.get('size'), modified, None)
    return sorted(files, key=lambda f: f['path'])


def main_files(files: List[Dict]) -> List[Dict]:
    """What a reader downloads: archives and data first, otherwise anything but service files."""
    chosen = [f for f in files if f['kind'] in MAIN_KINDS] or [f for f in files if f['kind'] != 'service']
    order = {kind: i for i, kind in enumerate(MAIN_KINDS)}
    return sorted(chosen, key=lambda f: (order.get(f['kind'], len(order)), -(f['size'] or 0), f['path']))[:MAX_FILES]


def file_link(f: Dict) -> Dict:
    link = {'path': url_path(f['path']), 'bytes': f['size'], 'date': f['modified'][:10], 'kind': f['kind']}
    if not f['url'].startswith(PUBLIC_PREFIX):
        link['url'] = f['url']
    if f['mirrors']:
        link['mirrors'] = f['mirrors']
    return link


def total(files: List[Dict]) -> int:
    return sum(f['size'] or 0 for f in files)


def group(files: List[Dict], key) -> Dict[str, List[Dict]]:
    groups = defaultdict(list)
    for f in files:
        groups[key(f)].append(f)
    return groups


def without_copies(files: List[Dict]) -> List[Dict]:
    """Files of a record; a copy in the same storage is a link next to the original, not one more file.

    A copy in Backblaze has the path of the original.
    """
    copies = {path for f in files for url in f['mirrors'] if (path := storage_path(url)) != f['path']}
    return [f for f in files if f['path'] not in copies]


def record_site(record: Dict, files: List[Dict]) -> str:
    """Site or data set of a record; `files` are its files without copies."""
    domain = record.get('domain') or next((f['resource'] for f in files), '')
    return site_name(domain) if domain else ''


def site_names(files: List[Dict], catalog: Dict) -> Set[str]:
    """Sites and data sets that have a page on db.ruarxive.org: those of the records and of the files without one."""
    by_record = group([f for f in files if f['record']], lambda f: f['record'])
    names = {record_site(r, without_copies(by_record.get(r['id'], []))) for r in catalog['records']}
    names |= {site_name(f['resource']) for f in files if not f['record'] and f['resource']}
    return names - {''}


def build_resources(files: List[Dict]) -> List[Dict]:
    resources = []
    for name, own in sorted(group([f for f in files if f['resource']], lambda f: f['resource']).items()):
        entries = []
        for collection, part in group(own, lambda f: f['collection']).items():
            dates = [f['modified'][:10] for f in part if f['modified']]
            entries.append({
                'collection': collection,
                'records': sorted({f['record'] for f in part if f['record']}),
                'files': [file_link(f) for f in main_files(part)],
                'totalFiles': len(part),
                'totalBytes': total(part),
                'firstDate': min(dates, default=None),
                'lastDate': max(dates, default=None),
            })
        entries.sort(key=lambda e: (-e['totalBytes'], e['collection']))
        resources.append({'name': name, 'entries': entries})
    return resources


def build_summary(files: List[Dict], v1: Dict, catalog: Dict, resources: int) -> Dict:
    extra = [f for f in files if f['listed'] is None]
    sources = list(v1['sources'])
    if extra:
        sources.append({
            'kind': 'catalog',
            'file': 'data/records',
            'url': v1['catalog']['url'],
            'date': v1['generatedAt'],
            'dirs': sorted({f['path'].split('/')[0] for f in extra}),
            'files': len(extra),
            'bytes': total(extra),
            'skippedRows': 0,
        })
    collections = []
    for key, own in group(files, lambda f: f['collection']).items():
        collections.append({
            'id': key,
            'title': catalog['names'].get(key),
            'catalogued': own[0]['catalogued'],
            'folders': sorted({folder_of(f['path']) for f in own}),
            'files': len(own),
            'bytes': total(own),
            'resources': len({f['resource'] for f in own if f['resource']}),
            'records': len({f['record'] for f in own if f['record']}),
        })
    collections.sort(key=lambda c: (-c['bytes'], c['id']))
    with_record = [f for f in files if f['record']]
    kinds = group(files, lambda f: f['kind'])
    return {
        'schemaVersion': SCHEMA_VERSION,
        'generatedAt': v1['generatedAt'],
        'publicPrefix': PUBLIC_PREFIX,
        'sources': sources,
        'unknownDirs': v1['unknownDirs'],
        'catalog': {
            'url': v1['catalog']['url'],
            'collections': v1['catalog']['collections'],
            'records': v1['catalog']['records'],
            'files': len(with_record),
            'bytes': total(with_record),
            'uncatalogued': sum(not c['catalogued'] for c in collections),
        },
        'totals': {
            'bytes': total(files),
            'files': len(files),
            'sites': len(site_names(files, catalog)),
            'resources': resources,
            'collections': len(collections),
        },
        'byYear': [
            {'year': year, 'bytes': total(own), 'files': len(own)}
            for year, own in sorted(group(files, lambda f: f['modified'][:4]).items())
        ],
        'kinds': [
            {'key': key, 'label': label, 'bytes': total(kinds[key]), 'files': len(kinds[key])}
            for key, label in KIND_LABELS.items() if key in kinds
        ],
        'collections': collections,
    }


def write(files: List[Dict], v1: Dict, catalog: Dict, output_dir: Path) -> None:
    resources = build_resources(files)
    summary = build_summary(files, v1, catalog, len(resources))
    used = {f['collection'] for f in files}
    index = {
        'schemaVersion': SCHEMA_VERSION,
        'generatedAt': v1['generatedAt'],
        'publicPrefix': PUBLIC_PREFIX,
        'collectionNames': {slug: name for slug, name in sorted(catalog['names'].items()) if slug in used},
        'resources': resources,
    }
    (output_dir / 'v2').mkdir(parents=True, exist_ok=True)
    with open(output_dir / 'v2' / 'summary.json', 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write('\n')
    with open(output_dir / 'v2' / 'resources.json', 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    columns = ['path', 'url', 'mirrors', 'size', 'modified', 'kind', 'collection', 'record', 'resource', 'listed']
    lines = ''.join(json.dumps({c: f[c] for c in columns}, ensure_ascii=False, separators=(',', ':')) + '\n' for f in files)
    (output_dir.parent / FILES_NAME).write_bytes(zstd.ZstdCompressor(level=15).compress(lines.encode('utf-8')))


def read_files(path: Path) -> Iterator[Dict]:
    with open(path, 'rb') as f:
        for line in io.TextIOWrapper(zstd.ZstdDecompressor().stream_reader(f), encoding='utf-8'):
            yield json.loads(line)


def check(output_dir: Path, project_root: Path) -> List[str]:
    """Validate schema 2 without the source file lists: totals, links and references to the catalog."""
    try:
        summary = json.loads((output_dir / 'v2' / 'summary.json').read_text(encoding='utf-8'))
        index = json.loads((output_dir / 'v2' / 'resources.json').read_text(encoding='utf-8'))
        files = {f['url']: f for f in read_files(output_dir.parent / FILES_NAME)}
    except (OSError, ValueError, zstd.ZstdError) as e:
        return [str(e)]

    problems = []
    for name, data, keys in (
        ('summary.json', summary,
         ['generatedAt', 'sources', 'unknownDirs', 'catalog', 'totals', 'byYear', 'kinds', 'collections']),
        ('resources.json', index, ['generatedAt', 'publicPrefix', 'collectionNames', 'resources']),
    ):
        if data.get('schemaVersion') != SCHEMA_VERSION:
            problems.append(f"v2/{name}: schemaVersion {data.get('schemaVersion')}, expected {SCHEMA_VERSION}")
        problems += [f'v2/{name}: missing {key}' for key in keys if key not in data]
    if problems:
        return problems
    if summary['generatedAt'] != index['generatedAt']:
        problems.append('v2: summary.json and resources.json come from different runs')

    totals = summary['totals']
    if len(files) != totals['files'] or total(list(files.values())) != totals['bytes']:
        problems.append(f'v2: {FILES_NAME} differs from the totals of summary.json')
    for part in ('sources', 'byYear', 'kinds', 'collections'):
        for field in ('files', 'bytes'):
            value = sum(item[field] for item in summary[part])
            if value != totals[field]:
                problems.append(f'v2/summary.json: {part}.{field} = {value}, totals.{field} = {totals[field]}')
    if len(index['resources']) != totals['resources']:
        problems.append(f"v2/resources.json: {len(index['resources'])} resources, totals say {totals['resources']}")

    sites = len(site_names(list(files.values()), load_catalog(project_root)))
    if sites != totals.get('sites'):
        problems.append(f"v2/summary.json: totals.sites = {totals.get('sites')}, the catalog and {FILES_NAME} "
                        f'have {sites}; build the export again')

    broken = Counter()
    for resource in index['resources']:
        for entry in resource['entries']:
            for link in entry['files']:
                url = link.get('url') or index['publicPrefix'] + link['path']
                known = files.get(url)
                if link['path'].endswith('/') or known is None or known['size'] != link['bytes']:
                    broken[resource['name']] += 1
    if broken:
        problems.append(f'v2/resources.json: {sum(broken.values())} links are not in {FILES_NAME}, '
                        f"e.g. of {', '.join(sorted(broken)[:5])}")

    data_dir = project_root / 'data'
    records = {path.stem for path in (data_dir / 'records').glob('*/*.yaml')}
    slugs = {path.stem for path in (data_dir / 'collections').glob('*.yaml')}
    unknown = {f['record'] for f in files.values() if f['record']} - records
    unknown |= {c['id'] for c in summary['collections'] if c['catalogued']} - slugs
    if unknown:
        problems.append(f"v2: not in the catalog any more: {', '.join(sorted(unknown)[:10])}; build the export again")
    return problems
