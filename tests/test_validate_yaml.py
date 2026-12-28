import logging
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import builder
import update_collections_from_records as collections_script
import validate_yaml

CDN = 'https://cdn.ruarxive.org/public/'
B2 = 'https://f001.backblazeb2.com/file/IKPUBLIC/'
RECORD_PATH = validate_yaml.PROJECT_ROOT / 'data' / 'records' / 'gov' / 'example-org.yaml'


def file(url, **fields):
    return {'name': url.rstrip('/').rsplit('/', 1)[-1], 'url': url, **fields}


class ValidateResourcesTest(unittest.TestCase):
    def check(self, *resources):
        report = validate_yaml.Report()
        validate_yaml.validate_resources(RECORD_PATH, {'resources': list(resources)}, report)
        return report

    def test_file_with_a_mirror(self):
        path = 'webcollect2017/gov/example.org/example.org.warc.gz'
        report = self.check(file(CDN + path, mirrors=[B2 + path]))
        self.assertEqual((report.errors, report.warnings), ([], []))

    def test_link_to_a_folder_is_an_error(self):
        report = self.check(file(CDN + 'webcollect2017/gov/example.org/', type='storage'))
        self.assertEqual(len(report.errors), 1)
        self.assertIn('links to a folder', report.errors[0])

    def test_folder_with_unknown_files_is_a_warning(self):
        report = self.check(file(CDN + 'webcollect2017/gov/example.org/', type='folder'))
        self.assertEqual((len(report.errors), len(report.warnings)), (0, 1))

    def test_copy_listed_as_a_resource_of_its_own(self):
        path = 'webcollect2017/gov/example.org/example.org.warc.gz'
        report = self.check(file(CDN + path), file(B2 + path))
        self.assertEqual(len(report.errors), 1)
        self.assertIn('must be mirrors', report.errors[0])

    def test_mirrors_must_be_a_list_of_urls(self):
        url = CDN + 'webcollect2017/gov/example.org/example.org.warc.gz'
        self.assertEqual(len(self.check(file(url, mirrors=url)).errors), 1)
        self.assertEqual(len(self.check(file(url, mirrors=['example.org.warc.gz'])).errors), 1)


class ValidateCollectionsTest(unittest.TestCase):
    def check(self, **collections):
        data_dir = validate_yaml.PROJECT_ROOT / 'data'
        records, by_slug, files = {}, {}, {}
        for slug, fields in collections.items():
            path = data_dir / 'records' / slug / f'{slug}-1.yaml'
            records[path] = {'id': path.stem, 'resources': [file(f'{CDN}webcollect2017/{slug}/a/a.warc.gz')]}
            by_slug[slug] = {path.stem: path}
            files[data_dir / 'collections' / f'{slug}.yaml'] = {
                'id': slug, 'slug': slug, 'name': slug, 'num_records': 1, 'records': [{'id': path.stem}],
                'storage_paths': [f'webcollect2017/{slug}/'], **fields,
            }
        report = validate_yaml.Report()
        validate_yaml.validate_collections(files, by_slug, records, report)
        return report.errors

    def test_valid(self):
        self.assertEqual(self.check(gov={}, banks={}), [])

    def test_name_used_twice(self):
        errors = self.check(gov={'name': 'Сайты'}, banks={'name': 'Сайты'})
        self.assertEqual(len(errors), 1)
        self.assertIn('is also used by gov.yaml', errors[0])

    def test_storage_paths_out_of_sync(self):
        errors = self.check(gov={'storage_paths': ['webcollect/gov/']})
        self.assertEqual(len(errors), 1)
        self.assertIn('storage_paths must be', errors[0])


class StoragePathsTest(unittest.TestCase):
    def test_folders_of_files_and_mirrors(self):
        records = [
            {'resources': [file(CDN + 'webcollect2017/gov/a.ru-2017-04-04-e1b8b370/wpull.db')]},
            {'resources': [file(B2 + 'webcollect2022/gov/b.ru/b.ru.warc.gz')]},
            {'resources': [file(CDN + 'mirrors/c.ru.7z'), file('https://example.org/x.zip')]},
            {'resources': [file(CDN + 'dataportals/data.gov.ru/2022-02-02/d.zip')]},
            {},
        ]
        self.assertEqual(collections_script.storage_paths(records),
                         ['dataportals/', 'mirrors/', 'webcollect2017/gov/', 'webcollect2022/gov/'])

    def test_update_writes_storage_paths_before_num_records(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'gov.yaml'
            path.write_text('id: gov\nnum_records: 0\nrecords: []\nfiles: {}\n', encoding='utf-8')
            collections_script.update_collection(path, [{'id': 'a'}], ['webcollect/gov/'])
            data = yaml.safe_load(path.read_text(encoding='utf-8'))
        self.assertEqual(list(data), ['id', 'storage_paths', 'num_records', 'records', 'files'])
        self.assertEqual((data['storage_paths'], data['num_records']), (['webcollect/gov/'], 1))


class NormalizeTest(unittest.TestCase):
    def test_mirrors_and_storage_paths_reach_the_datasets(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        _, resources = builder.normalize_records([{'id': 'a', 'resources': [file(CDN + 'x.zip', mirrors=[B2 + 'x.zip'])]}])
        self.assertEqual(resources[0]['mirrors'], [B2 + 'x.zip'])
        self.assertEqual(builder.normalize_collections([{'storage_paths': ['mirrors/']}])[0]['storage_paths'], ['mirrors/'])


if __name__ == '__main__':
    unittest.main()
