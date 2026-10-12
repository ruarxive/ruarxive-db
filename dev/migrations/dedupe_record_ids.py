#!/usr/bin/env python3
"""
Make record IDs globally unique.

Records with the same ID in different collections are separate captures of the same site, so each
of them gets the capture date appended: <id>-<YYYYMMDD>, the convention already used in dataportals.
The date is taken from the "(YYYY-MM-DD)" suffix of the record name, otherwise from `created`.
Record files are renamed and the `records` lists of the collection files are updated in place.
"""

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

NAME_DATE = re.compile(r'\((\d{4})-(\d{2})-(\d{2})\)\s*$')


def load_yaml_file(file_path: Path) -> Dict:
    with open(file_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def capture_date(record: Dict) -> str:
    m = NAME_DATE.search(record.get('name') or '')
    if m:
        return ''.join(m.groups())
    created = str(record.get('created') or '')
    if not re.match(r'^\d{4}-\d{2}-\d{2}', created):
        raise ValueError(f"{record['id']}: no date in name or created")
    return created[:10].replace('-', '')


def plan_renames(records_dir: Path) -> List[Tuple[Path, str, str]]:
    by_id = defaultdict(list)
    for record_file in records_dir.rglob('*.yaml'):
        record = load_yaml_file(record_file)
        by_id[record['id']].append((record_file, record))

    renames = []
    for record_id, entries in by_id.items():
        if len(entries) < 2:
            continue
        for record_file, record in entries:
            renames.append((record_file, record_id, f'{record_id}-{capture_date(record)}'))

    new_ids = [new for _, _, new in renames]
    clashes = {new for new in new_ids if new in by_id or new_ids.count(new) > 1}
    if clashes:
        raise ValueError(f'New IDs are not unique: {sorted(clashes)}')
    return renames


def replace_line(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding='utf-8')
    new_text, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f'{path}: expected one match for {pattern!r}, found {count}')
    path.write_text(new_text, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description='Make record IDs globally unique')
    parser.add_argument('--dry-run', action='store_true', help='Only print the planned renames')
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent.parent
    records_dir = project_root / 'data' / 'records'
    collections_dir = project_root / 'data' / 'collections'

    renames = plan_renames(records_dir)
    for record_file, old_id, new_id in sorted(renames, key=lambda r: (r[1], r[2])):
        collection = record_file.parent.name
        print(f'  {collection}/{old_id} -> {new_id}')
        if args.dry_run:
            continue
        replace_line(record_file, rf'^id: {re.escape(old_id)}$', f'id: {new_id}')
        record_file.rename(record_file.with_name(f'{new_id}.yaml'))
        replace_line(collections_dir / f'{collection}.yaml', rf'^- id: {re.escape(old_id)}$', f'- id: {new_id}')

    print(f"{'Planned' if args.dry_run else 'Renamed'} {len(renames)} records")


if __name__ == '__main__':
    try:
        main()
    except ValueError as e:
        print(f'Error: {e}')
        sys.exit(1)
