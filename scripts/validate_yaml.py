#!/usr/bin/env python3
"""
Validate YAML database structure and reference consistency.

Errors (exit code 1):
- collections: missing id/slug/name, id or slug differs from the file name, a name used twice,
  records list, num_records or storage_paths out of sync with data/records/<slug>/;
- records: missing id/name/collection, duplicate IDs, file name differs from the ID, folder without
  a collection file, collection reference differs from the folder, unknown metadata IDs,
  malformed resources, links to folders, a copy of a file listed as a resource of its own.

Warnings: empty collections, collection names out of sync, folders whose files are unknown
(type: folder), a status that contradicts the files, and URLs on cdn.ruarxive.org that are not found
in any storage listing: data/filelists/ or, where it is missing (as in CI), data/datasets/files.jsonl.zst.
"""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set

import yaml

try:
    from yaml import CSafeLoader as SafeLoader
except ImportError:
    from yaml import SafeLoader

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / 'scripts'))

from update_collections_from_records import STORAGE_PREFIXES, storage_paths  # noqa: E402

PUBLIC_PREFIX = 'https://cdn.ruarxive.org/public/'

METADATA_FIELDS = {
    'status_id': 'status.yaml',
    'resource_type_id': 'resource_types.yaml',
    'format_id': 'formats.yaml',
    'reason_id': 'reasons.yaml',
}


def load_yaml_file(file_path: Path):
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.load(f, Loader=SafeLoader)


class Report:
    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def error(self, path: Path, message: str) -> None:
        self.errors.append(f'{path.relative_to(PROJECT_ROOT)}: {message}')

    def warning(self, path: Path, message: str) -> None:
        self.warnings.append(f'{path.relative_to(PROJECT_ROOT)}: {message}')


def load_entities(directory: Path, pattern: str, report: Report) -> Dict[Path, Dict]:
    entities = {}
    for path in sorted(directory.glob(pattern)):
        try:
            data = load_yaml_file(path)
        except yaml.YAMLError as e:
            report.error(path, f'invalid YAML: {e}')
            continue
        if not isinstance(data, dict):
            report.error(path, 'not a mapping')
            continue
        entities[path] = data
    return entities


def load_metadata(metadata_dir: Path, report: Report) -> Dict[str, Set[str]]:
    ids = {}
    for file_name in [*METADATA_FIELDS.values(), 'sources.yaml']:
        path = metadata_dir / file_name
        if not path.exists():
            report.error(path, 'metadata file not found')
            ids[file_name] = set()
            continue
        ids[file_name] = {item['id'] for item in (load_yaml_file(path) or {}).get('items', []) if 'id' in item}
    return ids


def validate_collections(collections: Dict[Path, Dict], records_by_slug: Dict[str, Dict[str, Path]],
                         records: Dict[Path, Dict], report: Report) -> None:
    names: Dict[str, Path] = {}
    for path, collection in collections.items():
        name = collection.get('name')
        if name and name in names:
            report.error(path, f"name '{name}' is also used by {names[name].name}")
        elif name:
            names[name] = path
        missing = [field for field in ('id', 'slug', 'name') if not collection.get(field)]
        if missing:
            report.error(path, f"missing {', '.join(missing)}")
            continue
        if collection['slug'] != path.stem or collection['id'] != path.stem:
            report.error(path, f"id '{collection['id']}' and slug '{collection['slug']}' must equal the file name")

        actual = records_by_slug.get(collection['slug'], {})
        listed = [r.get('id') for r in collection.get('records') or []]
        duplicates = sorted(i for i, n in Counter(listed).items() if n > 1)
        if duplicates:
            report.error(path, f"records listed more than once: {', '.join(duplicates)}")
        unknown = sorted(set(listed) - set(actual))
        if unknown:
            report.error(path, f"records not in data/records/{collection['slug']}/: {', '.join(unknown)}")
        unlisted = sorted(set(actual) - set(listed))
        if unlisted:
            report.error(path, f"records missing from the records list: {', '.join(unlisted)}")
        if collection.get('num_records') != len(actual):
            report.error(path, f"num_records is {collection.get('num_records')}, data/records has {len(actual)}")
        if not actual:
            report.warning(path, 'collection has no records')
        paths = storage_paths([records[p] for p in actual.values()])
        if (collection.get('storage_paths') or []) != paths:
            report.error(path, f"storage_paths must be {paths} (run scripts/update_collections_from_records.py)")


def validate_resources(path: Path, record: Dict, report: Report) -> None:
    resources = record.get('resources')
    if resources is None:
        return
    if not isinstance(resources, list):
        report.error(path, 'resources must be a list')
        return
    urls = Counter()
    stored = Counter()
    for i, resource in enumerate(resources):
        if not isinstance(resource, dict) or not resource.get('name') or not resource.get('url'):
            report.error(path, f'resources[{i}] needs name and url')
            continue
        url = str(resource['url'])
        if not url.startswith(('https://', 'http://')):
            report.error(path, f'resources[{i}] url is not absolute: {url}')
        if url.endswith('/') and resource.get('type') != 'folder':
            report.error(path, f'resources[{i}] links to a folder, list its files: {url}')
        elif resource.get('type') == 'folder':
            report.warning(path, f'files of the folder are unknown: {url}')
        for prefix in STORAGE_PREFIXES:
            if url.startswith(prefix):
                stored[url[len(prefix):]] += 1
        mirrors = resource.get('mirrors', [])
        if not isinstance(mirrors, list) or not all(str(m).startswith(('https://', 'http://')) for m in mirrors):
            report.error(path, f'resources[{i}] mirrors must be a list of absolute URLs')
        if 'size' in resource and not isinstance(resource['size'], int):
            report.error(path, f"resources[{i}] size is not an integer: {resource['size']!r}")
        urls[resource['url']] += 1
    for url, count in urls.items():
        if count > 1:
            report.warning(path, f'resource listed {count} times: {url}')
    for stored_path, count in stored.items():
        if count > 1 and not any(urls[prefix + stored_path] > 1 for prefix in STORAGE_PREFIXES):
            report.error(path, f'copies of one file must be mirrors of one resource: {stored_path}')


def validate_records(records: Dict[Path, Dict], collections_by_slug: Dict[str, Dict],
                     metadata: Dict[str, Set[str]], report: Report) -> None:
    paths_by_id = defaultdict(list)
    for path, record in records.items():
        missing = [field for field in ('id', 'name', 'collection') if not record.get(field)]
        if missing:
            report.error(path, f"missing {', '.join(missing)}")
            if 'id' in missing:
                continue
        record_id = record['id']
        paths_by_id[record_id].append(path)
        if path.stem != record_id:
            report.error(path, f"id '{record_id}' must equal the file name")

        folder = path.parent.name
        collection = collections_by_slug.get(folder)
        if collection is None:
            report.error(path, f'no collection file data/collections/{folder}.yaml')
        ref = record.get('collection')
        if isinstance(ref, dict):
            if ref.get('id') != folder or ref.get('slug') != folder:
                report.error(path, f"collection id/slug {ref.get('id')}/{ref.get('slug')} must equal the folder '{folder}'")
            elif collection is not None and ref.get('name') != collection.get('name'):
                report.warning(path, f"collection name '{ref.get('name')}' differs from '{collection.get('name')}'")
        elif ref is not None:
            report.error(path, 'collection must be a mapping with id, slug and name')

        for field, file_name in METADATA_FIELDS.items():
            if field in record and record[field] not in metadata[file_name]:
                report.error(path, f"unknown {field} '{record[field]}' (data/metadata/{file_name})")
        source = record.get('source')
        if isinstance(source, dict) and source.get('id') not in metadata['sources.yaml']:
            report.error(path, f"unknown source id '{source.get('id')}' (data/metadata/sources.yaml)")

        validate_resources(path, record, report)
        if record.get('resources') and record.get('status_id') not in (None, 'collected'):
            report.warning(path, f"has files but status '{record['status_id']}'")
        elif record.get('status_id') == 'collected' and not record.get('resources'):
            report.warning(path, "status 'collected' but no files")

    for record_id, paths in paths_by_id.items():
        if len(paths) > 1:
            others = ', '.join(str(p.relative_to(PROJECT_ROOT)) for p in paths[1:])
            report.error(paths[0], f"duplicate id '{record_id}', also in {others}")


def load_storage_paths(data_dir: Path) -> Optional[Set[str]]:
    """Paths under PUBLIC_PREFIX from all storage listings, or None if there are none."""
    sys.path.insert(0, str(PROJECT_ROOT))
    import site_export
    import site_export_v2
    if (data_dir / 'filelists').is_dir():
        try:
            listings = site_export.load_listings(data_dir / 'filelists')
            return {r['path'] for listing in listings for r in listing['rows']}
        except FileNotFoundError:
            pass
    exported = data_dir / 'datasets' / site_export_v2.FILES_NAME
    if exported.is_file():
        return {f['path'] for f in site_export_v2.read_files(exported) if f['listed']}
    return None


def validate_storage_links(records: Dict[Path, Dict], known_paths: Set[str], report: Report) -> None:
    for path, record in records.items():
        for resource in record.get('resources') or []:
            if not isinstance(resource, dict) or resource.get('type') == 'folder':
                continue
            for url in [resource.get('url', ''), *(resource.get('mirrors') or [])]:
                if url.startswith(PUBLIC_PREFIX) and url[len(PUBLIC_PREFIX):] not in known_paths:
                    report.warning(path, f'not found in storage listings: {url}')


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Validate the YAML database')
    parser.add_argument('--skip-storage', action='store_true',
                        help='Do not check resource URLs against the storage listings')
    parser.add_argument('--max-warnings', type=int, default=20,
                        help='Number of warnings to print (default: 20, all errors are always printed)')
    args = parser.parse_args(argv)

    data_dir = PROJECT_ROOT / 'data'
    report = Report()

    print('Loading data...')
    collections = load_entities(data_dir / 'collections', '*.yaml', report)
    records = load_entities(data_dir / 'records', '*/*.yaml', report)
    for stray in sorted((data_dir / 'records').glob('*.yaml')):
        report.error(stray, 'records must be stored in data/records/<collection>/')
    metadata = load_metadata(data_dir / 'metadata', report)
    print(f'  Collections: {len(collections)}, records: {len(records)}')

    collections_by_slug = {c['slug']: c for c in collections.values() if c.get('slug')}
    records_by_slug: Dict[str, Dict[str, Path]] = defaultdict(dict)
    for path, record in records.items():
        if record.get('id'):
            records_by_slug[path.parent.name][record['id']] = path

    validate_collections(collections, records_by_slug, records, report)
    validate_records(records, collections_by_slug, metadata, report)

    known_paths = None if args.skip_storage else load_storage_paths(data_dir)
    if known_paths is None:
        print('  Storage check: skipped (no storage listings)')
    else:
        print(f'  Storage check: {len(known_paths)} files in listings')
        validate_storage_links(records, known_paths, report)

    if report.errors:
        print(f'\nErrors ({len(report.errors)}):')
        for error in report.errors:
            print(f'  - {error}')
    if report.warnings:
        print(f'\nWarnings ({len(report.warnings)}):')
        for warning in report.warnings[:args.max_warnings]:
            print(f'  - {warning}')
        if len(report.warnings) > args.max_warnings:
            print(f'  ... and {len(report.warnings) - args.max_warnings} more')

    if report.errors:
        print(f'\n✗ Validation failed: {len(report.errors)} errors, {len(report.warnings)} warnings')
        return 1
    print(f'\n✓ Validation passed: {len(report.warnings)} warnings')
    return 0


if __name__ == '__main__':
    sys.exit(main())
