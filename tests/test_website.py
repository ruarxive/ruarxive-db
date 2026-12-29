import json
import sys
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'website'))

import build as website
import site_export_v2 as v2
from small_project import B2, CDN, CRAWL, SmallProject


class NamesTest(unittest.TestCase):
    def test_site_name(self):
        cases = {
            'www.Example.org': 'example.org',
            'old.example.org.warc.gz': 'old.example.org',
            'trust.ru_04012015': 'trust.ru',
            'xn--b1aew.xn--p1ai': 'мвд.рф',
            '28.fskn.gov.ru\ufeff': '28.fskn.gov.ru',
            'xn--broken-.ru': 'xn--broken-.ru',
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(v2.site_name(name), expected)

    def test_site_slug(self):
        cases = {
            'example.org': 'example.org', 'мвд.рф': 'xn--b1aew.xn--p1ai', '.hidden': 'hidden', 'a b:c': 'a-b-c',
            '.---.--': 'site',
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(website.site_slug(name), expected)


class FormatTest(unittest.TestCase):
    def test_size(self):
        cases = {None: 'неизвестен', 0: '0 байт', 999: '999 байт', 1500: '1,5 КБ', 999_960: '1,0 МБ',
                 186_234_035_346: '186 ГБ', 14_689_875_804_170: '14,69 ТБ'}
        for size, expected in cases.items():
            with self.subTest(size=size):
                self.assertEqual(website.format_size(size).replace('\u00a0', ' '), expected)

    def test_plural(self):
        words = [website.plural(n, 'запись', 'записи', 'записей').split('\u00a0')[1] for n in (1, 2, 5, 11, 12, 21, 111)]
        self.assertEqual(words, ['запись', 'записи', 'записей', 'записей', 'записей', 'запись', 'записей'])

    def test_date(self):
        self.assertEqual(website.format_date('2022-03-04T05:27:00').replace('\u00a0', ' '), '4 марта 2022')
        self.assertEqual(website.format_date(None), '')


class BuildTest(SmallProject):
    def setUp(self):
        super().setUp()
        for name, _ in website.DOWNLOADS:
            path = self.root / 'data' / 'datasets' / name
            if not path.exists():
                path.write_bytes(b'')
        self.out = self.root / 'build'

    def build(self, base_url=website.BASE_URL):
        return website.build(self.root, self.out, base_url)

    def page(self, path):
        return (self.out / path / 'index.html').read_text(encoding='utf-8')

    def test_pages(self):
        self.build()
        for path in ('', 'collections', 'collections/gov', 'records/example-org', 'records/only-in-catalog',
                     'sites/example.org', 'sites/news.example', 'sites/data.example', 'data', 'help'):
            with self.subTest(path=path):
                self.assertIn('</html>', self.page(path))
        self.assertTrue((self.out / '404.html').is_file())

    def test_record_links_files_and_not_folders(self):
        self.record('gov', 'only-folder', [{'url': f'{CDN}{CRAWL}unknown/', 'type': 'folder'}])
        self.build()
        page = self.page('records/example-org')
        self.assertIn(f'href="{CDN}{CRAWL}example.org-00000.warc.gz"', page)
        self.assertNotIn(f'href="{CDN}{CRAWL}"', page)
        self.assertIn('список файлов неизвестен', self.page('records/only-folder'))

    def test_every_record_with_files_has_commands(self):
        self.record('gov', 'only-folder', [{'url': f'{CDN}{CRAWL}unknown/', 'type': 'folder'}])
        self.build()
        addresses = {
            'example-org': f'{CDN}{CRAWL}example.org-00000.warc.gz',
            'only-in-catalog': f'{B2}webcollect2022/news/news.example/news.example.warc.gz',
        }
        for record, address in addresses.items():
            with self.subTest(record=record):
                page = self.page(f'records/{record}')
                self.assertIn(f'curl -LO {address}<', page)
                self.assertIn(f'maruvan project new {address} --name {record} -o {record}.yaml\n'
                              f'maruvan run {record}.yaml<', page)
        self.assertNotIn('maruvan', self.page('records/only-folder'))

    def test_instructions_for_the_download(self):
        def download(*names):
            return website.instructions([
                {'path': f'a/{name}', 'url': f'{CDN}a/{quote(name)}', 'mirrors': [], 'size': 1,
                 'kind': 'archive' if name.endswith('.zip') else 'warc'} for name in names])['download']

        for name, is_warc in {'a.warc.gz': True, 'a.warc': True, 'a.warc.xz': False, 'a.zip': False}.items():
            with self.subTest(name=name):
                self.assertIs(download(name)['is_warc'], is_warc)
        self.assertEqual(download('мвд.рф.warc')['curl'], f"curl -L -o 'мвд.рф.warc' {CDN}a/{quote('мвд.рф.warc')}")
        self.assertFalse(download('a.warc')['has_more'])
        self.assertTrue(download('a.warc', 'b.warc')['has_more'])
        self.assertIsNone(website.instructions([])['download'])

    def test_files_without_a_record_have_a_page(self):
        self.build()
        self.assertIn('webcollect2020/gov2020/', self.page('sites/new.example'))
        self.assertIn('%D0%9E%D1%82%D1%87%D1%91%D1%82%2050%25%3F.pdf', self.page('sites/other.org'))
        self.assertIn('/sites/other.org/', self.page('collections/gov'))

    def test_folders_have_permanent_addresses(self):
        self.build()
        page = self.page('folders/webcollect2020/gov2020')
        self.assertIn('new.example.warc.gz', page)
        self.assertIn('/folders/webcollect2020/gov2020/', self.page('collections'))
        self.assertIn('url=/collections/gov/', self.page('folders/webcollect2017/gov'))
        sitemap = (self.out / 'sitemap.xml').read_text()
        self.assertIn('/folders/webcollect2020/gov2020/', sitemap)
        self.assertNotIn('/folders/webcollect2017/gov/', sitemap)

        self.write('data/collections/gov2020.yaml', {
            'id': 'gov2020', 'slug': 'gov2020', 'name': 'Government 2020', 'storage_paths': ['webcollect2020/gov2020/'],
        })
        self.build()
        self.assertIn('url=/collections/gov2020/', self.page('folders/webcollect2020/gov2020'))

        self.record('gov2020', 'new-example', [{'url': f'{CDN}webcollect2020/gov2020/new.example/new.example.warc.gz'}])
        self.build()
        self.assertIn('url=/records/new-example/', self.page('folders/webcollect2020/gov2020'))

    def test_copy_in_the_storage_is_not_one_more_file(self):
        copy = 'webcollect2017/gov/other.org/Отчёт 50%?.pdf'
        self.record('gov', 'with-a-copy', [{
            'url': f'{CDN}webcollect2020/gov2020/new.example/new.example.warc.gz',
            'mirrors': [f'{CDN}webcollect2017/gov/other.org/Отчёт 50%?.pdf'],
        }])
        self.build()
        files = json.loads((self.out / 'api/v1/records/with-a-copy.json').read_text())['files']
        self.assertTrue(files)
        self.assertNotIn(copy, [f['path'] for f in files])
        self.assertEqual([len(f['mirrors']) for f in files if f['kind'] == 'warc'], [1])
        self.assertEqual(self.page('records/with-a-copy').count('class="copy"'), 1)

    def test_text_from_the_catalog_is_escaped(self):
        self.write('data/records/gov/script.yaml', {
            'id': 'script', 'name': '<script>alert(1)</script>', 'url': 'javascript:alert(1)',
            'collection': {'id': 'gov', 'slug': 'gov'},
        })
        self.build()
        page = self.page('records/script')
        self.assertNotIn('<script>', page)
        self.assertNotIn('javascript:', page)

    def test_records_changed_after_the_export(self):
        (self.root / 'data/records/gov/example-org.yaml').unlink()
        self.build()
        self.assertFalse((self.out / 'records/example-org').exists())
        self.assertIn('example.org-00000.warc.gz', self.page('sites/example.org'))

    def test_number_of_sites_equals_the_export(self):
        summary = json.loads((self.site / 'v2' / 'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(len(self.build().sites), summary['totals']['sites'])

    def test_search_index(self):
        self.build()
        index = json.loads((self.out / 'search.json').read_text(encoding='utf-8'))
        rows = {(row[0], row[2]): row for row in index['rows']}
        self.assertEqual(rows['new.example', ''][4:7], [index['collections'].index(['', 'webcollect2020/gov2020/']),
                                                        '2020-05-01', 2004])
        self.assertIn(('example.org', 'example-org'), rows)

    def test_api(self):
        self.build()
        record = json.loads((self.out / 'api/v1/records/only-in-catalog.json').read_text(encoding='utf-8'))
        self.assertEqual([(f['url'], f['size']) for f in record['files']],
                         [(f'{B2}webcollect2022/news/news.example/news.example.warc.gz', 700)])
        collection = json.loads((self.out / 'api/v1/collections/gov.json').read_text(encoding='utf-8'))
        self.assertEqual([r['id'] for r in collection['records']], ['example-org', 'only-in-catalog'])

    def test_website_in_a_subfolder(self):
        self.build('https://example.net/db/')
        self.assertIn('href="/db/collections/"', self.page(''))
        self.assertIn('https://example.net/db/records/example-org/', (self.out / 'sitemap.xml').read_text())

    def test_broken_links_are_found(self):
        self.build()
        (self.out / 'records/example-org/index.html').unlink()
        self.assertTrue(any('/records/example-org/' in link for link in website.broken_links(self.out)))

    def test_foreign_folder_is_not_replaced(self):
        self.write('build/notes.txt', 'mine')
        with self.assertRaises(ValueError):
            self.build()
        self.assertTrue((self.out / 'notes.txt').is_file())
        (self.out / 'notes.txt').unlink()
        self.build()
        self.build()


if __name__ == '__main__':
    unittest.main()
