import json
import sys
import tempfile
import unittest
from pathlib import Path

import zstandard as zstd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import site_export


class ClassifyPathTest(unittest.TestCase):
    def test_file_in_top_folder(self):
        self.assertEqual(
            site_export.classify_path('mirrors/navalny.ru.7z'),
            {'top': 'mirrors', 'collection': 'mirrors', 'domain': 'navalny.ru'},
        )

    def test_file_in_collection_folder(self):
        self.assertEqual(
            site_export.classify_path('webcollect2017/prok/domains.txt'),
            {'top': 'webcollect2017', 'collection': 'prok', 'domain': 'domains'},
        )

    def test_crawl_folder_suffix_is_stripped(self):
        self.assertEqual(
            site_export.classify_path('webcollect2017/pfr/pfrf.ru-2017-05-13-7795cadf/pfrf.ru.warc.gz'),
            {'top': 'webcollect2017', 'collection': 'pfr', 'domain': 'pfrf.ru'},
        )

    def test_portal_is_the_resource_of_a_dated_folder(self):
        self.assertEqual(
            site_export.classify_path('dataportals/data.kzn.ru/2022-04-14/data.zip'),
            {'top': 'dataportals', 'collection': 'data.kzn.ru', 'domain': 'data.kzn.ru'},
        )

    def test_resource_dirs(self):
        for path, domain in (
            ('webcollect2024/bigenc/wa/bigenc.ru/bigenc.ru.warc.gz', 'bigenc.ru'),
            ('webcollect2024/bigenc/filedumps/bigenc/storage/files.zip', 'bigenc.ru'),
            ('webcollect2024/bigenc/filedumps/old.bigenc/storage/files.zip', 'old.bigenc.ru'),
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    site_export.classify_path(path),
                    {'top': 'webcollect2024', 'collection': 'bigenc', 'domain': domain},
                )


class FormatKeyTest(unittest.TestCase):
    def test_groups(self):
        cases = {
            'site.warc.gz': 'warc',
            'site-meta.warc.zst': 'warc',
            'site.warc.xz': 'warc',
            'wpull.db': 'db',
            'data.parquet': 'db',
            'site.cdx': 'index',
            'site.7z': 'packed',
            'crawl.log.gz': 'log',
            'crawl.log.xz': 'log',
            'site.cdx.xz': 'index',
            'readme.txt': 'other',
        }
        for filename, key in cases.items():
            with self.subTest(filename=filename):
                self.assertEqual(site_export.format_key(filename), key)


class IsFolderTest(unittest.TestCase):
    def test_folders(self):
        for path, size in (('a/b/site/temp', 5), ('a/b/site/dupes_db', 4), ('a/b/site/.DAV', 3), ('a/b/site/vk.com', 876)):
            with self.subTest(path=path):
                self.assertTrue(site_export.is_folder(path, size))

    def test_small_files(self):
        for path, size in (
            ('a/b/site/delay', 4), ('a/b/site/custom_hooks.py', 0), ('a/b/site/site.warc.gz-wpullinc', 41),
            ('a/b/site/index.html\uf03fpage=1', 444), ('a/b/site/site.cdx', 20), ('a/b/site/dump', 5_000_000),
        ):
            with self.subTest(path=path):
                self.assertFalse(site_export.is_folder(path, size))


class LoadListingsTest(unittest.TestCase):
    def test_plain_and_compressed_copies_are_read_once(self):
        line = json.dumps({
            'path': site_export.STORAGE_PREFIX + 'mirrors/a.7z', 'filename': 'a.7z', 'size': 1,
            'modified': '2020-01-01T00:00:00',
        }) + '\n'
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('files_20260101_000000.jsonl', 'files_20260201_000000.jsonl', 'files_20260201_000000.csv'):
                (Path(tmp) / name).write_text(line, encoding='utf-8')
            (Path(tmp) / 'files_20260101_000000.jsonl.zst').write_bytes(zstd.ZstdCompressor().compress(line.encode()))
            (Path(tmp) / 'notes.txt').write_text('', encoding='utf-8')
            with self.assertLogs(site_export.logger, 'WARNING') as logs:
                listings = site_export.load_listings(Path(tmp))
        self.assertEqual(
            [(s['file'], len(s['rows'])) for s in listings],
            [('files_20260201_000000.jsonl', 1), ('files_20260101_000000.jsonl.zst', 1)],
        )
        self.assertEqual(len(logs.output), 1)
        self.assertIn('notes.txt', logs.output[0])


class CommonDirTest(unittest.TestCase):
    def test_common_dir(self):
        self.assertEqual(site_export.common_dir('a/b/c/', 'a/b/d/'), 'a/b/')
        self.assertEqual(site_export.common_dir('a/bc/', 'a/bd/'), 'a/')
        self.assertEqual(site_export.common_dir('a/', 'b/'), '')


if __name__ == '__main__':
    unittest.main()
