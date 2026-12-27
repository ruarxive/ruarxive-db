#!/usr/bin/env python3
"""
Collect file metadata from the public storage listing https://cdn.ruarxive.org/public/ (nginx autoindex).

Writes data/filelists/cdn_YYYYMMDD_HHMMSS.jsonl.zst: one JSON object per file with
path (relative to the public prefix), size (bytes) and modified (UTC, ISO 8601).

The autoindex rounds sizes above 9999 bytes (3M, 36M, 3G), so exact sizes are reused from the
previous listings in data/filelists/ when the path, the rounded size and the date agree, and are
requested with HEAD otherwise. A top-level folder with any failed request is left out entirely,
so that site_export.py keeps using an older complete listing for it.

The storage server generates listings on the fly and very large folders time out (HTTP 504), so
timeouts are not retried, and the crawl stops when the server stops answering; the folders
completed so far are still written.

When the server redirects a request outside the public prefix (its bot protection sends clients to
/challenge), the crawl stops with exit code 1 and writes nothing: the challenge page would otherwise
pass for an empty folder, and its length for the size of a file.

Requires: requests, zstandard.
"""

import argparse
import json
import logging
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

import requests
import zstandard as zstd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
import site_export  # noqa: E402

BASE_URL = 'https://cdn.ruarxive.org/public/'

# Digitised document libraries (PDF/DjVu scans with covers) and technical folders are not web or
# data archives and are not counted on the website.
EXCLUDED_DIRS = {
    'neb', 'neb2026', 'neb_vestnik', 'fessl', 'msu', 'msses', 'istmat', 'saved_istmat', 'alk', 'arcg',
    'cagg', 'library6', 'minfin', 'minfin_2025', 'ngonb', 'ph', 'samples', 'spb_files', 'vestnik',
    '__pycache__', '_lintmp', '_packages',
    # apibackuper/domgosrp/storage/files/ is too large to list: the request ends with HTTP 504
    # and slows the whole server down.
    'apibackuper',
}

# nginx autoindex: <a href="name">name</a>   22-Oct-2012 08:33      3M
ENTRY = re.compile(r'<a href="([^"]+)">.*?</a>\s+(\d{2}-\w{3}-\d{4} \d{2}:\d{2})\s+(\S+)')
# The listing shows the server's local time.
LISTING_TZ = timezone(timedelta(hours=3))

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

_local = threading.local()
_cancelled = threading.Event()


class AccessBlocked(Exception):
    """The server redirected a request outside BASE_URL, e.g. to its bot protection page."""


def check_not_redirected(response: requests.Response) -> None:
    if not response.url.startswith(BASE_URL):
        requested = response.history[0].url if response.history else response.url
        raise AccessBlocked(f'{requested} redirected to {response.url}')


def session() -> requests.Session:
    if not hasattr(_local, 'session'):
        _local.session = requests.Session()
        _local.session.headers['User-Agent'] = 'ruarxive-db collect_cdn.py'
    return _local.session


def request(method: str, url: str, retries: int = 3, timeout: int = 90) -> requests.Response:
    for attempt in range(retries):
        if _cancelled.is_set():
            raise RuntimeError('cancelled')
        try:
            response = session().request(method, url, timeout=timeout)
            check_not_redirected(response)
            if response.status_code == 200:
                return response
            error = f'HTTP {response.status_code}'
            retryable = response.status_code in (429, 500, 502, 503)
        except requests.Timeout:
            error, retryable = 'timeout', False
        except requests.RequestException as e:
            error, retryable = str(e), True
        if not retryable:
            break
        if attempt < retries - 1:
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f'{method} {url}: {error}')


def run_all(pool: ThreadPoolExecutor, fn, items: List) -> List:
    """pool.map that cancels the remaining requests on the first failure."""
    futures = [pool.submit(fn, item) for item in items]
    try:
        return [f.result() for f in futures]
    except Exception:
        _cancelled.set()
        for f in futures:
            f.cancel()
        wait(futures)
        _cancelled.clear()
        raise


def server_available() -> bool:
    try:
        response = session().get(BASE_URL, timeout=60)
        check_not_redirected(response)
        return response.status_code == 200
    except requests.RequestException:
        return False


def autoindex_size(size: int) -> str:
    """Size as nginx autoindex shows it with autoindex_exact_size off."""
    for unit, scale in (('G', 1 << 30), ('M', 1 << 20)):
        if size >= scale:
            return f'{size // scale + (size % scale >= scale // 2)}{unit}'
    if size > 9999:
        return f'{size // 1024 + (size % 1024 >= 512)}K'
    return str(size)


def list_dir(rel_url: str) -> Tuple[List[str], List[Dict]]:
    """Subfolders (URL-encoded, relative to BASE_URL) and files of one folder."""
    html = request('GET', BASE_URL + rel_url).text
    if '<a href="../">' not in html:
        # nginx serves index.html of a folder instead of its listing.
        logger.warning(f'{BASE_URL + rel_url}: not a folder listing, its files are not collected')
    dirs, files = [], []
    for href, stamp, size in ENTRY.findall(html):
        if href == '../' or '/' in href.rstrip('/') or href.startswith(('?', '#')):
            continue
        if href.endswith('/'):
            dirs.append(rel_url + href)
            continue
        modified = datetime.strptime(stamp, '%d-%b-%Y %H:%M').replace(tzinfo=LISTING_TZ).astimezone(timezone.utc)
        files.append({'url': rel_url + href, 'path': unquote(rel_url + href), 'shown_size': size, 'modified': modified})
    return dirs, files


def load_known_sizes(filelists_dir: Path) -> Dict[str, Tuple[int, str]]:
    """path -> (bytes, date) from the newest listing that has the path."""
    known = {}
    try:
        listings = site_export.load_listings(filelists_dir)
    except FileNotFoundError:
        return known
    for listing in listings:
        for r in listing['rows']:
            known.setdefault(r['dir'] + r['filename'], (r['bytes'], r['date']))
    return known


def resolve_size(item: Dict, known: Dict[str, Tuple[int, str]]) -> Tuple[int, datetime, str]:
    """Exact size and modification time of a file, and where the size came from."""
    shown = item['shown_size']
    if shown.isdigit():
        return int(shown), item['modified'], 'listing'
    old = known.get(item['path'])
    if old and autoindex_size(old[0]) == shown:
        old_date = datetime.strptime(old[1], '%Y-%m-%d').date()
        if abs((item['modified'].date() - old_date).days) <= 1:
            return old[0], item['modified'], 'previous'
    response = request('HEAD', BASE_URL + item['url'])
    modified = item['modified']
    if response.headers.get('Last-Modified'):
        modified = parsedate_to_datetime(response.headers['Last-Modified']).astimezone(timezone.utc)
    return int(response.headers['Content-Length']), modified, 'head'


def crawl_top(top: str, pool: ThreadPoolExecutor, known: Dict) -> Tuple[List[Dict], Counter, Optional[str]]:
    files, frontier, folders = [], [top + '/'], 0
    try:
        while frontier:
            next_frontier = []
            for dirs, dir_files in run_all(pool, list_dir, frontier):
                next_frontier.extend(dirs)
                files.extend(dir_files)
            folders += len(frontier)
            frontier = next_frontier
        logger.info(f'{top}: {folders} folders, {len(files)} files, resolving sizes...')
        resolved = run_all(pool, lambda item: resolve_size(item, known), files)
    except RuntimeError as e:
        return [], Counter(), str(e)

    sources = Counter()
    rows = []
    for item, (size, modified, source) in zip(files, resolved):
        sources[source] += 1
        rows.append({
            'path': item['path'],
            'size': size,
            'modified': modified.strftime('%Y-%m-%dT%H:%M:%SZ'),
        })
    return rows, sources, None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Collect file metadata from the cdn.ruarxive.org listing')
    parser.add_argument('--dirs', nargs='+', help='Only these top-level folders (default: all except excluded)')
    parser.add_argument('--workers', type=int, default=4, help='Parallel requests (default: 4)')
    parser.add_argument('--output-dir', default='data/filelists', help='Output directory (default: data/filelists)')
    args = parser.parse_args(argv)
    try:
        return collect(args)
    except AccessBlocked as e:
        logger.error(f'Access blocked, no file list written: {e}')
        return 1


def collect(args: argparse.Namespace) -> int:
    filelists_dir = PROJECT_ROOT / 'data' / 'filelists'
    output_dir = PROJECT_ROOT / args.output_dir
    started = datetime.now()

    root_dirs, _ = list_dir('')
    tops = sorted(unquote(d).rstrip('/') for d in root_dirs)
    skipped = [t for t in tops if t in EXCLUDED_DIRS]
    tops = [t for t in tops if t not in EXCLUDED_DIRS and (not args.dirs or t in args.dirs)]
    logger.info(f'Top-level folders: {len(tops)} to scan, {len(skipped)} excluded ({", ".join(skipped)})')

    known = load_known_sizes(filelists_dir)
    logger.info(f'Known exact sizes from previous listings: {len(known)}')

    all_rows, failed, totals, aborted = [], {}, Counter(), []
    with ThreadPoolExecutor(args.workers) as pool:
        for i, top in enumerate(tops):
            rows, sources, error = crawl_top(top, pool, known)
            if error:
                failed[top] = error
                logger.error(f'{top}: left out, {error}')
                time.sleep(60)
                if not server_available():
                    aborted = tops[i + 1:]
                    logger.error(f'Server is not answering, stopping; not scanned: {", ".join(aborted)}')
                    break
                continue
            totals.update(sources)
            all_rows.extend(rows)
            size = sum(r['size'] for r in rows)
            logger.info(f'{top}: {len(rows)} files, {size / 1e12:.3f} TB ({dict(sources)})')

    if not all_rows:
        logger.error('No files collected, no file list written')
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"cdn_{started.strftime('%Y%m%d_%H%M%S')}.jsonl.zst"
    with open(output_path, 'wb') as f, zstd.ZstdCompressor(level=10).stream_writer(f) as writer:
        for row in sorted(all_rows, key=lambda r: r['path']):
            writer.write((json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8'))

    logger.info(f'Sizes: {dict(totals)}')
    logger.info(f'Written {len(all_rows)} files to {output_path}')
    if failed or aborted:
        logger.error(f'Left out after errors: {", ".join(sorted(failed))}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
