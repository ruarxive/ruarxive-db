import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path

import yaml
import zstandard as zstd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import site_export
import site_export_v2 as v2
import validate_yaml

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


class FileKindTest(unittest.TestCase):
    def test_kinds(self):
        cases = {
            CRAWL + 'example.org-00000.warc.gz': 'warc',
            'webcollect/gov/example.org/example.org.warc.xz': 'warc',
            CRAWL + 'example.org-meta.warc.gz': 'log',
            CRAWL + 'wpull.log.xz': 'log',
            'webcollect/gov/example.org/example.org.cdx.xz': 'index',
            CRAWL + 'wpull.db': 'crawl-db',
            CRAWL + 'delay': 'service',
            CRAWL + 'temp/tmp-wpull-warc-abc.log.gz': 'service',
            'datacollect/example.org/delay': 'other',
            'datacollect/example.org/data.csv.gz': 'data',
            'datacollect/example.org/REPORT.PDF': 'document',
            'mirrors/example.org.7z': 'archive',
            'mirrors/example.org.7z.001': 'archive',
        }
        for path, kind in cases.items():
            with self.subTest(path=path):
                self.assertEqual(v2.file_kind(path), kind)


class ExportTest(unittest.TestCase):
    """Builds the export of a small project."""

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

    def load(self, name):
        return json.loads((self.site / name).read_text(encoding='utf-8'))

    def files(self):
        return {f['path']: f for f in v2.read_files(self.root / 'data' / 'datasets' / v2.FILES_NAME)}

    def entries(self):
        return {(r['name'], e['collection']): e for r in self.load('v2/resources.json')['resources'] for e in r['entries']}

    def check(self):
        return site_export.check(self.site) + v2.check(self.site, self.root)

    def test_export_is_valid(self):
        self.assertEqual(self.check(), [])

    def test_repeated_rows_folders_and_outdated_listings_are_not_counted(self):
        self.assertEqual(sorted(self.files()), sorted([
            CRAWL + 'delay',
            CRAWL + 'example.org-00000.warc.gz',
            CRAWL + 'example.org.cdx',
            'dataportals/data.example/2022-01-01/data.zip',
            'webcollect2017/gov/other.org/Отчёт 50%?.pdf',
            'webcollect2020/gov2020/new.example/delay',
            'webcollect2020/gov2020/new.example/new.example.warc.gz',
            'webcollect2022/news/news.example/news.example.warc.gz',
        ]))
        self.assertEqual(self.load('summary.json')['totals']['files'], 7)

    def test_records_and_collections_of_files(self):
        found = {path: (f['collection'], f['record']) for path, f in self.files().items()}
        self.assertEqual(found[CRAWL + 'example.org-00000.warc.gz'], ('gov', 'example-org'))
        self.assertEqual(found[CRAWL + 'example.org.cdx'], ('gov', 'example-org'))
        self.assertEqual(found['webcollect2017/gov/other.org/Отчёт 50%?.pdf'], ('gov', None))
        self.assertEqual(found['dataportals/data.example/2022-01-01/data.zip'], ('portals', None))
        self.assertEqual(
            found['webcollect2020/gov2020/new.example/new.example.warc.gz'], ('webcollect2020/gov2020/', None))

    def test_uncatalogued_collections(self):
        self.assertEqual(self.load('summary.json')['catalog']['uncatalogued'], 1)
        summary = self.load('v2/summary.json')
        self.assertEqual(summary['catalog']['uncatalogued'], 1)
        self.assertEqual([c['id'] for c in summary['collections'] if not c['catalogued']], ['webcollect2020/gov2020/'])

    def test_folder_without_a_listing_is_reported(self):
        self.assertEqual(self.load('v2/summary.json')['unknownDirs'], ['never-listed'])

    def test_links_to_main_files(self):
        entry = self.entries()['example.org', 'gov']
        self.assertEqual(entry['files'], [
            {'path': CRAWL + 'example.org-00000.warc.gz', 'bytes': 5000, 'date': '2017-04-03', 'kind': 'warc'},
        ])
        self.assertEqual((entry['records'], entry['totalFiles'], entry['totalBytes']), (['example-org'], 3, 5044))

    def test_links_are_percent_encoded_and_never_folders(self):
        link = self.entries()['other.org', 'gov']['files'][0]
        self.assertEqual(link['path'], 'webcollect2017/gov/other.org/%D0%9E%D1%82%D1%87%D1%91%D1%82%2050%25%3F.pdf')
        self.assertFalse([f for e in self.entries().values() for f in e['files'] if f['path'].endswith('/')])

    def test_portal_is_the_resource(self):
        self.assertIn(('data.example', 'portals'), self.entries())

    def test_file_known_only_to_the_catalog(self):
        entry = self.entries()['news.example', 'gov']
        path = 'webcollect2022/news/news.example/news.example.warc.gz'
        self.assertEqual(entry['files'], [{
            'path': path, 'bytes': 700, 'date': '2022-03-04', 'kind': 'warc', 'url': B2 + path, 'mirrors': [CDN + path],
        }])
        self.assertIsNone(self.files()[path]['listed'])
        self.assertEqual([s['files'] for s in self.load('v2/summary.json')['sources'] if s['kind'] == 'catalog'], [1])

    def test_check_finds_a_link_to_an_unknown_file(self):
        index = self.load('v2/resources.json')
        index['resources'][0]['entries'][0]['files'][0]['path'] = 'dataportals/data.example/2022-01-01/'
        (self.site / 'v2' / 'resources.json').write_text(json.dumps(index), encoding='utf-8')
        self.assertTrue(any('links are not in' in p for p in self.check()))

    def test_check_finds_a_removed_record(self):
        (self.root / 'data/records/gov/example-org.yaml').unlink()
        self.assertTrue(any('example-org' in p for p in self.check()))

    def test_check_finds_wrong_totals_and_missing_files(self):
        summary = self.load('v2/summary.json')
        summary['collections'].pop()
        (self.site / 'v2' / 'summary.json').write_text(json.dumps(summary), encoding='utf-8')
        self.assertTrue(any('collections.bytes' in p for p in self.check()))
        (self.root / 'data' / 'datasets' / v2.FILES_NAME).unlink()
        self.assertEqual(len(self.check()), 1)

    def test_validator_reads_the_export_without_file_lists(self):
        with_lists = validate_yaml.load_storage_paths(self.root / 'data')
        for path in (self.root / 'data' / 'filelists').iterdir():
            path.unlink()
        without_lists = validate_yaml.load_storage_paths(self.root / 'data')
        self.assertEqual(with_lists - without_lists, {'webcollect2017/gov/outdated.example/outdated.example.warc.gz'})
        self.assertNotIn('webcollect2022/news/news.example/news.example.warc.gz', without_lists)


if __name__ == '__main__':
    unittest.main()
