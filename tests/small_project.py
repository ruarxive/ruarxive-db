import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path

import yaml
import zstandard as zstd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import site_export

CDN = 'https://cdn.ruarxive.org/public/'
B2 = 'https://f001.backblazeb2.com/file/IKPUBLIC/'
CRAWL = 'webcollect2017/gov/example.org-2017-04-03-0a1b2c3d/'
HEADER = ','.join(site_export.REGISTRY_COLUMNS)


def snapshot_line(path, size, modified='2017-04-03T10:00:00'):
    return json.dumps({
        'path': site_export.STORAGE_PREFIX + path, 'filename': path.rsplit('/', 1)[-1],
        'size': size, 'modified': modified,
    }) + '\n'


def registry_line(path, size, collection='gov2020', domain='', modified='2020-05-01 10:00:00'):
    return f"1,{collection},{domain},{path.rsplit('/', 1)[-1]},{size},{modified},{CDN}{path}\n"


class SmallProject(unittest.TestCase):
    """A project with a few collections, records and file lists, and its export."""

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = self.root / 'data' / 'datasets' / 'site'

        self.write('data/collections/gov.yaml', {
            'id': 'gov', 'slug': 'gov', 'name': 'Government', 'storage_paths': ['webcollect2017/gov/'],
        })
        self.write('data/collections/portals.yaml', {
            'id': 'portals', 'slug': 'portals', 'name': 'Portals', 'storage_paths': ['dataportals/'],
        })
        self.record('gov', 'example-org', [
            {'url': f'{CDN}{CRAWL}example.org-00000.warc.gz', 'size': 5000},
            {'url': f'{CDN}{CRAWL}', 'type': 'folder'},
        ])
        self.record('gov', 'only-in-catalog', [{
            'url': f'{B2}webcollect2022/news/news.example/news.example.warc.gz', 'size': 700,
            'mirrors': [f'{CDN}webcollect2022/news/news.example/news.example.warc.gz'],
        }])
        self.write('data/reference/dirlist.txt', 'webcollect2017\nnever-listed\n')
        self.write('data/filelists/files_20260101_000000.jsonl', ''.join([
            snapshot_line(CRAWL + 'example.org-00000.warc.gz', 5000),
            snapshot_line(CRAWL + 'example.org-00000.warc.gz', 5000),
            snapshot_line(CRAWL + 'example.org.cdx', 40),
            snapshot_line(CRAWL + 'delay', 4),
            snapshot_line('webcollect2017/gov/other.org/Отчёт 50%?.pdf', 300),
            snapshot_line('dataportals/data.example/2022-01-01/data.zip', 900),
        ]))
        registry = HEADER + '\n' + ''.join([
            registry_line('webcollect2020/gov2020/new.example/new.example.warc.gz', 2000, domain='new.example'),
            registry_line('webcollect2020/gov2020/new.example/new.example.warc.gz', 2000, domain='new.example'),
            registry_line('webcollect2020/gov2020/new.example/temp', 5, domain='new.example'),
            registry_line('webcollect2020/gov2020/new.example/cdn.example.com', 7, domain='new.example'),
            registry_line('webcollect2020/gov2020/new.example/delay', 4, domain='new.example'),
            registry_line('webcollect2017/gov/outdated.example/outdated.example.warc.gz', 1),
        ])
        path = self.root / 'data/filelists/allarchives_20231212.csv.zst'
        path.write_bytes(zstd.ZstdCompressor().compress(registry.encode('utf-8')))
        site_export.build(self.root, self.site)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else yaml.safe_dump(content), encoding='utf-8')

    def record(self, slug, record_id, resources):
        self.write(f'data/records/{slug}/{record_id}.yaml', {
            'id': record_id, 'name': record_id, 'collection': {'id': slug, 'slug': slug},
            'date': '2022-03-04', 'resources': resources,
        })
