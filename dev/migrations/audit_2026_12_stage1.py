#!/usr/bin/env python3
"""
Stage 1 of the audit of 2026-12-28 (docs/AUDIT-2026-12-28.md): fix names, links and statuses.

- collection names that were wrong, ambiguous or repeated; typos in two texts;
- links to folders replaced with links to the files in them;
- files of the storage attached to records that had none;
- a copy of a file in Backblaze B2 becomes `mirrors` of the resource instead of a second resource;
- sizes and dates of files taken from the storage file lists;
- service files of the crawlers get `type: service`;
- records with archived content and without a status get the status `collected`.

Needs the storage file lists. Do not apply it after stage 5: it would call empty archives 'collected' again,
because MIN_CONTENT_SIZE is below the size of the header of a WARC. Afterwards run
scripts/update_record_collections.py and scripts/update_collections_from_records.py.

Usage: python3 dev/migrations/audit_2026_12_stage1.py --filelists data/filelists [--dry-run]
"""

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import yaml
import zstandard as zstd

try:
    from yaml import CSafeLoader as SafeLoader
except ImportError:
    from yaml import SafeLoader

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CDN = 'https://cdn.ruarxive.org/public/'
B2 = 'https://f001.backblazeb2.com/file/IKPUBLIC/'
STORAGE_PREFIX = '/pool2/archive/public/'

COLLECTION_NAMES = {
    # Wrong
    'newtimes2022': 'The New Times, 2022',
    'mosreg': 'Правительство Московской области, 2014',
    'mosreg2014': 'Правительство Московской области: старые сайты ведомств',
    'artists_garagemca': 'Художники',
    'institutions_garage': 'Институции современного искусства',
    'sud': 'Квалификационные коллегии судей, 2017',
    'hse': 'Курсы Python матфака НИУ ВШЭ, 2018',
    'ngofunds': 'Рыбаков Фонд и Комитет гражданских инициатив, 2017',
    'spbgov': 'Комитет финансов Санкт-Петербурга, 2017',
    'webcollect': 'Зеркала сайтов (HTTrack), 2010–2013',
    # Repeated or too general
    'artculturemedia_garage': 'Медиа об искусстве и культуре (список музея «Гараж»)',
    'artculturemedia_sygma': 'Медиа об искусстве и культуре (список syg.ma)',
    'data': 'Порталы открытых данных, 2014',
    'dataportals': 'Порталы открытых данных: выгрузки, 2013–2025',
    'opendata': 'Порталы открытых данных, март 2024',
    'opengov': 'Открытое правительство, 2015',
    'opengov2017': 'Открытое правительство, 2017',
    'memorial': '«Мемориал», 2013–2017',
    'memorial2021': '«Мемориал», 2021',
    'entertainment2022': 'Coub, 2022',
    'usaid': 'Программа DHS (USAID), 2025',
    'ukraine': 'Государственные органы Украины, 2014',
    'reforms': 'ЦСР и «Стратегия-2035», 2017',
    'politics': 'Политические партии и движения',
    'customs': 'Федеральная таможенная служба, 2017',
    'fedmineconom': 'Минэкономразвития России, 2017',
    'minfin': 'Минфин России, 2017',
}
COLLECTION_DESCRIPTIONS = {'newtimes2022': 'Сайт и другие онлайн ресурсы The New Times'}
TYPOS = {'большошо террора': 'большого террора', 'художницв': 'художницы'}

# Records without files whose site has a folder in the storage: record -> folder.
# old-guelman-ru is left out: it is a section of old.guelman.ru, saved by old-guelman-ru-1.
RECORD_FOLDERS = {
    **{record: f'webcollect2022/culture2022/{folder}/' for record, folder in {
        'artuzel-com': 'artuzel.com', 'gorky-media': 'gorky.media', 'iskusstvo-info-ru': 'iskusstvo-info.ru',
        'knife-media': 'knife.media', 'spectate-ru': 'spectate.ru', 'theblueprint-ru': 'theblueprint.ru',
        'ayarkut-com': 'ayarkut.com', 'belyprize-ru': 'belyprize.ru', 'cc19-org': 'cc19.org',
        'conceptualism-letov-ru': 'conceptualism.letov.ru', 'easteast-world': 'easteast.world',
        'siberian-archive-ru': 'siberian-archive.ru', 'typography-online-ru': 'typography-online.ru',
        'inde-io': 'inde.io',
    }.items()},
    'rusteam-permian-ru': 'webcollect2022/history/www.rusteam.permian.ru/',
    'cableman-ru': 'webcollect2022/media2022/cableman.ru/',
    'holod-media': 'webcollect2022/media2022/holod.media/',
    'thebell-io': 'webcollect2022/media2022/thebell.io/',
    'trv-science-ru': 'webcollect2022/media2022/trv-science.ru/',
    'wonderzine-com': 'webcollect2022/media2022/wonderzine.com/',
    'blago-ru': 'webcollect2022/ngo2022/blago.ru/',
    'philanthropy-ru': 'webcollect2022/ngo2022/philanthropy.ru/',
    'evolutionfund-ru': 'webcollect2022/science/evolutionfund.ru/',
    'futurist-ru': 'webcollect2022/science/futurist.ru/',
    'klnran-ru': 'webcollect2022/science/klnran.ru/',
    'nauchka-ru': 'webcollect2022/science/nauchka.ru/',
    'thinkkazan-com': 'webcollect2022/science/thinkkazan.com/',
    'vral-li': 'webcollect2022/science/vral.li/',
    'zapovednik-space': 'webcollect2022/science/zapovednik.space/',
}
# Files named by hand. The archive of 2022-03-04 is neither in the storage lists nor in B2; the
# folder holds the one of 2022-04-08, the date of the record.
RECORD_FILES = {
    'echo-msk-ru': 'webcollect2022/echomskru2022/echomskru_victory_mp3/echomskru_mp3.zip',
    't-me-6': 'webcollect2022/novayagazeta2022/novayagazeta.ru_telegram/novayagazeta_telegram_20220408.zip',
}
# Files present in B2 (HEAD on 2026-12-28) but in no storage list: B2 is the primary address.
B2_ONLY_SIZES = {'webcollect2022/echomskru2022/echo.msk.ru/echo.msk.ru.warc.gz': 186234035346}

SERVICE_RE = re.compile(r'^(stop|input_file)$|\.(tmp|db-shm|db-wal|db-journal|gz-wpullinc)$')
CONTENT_RE = re.compile(
    r'\.(warc|wacz|7z|zip|rar|tar|tgz|lzo|srep|parquet|jsonl|csv|xls|xlsx|doc|mp3|sql|\d{3})(\.(gz|xz|zst|7z|\d+))*$')
# A WARC or 7z below this size holds no pages, only its own header.
MIN_CONTENT_SIZE = 2000


def read_text(path: Path) -> Iterator[str]:
    if path.suffix != '.zst':
        yield from open(path, encoding='utf-8', newline='')
        return
    with open(path, 'rb') as f:
        yield from io.TextIOWrapper(zstd.ZstdDecompressor().stream_reader(f), encoding='utf-8', newline='')


def load_storage(filelists: Path) -> Dict[str, Dict]:
    """Path under /public/ -> size and modification time; newer lists win."""
    storage: Dict[str, Dict] = {}
    for path in sorted(filelists.glob('allarchives_*.csv.zst')):
        rows = csv.reader(read_text(path))
        next(rows)
        for row in rows:
            if len(row) == 7 and row[4].isdigit() and row[6].startswith(CDN):
                storage[row[6][len(CDN):]] = {'size': int(row[4]), 'modified': row[5]}
    for path in sorted([*filelists.glob('files_*.jsonl'), *filelists.glob('files_*.jsonl.zst')]):
        for line in read_text(path):
            item = json.loads(line) if line.strip() else {}
            if item.get('path', '').startswith(STORAGE_PREFIX) and isinstance(item.get('size'), int):
                storage[item['path'][len(STORAGE_PREFIX):]] = {'size': item['size'], 'modified': item['modified']}
    if not storage:
        sys.exit(f'No file lists in {filelists}')
    return storage


def extension(name: str) -> str:
    m = re.search(r'\.warc(\.gz|\.xz|\.zst)?$', name)
    return m.group(0) if m else Path(name).suffix


def file_type(name: str) -> str:
    if SERVICE_RE.search(name):
        return 'service'
    if re.search(r'\.warc(\.gz|\.xz|\.zst)?$', name):
        return 'WARC'
    if name.endswith('.cdx'):
        return 'CDX'
    if name == 'wpull.db' or re.match(r'sitearchive-.+\.db$', name):
        return 'wpull database'
    if name.endswith('.log'):
        return 'wpull log'
    return ''


def new_resource(path: str, storage: Dict[str, Dict]) -> Dict:
    name = path.rsplit('/', 1)[-1]
    return {
        'name': name,
        'url': CDN + path,
        'size': storage[path]['size'],
        'modified': storage[path]['modified'].replace(' ', 'T'),
        'type': file_type(name),
        'extension': extension(name),
    }


def folder_files(folder: str, storage: Dict[str, Dict]) -> List[Dict]:
    """Files of a crawl: named after its folder. Skips pages that wget left next to them and stubs."""
    site = folder.rstrip('/').rsplit('/', 1)[-1]
    pattern = re.compile(rf'^(sitearchive-)?{re.escape(site)}\.(warc|warc\.gz|gz|cdx|log|db|db-wal|db-shm)$')
    return [
        new_resource(path, storage) for path in sorted(storage)
        if path.startswith(folder) and pattern.match(path[len(folder):]) and storage[path]['size'] > 100
    ]


def storage_path(url: str) -> Optional[str]:
    for prefix in (CDN, B2):
        if url.startswith(prefix):
            return url[len(prefix):]
    return None


def merge_mirrors(resources: List[Dict]) -> List[Dict]:
    """One resource per file: the B2 copy goes to `mirrors` of the CDN one."""
    copies = {storage_path(r['url']): r['url'] for r in resources if r['url'].startswith(B2)}
    originals = {storage_path(r['url']) for r in resources if r['url'].startswith(CDN)}
    merged = []
    for resource in resources:
        path = storage_path(resource['url'])
        if resource['url'].startswith(B2) and path in originals:
            continue
        if resource['url'].startswith(CDN) and path in copies:
            resource = dict(resource)
            if path in B2_ONLY_SIZES:
                resource['url'], resource['mirrors'] = copies[path], [resource['url']]
                resource['size'] = B2_ONLY_SIZES[path]
                resource['extension'] = extension(resource['name'])
            else:
                resource['mirrors'] = [copies[path]]
        merged.append(resource)
    return merged


def fix_record(record: Dict, storage: Dict[str, Dict], stats: Counter) -> None:
    record_id = record['id']
    for field in ('name', 'reason'):
        for typo, text in TYPOS.items():
            if typo in str(record.get(field, '')):
                record[field] = record[field].replace(typo, text)
                stats['typos'] += 1

    resources = record.get('resources') or []
    if not resources and record_id in RECORD_FOLDERS:
        resources = folder_files(RECORD_FOLDERS[record_id], storage)
        stats['records given files'] += 1
        # The crawl was finished and only waited for its upload.
        if record.get('status_id') == 'awaiting-storage':
            record['status'], record['status_id'] = 'собран', 'collected'
            stats['awaiting-storage -> collected'] += 1
    if record_id in RECORD_FILES and not any(r['url'] == CDN + RECORD_FILES[record_id] for r in resources):
        resources = [new_resource(RECORD_FILES[record_id], storage)]
        stats['records given a file by hand'] += 1

    expanded = []
    for resource in resources:
        path = storage_path(resource['url'])
        if path and path.endswith('/'):
            files = folder_files(path, storage)
            if files:
                expanded += files
                stats['folders replaced'] += 1
                continue
            if resource.get('type') != 'folder':
                resource['type'] = 'folder'
                stats['folders without known files'] += 1
        expanded.append(resource)

    count = len(expanded)
    resources = merge_mirrors(expanded)
    stats['mirrors merged'] += count - len(resources)

    for resource in resources:
        path = storage_path(resource['url'])
        if not resource.get('size') and 'size' not in resource and path in storage:
            resource['size'] = storage[path]['size']
            resource['modified'] = storage[path]['modified'].replace(' ', 'T')
            resource.setdefault('extension', extension(resource['name']))
            stats['sizes filled'] += 1
        if not resource.get('type') and SERVICE_RE.search(resource['name']):
            resource['type'] = 'service'
            stats['service files marked'] += 1

    if resources:
        record['resources'] = resources
    if resources and not record.get('status_id'):
        content = [r for r in resources if CONTENT_RE.search(r['name'])]
        if any((r.get('size') or 0) >= MIN_CONTENT_SIZE for r in content):
            record['status'], record['status_id'] = 'собран', 'collected'
            stats['status set to collected'] += 1
        else:
            stats['left without a status: no content'] += 1


def rewrite(path: Path, change, dry_run: bool) -> bool:
    before = path.read_text(encoding='utf-8')
    data = yaml.load(before, Loader=SafeLoader)
    original = json.dumps(data, ensure_ascii=False, default=str)
    change(data)
    if json.dumps(data, ensure_ascii=False, default=str) == original:
        return False
    if not dry_run:
        path.write_text(yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
                        encoding='utf-8')
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--filelists', type=Path, default=PROJECT_ROOT / 'data' / 'filelists')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    storage = load_storage(args.filelists)
    data_dir = PROJECT_ROOT / 'data'
    stats: Counter = Counter()

    def fix_collection(collection: Dict) -> None:
        slug = collection['slug']
        if slug in COLLECTION_NAMES and collection['name'] != COLLECTION_NAMES[slug]:
            collection['name'] = COLLECTION_NAMES[slug]
            stats['collections renamed'] += 1
        if slug in COLLECTION_DESCRIPTIONS:
            collection['description'] = COLLECTION_DESCRIPTIONS[slug]

    def fix_reasons(metadata: Dict) -> None:
        for item in metadata['items']:
            for typo, text in TYPOS.items():
                item['name'] = item['name'].replace(typo, text)

    for path in sorted((data_dir / 'collections').glob('*.yaml')):
        stats['collection files changed'] += rewrite(path, fix_collection, args.dry_run)
    rewrite(data_dir / 'metadata' / 'reasons.yaml', fix_reasons, args.dry_run)
    for path in sorted((data_dir / 'records').glob('*/*.yaml')):
        stats['record files changed'] += rewrite(path, lambda r: fix_record(r, storage, stats), args.dry_run)

    for key, value in stats.items():
        print(f'{key}: {value}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
