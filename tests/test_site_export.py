import sys
import unittest
from pathlib import Path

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
            'wpull.db': 'db',
            'data.parquet': 'db',
            'site.cdx': 'index',
            'site.7z': 'packed',
            'crawl.log.gz': 'log',
            'readme.txt': 'other',
        }
        for filename, key in cases.items():
            with self.subTest(filename=filename):
                self.assertEqual(site_export.format_key(filename), key)


class CommonDirTest(unittest.TestCase):
    def test_common_dir(self):
        self.assertEqual(site_export.common_dir('a/b/c/', 'a/b/d/'), 'a/b/')
        self.assertEqual(site_export.common_dir('a/bc/', 'a/bd/'), 'a/')
        self.assertEqual(site_export.common_dir('a/', 'b/'), '')


if __name__ == '__main__':
    unittest.main()
