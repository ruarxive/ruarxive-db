#!/usr/bin/env python3
"""
Stage 5 of the audit of 2026-12-28 (docs/AUDIT-2026-12-28.md): describe the files that have no record.

- collections for the crawl folders that had none, and one record per crawled site and date;
- records for the crawls that lie in the folders of existing collections;
- records for the data sets in datacollect/, OGDHub/, wikicollect/, ftpmirrors/ and mirrors2010/;
- files attached to three records that waited for them, and an index to the archive of echo.msk.ru;
- no status for the records whose WARC holds nothing but its header.

Only what the file list shows is written down: addresses and dates come from the names of folders and files.
A crawl whose index has no entries, or whose WARC is no longer than its header, gets no record. A WARC under
10 KB has a few responses at most, so its record has no status.

Reads data/datasets/files.jsonl.zst. Applying it again changes nothing. Afterwards run
scripts/update_collections_from_records.py.

Usage: python3 dev/migrations/audit_2026_12_stage5.py [--dry-run]
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(PROJECT_ROOT), str(PROJECT_ROOT / 'dev' / 'migrations')]

from audit_2026_12_stage1 import B2, CDN, SafeLoader, extension, file_type, read_text, storage_path  # noqa: E402

COLLECTIONS = {
    'gov2018': ('Государственные сайты, 2018',
                'Сайты федеральных органов власти, собранные в марте–июне 2018 года: Правительство РФ, Минобрнауки, '
                'Минкомсвязь, Минсельхоз, «Открытое правительство» и сайты Следственного комитета'),
    'gov2019': ('Государственные сайты, 2019',
                'Сайты федеральных министерств, собранные в апреле 2019 года'),
    'gov2020': ('Государственные сайты, 2020',
                'Сайты федеральных министерств и ведомств, большая часть собрана в январе 2020 года'),
    'gov2021': ('Государственные сайты, 2021',
                'Сайты федеральных органов власти и подведомственных организаций, собранные в апреле–декабре 2021 года'),
    'government': ('Государственные сайты, 2022',
                   'Сайты федеральных органов власти, государственных фондов и проектов, собранные в 2022 году'),
    'gks2018': ('Росстат и его территориальные органы, 2018',
                'Сайт Росстата и сайты его территориальных органов на gks.ru, собранные 26 декабря 2018 года'),
    'ikmo': ('Избирательные комиссии муниципальных образований, 2023',
             'Сайты избирательных комиссий муниципальных образований и самих муниципалитетов, собранные в марте–апреле '
             '2023 года'),
    'devint2020': ('Институты развития, 2020',
                   'Сайты институтов развития и научных фондов, собранные в марте–декабре 2020 года: ВЭБ.РФ, РФПИ, '
                   'РВК, РНФ, РФФИ, Корпорация МСП'),
    'kgi': ('Комитет гражданских инициатив, 2020',
            'Сайты Комитета гражданских инициатив и его проектов, собранные в декабре 2020 года'),
    'muni': ('Муниципальные сайты, 2018', None),
    'opengov2019': ('Открытое правительство, 2019', None),
    'prescamp2018': ('Выборы президента России: сайты кандидатов, 2017–2018',
                     'Сайты кандидатов и их штабов, собранные три раза: в декабре 2017, в январе и в феврале 2018 года'),
    'worldskills': ('WorldSkills Россия, 2022',
                    'Сайт worldskills.ru и его поддомены, собранные в ноябре 2022 года'),
    'nkr': ('Нагорный Карабах (Арцах), 2023',
            'Сайты органов власти, СМИ и организаций Нагорного Карабаха, собранные 22–25 сентября 2023 года'),
    'datacollect': ('Наборы и выгрузки данных, 2013–2025',
                    'Наборы данных и выгрузки из баз, собранные отдельно от копий сайтов'),
    'ogdhub': ('OGDHub: наборы данных, 2011–2017',
               'Наборы данных о государстве и выгрузки из социальных сетей из папки OGDHub'),
    'wikicollect': ('Дампы вики-сайтов, 2015–2017', 'Дампы вики-сайтов в формате WikiTeam'),
    'ftpmirrors': ('Зеркала FTP, 2016', None),
}
REASON_URLS = {'ikmo': 'https://t.me/ruarxive/63'}

# Folder with a folder per site -> collection.
CRAWLS = {
    'webcollect2018/gov2018/': 'gov2018',
    'webcollect2019/gov2019/': 'gov2019',
    'webcollect2020/gov2020/': 'gov2020',
    'webcollect2021/gov2021/': 'gov2021',
    'webcollect2022/government/': 'government',
    'webcollect2018/gks2018/': 'gks2018',
    'webcollect2023/ikmo/': 'ikmo',
    'webcollect2020/devint2020/': 'devint2020',
    'webcollect2020/kgi/': 'kgi',
    'webcollect2018/muni/': 'muni',
    'webcollect2019/opengov2019/': 'opengov2019',
    'webtimedcoll/prescamp2018/20171215/': 'prescamp2018',
    'webtimedcoll/prescamp2018/20180115/': 'prescamp2018',
    'webtimedcoll/prescamp2018/20180203/': 'prescamp2018',
    'webcollect2022/worldskills/': 'worldskills',
    'nkr/webarchive/': 'nkr',
    # Collections that exist
    'armenia2024/webarchive/': 'armenia',
    'webcollect/lawenf/': 'lawenf',
    'webcollect2018/media/': 'media',
    'webcollect2018/space/': 'media',
    'webcollect2019/mosgorizbirkom/': 'elections',
    'webcollect2020/heritage/': 'heritage',
    'webcollect2020/infoculture/': 'infoculture',
    'webcollect2020/media/': 'media',
    'webcollect2020/prok/': 'prok',
    'webcollect2021/memorial2021/': 'memorial2021',
    'webcollect2022/deathwatch/': 'deathwatch',
    'webcollect2022/duma/': 'duma',
    'webcollect2022/energy/': 'goventerprises',
    'webcollect2022/kudrin/': 'media2022',
    'webcollect2022/media2022/': 'media2022',
    'webcollect2022/researchers2022/': 'researchers2022',
    'webcollect2023/deathwatch/': 'deathwatch',
    'webcollect2023/gov/': 'gov',
}
# The same files in a second folder: folder -> folder of the crawl.
COPIES = {
    'webcollect2022/reggov/': 'webcollect2022/government/',
    'webcollect2023/ikmo_done/': 'webcollect2023/ikmo/',
}
# Records that waited for their files: record -> folder.
WAITING = {
    'greza-space': 'webcollect2022/culture2022/greza.space/',
    'kkbbd-com': 'webcollect2022/culture2022/kkbbd.com/',
    'taruts-events': 'webcollect2022/culture2022/taruts.events/',
}
# Found in B2 (HEAD on 2026-12-28), in no storage list.
ECHO_INDEX = {
    'type': 'CDX',
    'name': 'echo.msk.ru.cdx.zip',
    'url': B2 + 'webcollect2022/echomskru2022/echo.msk.ru/echo.msk.ru.cdx.zip',
    'size': 2749923,
    'modified': '2022-03-05T09:34:28',
    'extension': '.zip',
}

# Files that are not crawls: ID, collection, name, address, folder or files, date.
# The date is given where the folder or the file is named after it, otherwise it is the date of the newest file.
DATA: List[Tuple[str, str, str, Optional[str], str, Optional[str]]] = [
    ('rospravosudie-com', 'datacollect', 'Росправосудие: судебные решения', 'https://rospravosudie.com',
     'datacollect/rospravosudie.com/', None),
    ('gasu-gov-ru-splan', 'datacollect', 'ГАС «Управление»: выгрузки splan', 'https://gasu.gov.ru',
     'datacollect/gasu.gov.ru/', None),
    ('opendata-mkrf-ru-packages', 'datacollect', 'Открытые данные Минкультуры России: пакеты',
     'https://opendata.mkrf.ru', 'datacollect/opendata.mkrf.ru/', None),
    ('opendata-mkrf-ru-parquet', 'datacollect', 'Открытые данные Минкультуры России в формате Parquet',
     'https://opendata.mkrf.ru', 'datacollect/opendatamkrf_parquet/', None),
    ('vk-com-2017', 'datacollect', 'ВКонтакте: набор данных vk', 'https://vk.com', 'datacollect/vk.com/', None),
    ('fedstat-ru-20130805', 'datacollect', 'ЕМИСС (fedstat.ru): дамп показателей', 'https://fedstat.ru',
     'datacollect/fedstat.ru/', '2013-08-05'),
    ('data-mos-ru-datamosru', 'datacollect', 'Открытые данные Москвы: выгрузка', 'https://data.mos.ru',
     'datacollect/data.mos.ru/', None),
    ('artefact', 'datacollect', 'artefact: набор данных', None, 'datacollect/artefact/', None),
    ('rgb', 'datacollect', 'Каталог РГБ: записи MARC (rgb1)', 'https://www.rsl.ru', 'datacollect/rgb/', None),
    ('memo-ru-data', 'datacollect', '«Мемориал»: базы и списки жертв террора', 'https://www.memo.ru',
     'datacollect/memo.ru/', None),
    ('goskatalog', 'datacollect', 'Государственный каталог Музейного фонда', 'https://goskatalog.ru',
     'datacollect/goskatalog/', None),
    ('cbr-ru-bankbenef', 'datacollect', 'Банк России: бенефициары кредитных организаций (creditorgs_benef)',
     'https://cbr.ru', 'datacollect/cbr.ru/bankbenef/', None),
    ('cbr-ru-20130606', 'datacollect', 'Банк России: значения показателей (indvalues)', 'https://cbr.ru',
     'datacollect/cbr.ru/data_20130606/', '2013-06-06'),
    ('mvd-ru-districts', 'datacollect', 'МВД России: districts', 'https://mvd.ru', 'datacollect/mvd.ru/', None),
    ('export-opengovdata-ru', 'datacollect', 'export.opengovdata.ru: копия сайта с наборами данных',
     'https://export.opengovdata.ru', 'datacollect/export.opengovdata.ru/', None),
    ('gzcontracts-2007-2011', 'datacollect', 'Реестр государственных контрактов, 2007–2011', None,
     'datacollect/gzcontracts2007_2011/', None),
    ('stat-customs-ru-20171011', 'datacollect', 'Таможенная статистика внешней торговли (stat.customs.ru)',
     'https://stat.customs.ru', 'datacollect/stat.customs.ru/', '2017-10-11'),
    ('rkn-operators-pd', 'datacollect', 'Роскомнадзор: реестр операторов персональных данных (rknoperpd)', None,
     'datacollect/crafter/', None),
    ('budget2023', 'datacollect', 'budget2023: файлы и набор данных', None, 'datacollect/budget2023/', None),
    ('foursquare-ru', 'datacollect', 'Foursquare: места в России (RU.parquet)', None, 'datacollect/4square/', None),
    ('opengovdata-ru', 'datacollect', 'opengovdata.ru: справочники и реестры контрактов', 'https://opengovdata.ru',
     'datacollect/opengovdata.ru/', None),
    ('crl-revoked', 'datacollect', 'Отозванные сертификаты электронной подписи (crldata)', None,
     'datacollect/crldata/', None),
    ('roskazna-ru-regbudgets', 'datacollect', 'Казначейство России: бюджеты регионов, 2014–2020',
     'https://roskazna.ru', 'datacollect/roskazna.ru/', None),
    ('datacollect-chats', 'datacollect', 'chats: архив без описания', None, 'datacollect/chats/', None),
    ('dspace-spbu-ru', 'datacollect', 'Репозиторий СПбГУ (dspace.spbu.ru)', 'https://dspace.spbu.ru',
     'datacollect/dspace.spbu.ru/', None),
    ('declarator-org', 'datacollect', 'declarator.org: выгрузка declarator_latest', 'https://declarator.org',
     'datacollect/declarator.org/', None),
    ('crimestat-ru-social', 'datacollect', 'crimestat.ru: набор данных crimestatsocial', 'https://crimestat.ru',
     'datacollect/crimestat.ru/', None),
    ('ogdhub-youtube', 'ogdhub', 'YouTube-каналы государственных органов, 2013', 'https://www.youtube.com',
     'OGDHub/youtube/', None),
    ('ogdhub-gtwitter', 'ogdhub', 'Твиттер государственных органов и чиновников, 2013', 'https://twitter.com',
     'OGDHub/gtwitter/', None),
    ('blog-kremlin-ru-20111122', 'ogdhub', 'Блог Президента России: записи и комментарии', 'https://blog.kremlin.ru',
     'OGDHub/blog.kremlin.ru/', '2011-11-22'),
    ('gzt-ru', 'ogdhub', 'gzt.ru: архив gztru', 'https://gzt.ru', 'OGDHub/gzt.ru/', None),
    ('census2010', 'ogdhub', 'Всероссийская перепись населения, 2010 (p2010)', None, 'OGDHub/census2010/', None),
    ('cikrf-ru-parties', 'ogdhub', 'ЦИК России: отчёты политических партий, 2009–2012', 'https://cikrf.ru',
     'OGDHub/cikrf/', None),
    ('ogdhub-spb', 'ogdhub', 'Санкт-Петербург: historyaddr, tel-sprav.pdf', None, 'OGDHub/spb/', None),
    ('ogdhub-rsp', 'ogdhub', 'rsp: allnames.csv', None, 'OGDHub/rsp/', None),
    ('esimo-ru', 'ogdhub', 'ЕСИМО: данные об обстановке в Мировом океане', None, 'OGDHub/esimo/', None),
    ('fom-ru', 'ogdhub', 'Фонд «Общественное мнение»: данные опросов', 'https://fom.ru', 'OGDHub/fom.ru/', None),
    ('zakupki-gov-ru-nomenklatura', 'ogdhub', 'Госзакупки: номенклатура (zakupki.gov.ru)', 'https://zakupki.gov.ru',
     'OGDHub/zakupki.gov.ru/', None),
    ('minjust-stats', 'ogdhub', 'Минюст России: статистические сборники', None, 'OGDHub/minjust_stats/', None),
    ('science-common', 'ogdhub', 'Справочники ГРНТИ и МКБ-10', None, 'OGDHub/science_common/', None),
    ('ege-stats', 'ogdhub', 'Статистика ЕГЭ', None, 'OGDHub/egestats/', None),
    ('ege-18-udm', 'ogdhub', 'ЕГЭ в Удмуртии (ege_18_udm)', None, 'OGDHub/ege/', None),
    ('gosuslugi-ru-gs', 'ogdhub', 'Госуслуги: телефоны и рейтинги', 'https://gosuslugi.ru', 'OGDHub/gosuslugi.ru/',
     None),
    ('cbr-ru-20140102', 'ogdhub', 'cbr.ru: набор данных data', 'https://cbr.ru', 'OGDHub/cbr.ru/', None),
    ('roskazna-ru-terrdepartments', 'ogdhub', 'Казначейство России: территориальные органы', 'https://roskazna.ru',
     'OGDHub/roskazna.ru/', None),
    ('kremlin-ru-kadryreserv', 'ogdhub', 'Кадровый резерв Президента России', 'https://kremlin.ru',
     'OGDHub/kremlin.ru/', None),
    ('gibdd-ru-autocodes', 'ogdhub', 'ГИБДД: автомобильные коды регионов', 'https://gibdd.ru', 'OGDHub/gibdd.ru/',
     None),
    ('ogdhub-duma', 'duma', 'Государственная Дума: депутаты и голосования', 'https://duma.gov.ru', 'OGDHub/duma/',
     None),
    ('ogdhub-budget-ussr', 'budget', 'Государственный бюджет СССР, 1981–1989', None, 'OGDHub/budget/', None),
    ('armeps', 'armenia', 'ARMEPS: выгрузка', None, 'armenia2024/armeps/', None),
    ('tvrain-ru-telegram-20220329', 'media2022', 'Телеграм канал Телеканала Дождь', None,
     'webcollect2022/media2022/tvrain_ru_telegram/', '2022-03-29'),
    ('echo-msk-ru-html', 'media2022', 'Сайт Эхо Москвы: только страницы HTML', 'https://echo.msk.ru',
     'webcollect2022/media2022/echo.msk.ru_html/', None),
    ('echomsk-vk-20220303', 'echomskru2022', 'Страница Эхо Москвы ВКонтакте', None,
     'webcollect2022/echomskru2022/echomskru_vk/', '2022-03-03'),
    ('gov-ru-20101105', 'webcollect', 'gov.ru (2010-11-05)', 'https://www.gov.ru', 'mirrors2010/www.gov.ru.7z', None),
    ('lib-ru-20160106', 'ftpmirrors', 'lib.ru (2016-01-06)', 'http://lib.ru',
     'ftpmirrors/lib.ru/lib.ru_06Jan2016_08:29_Wed.tar.gz', None),
    ('lib-ru-20160917', 'ftpmirrors', 'lib.ru (2016-09-17)', 'http://lib.ru',
     'ftpmirrors/lib.ru/lib.ru_17Sep2016_12:44_Sat.tar.gz', None),
]
RESOURCE_TYPES = {
    'tvrain-ru-telegram-20220329': ('телеграм канал', 'telegram'),
    'echomsk-vk-20220303': ('публичная страница Вконтакте', 'vk-page'),
}
# Name of a WikiTeam dump -> address: the dump is named after the address without dots.
WIKIS = {
    'wikirealityru_w': 'wikireality.ru', 'ruopenlistwiki': 'ru.openlist.wiki', 'helpvetrfru': 'help.vetrf.ru',
    'ruxpertru': 'ruxpert.ru', 'nkvdmemoru': 'nkvd.memo.ru', 'wikigis_labru': 'wiki.gis-lab.ru',
    'rubmstuwiki': 'ru.bmstu.wiki', 'hr2memoru_w': 'hr2.memo.ru', 'traditio_ruorg_w': 'traditio-ru.org',
    'wikilaserru': 'wikilaser.ru', 'wikiac_forumru': 'wiki.ac-forum.ru',
}

CRAWL_DIR = re.compile(r'^(?P<site>.+)-(?P<date>\d{4}-\d\d-\d\d)-(?P<hash>[0-9a-f]{8})$')
ARCHIVE = re.compile(r'\.(7z|zip|rar|tar\.\w+)$')
EMPTY_INDEX = 23  # bytes: the header line of a CDX
EMPTY_WARC = 2300  # bytes: a compressed `warcinfo` record of wpull
FEW_RESPONSES = 10_000  # bytes: a status 'collected' needs more than that
MAX_LISTED = 400


def host_address(site: str) -> Tuple[str, str, str]:
    """Name of a crawl folder -> host in ASCII, readable host, path. grab-site writes `/` as `-`."""
    m = re.match(r'^(.+?\.(?:ru|com|org|am))-(?!\d+$)([a-z_]+)$', site)
    host, path = m.groups() if m else (site, '')
    ascii_host = host.encode('idna').decode('ascii')
    readable = '.'.join(p.encode('ascii').decode('idna') if p.startswith('xn--') else p for p in ascii_host.split('.'))
    return ascii_host, readable, path


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9-]+', '-', text.lower()).strip('-')


def data_warcs(files: List[Dict]) -> int:
    return sum(f['size'] or 0 for f in files if f['kind'] == 'warc')


def is_empty(files: List[Dict]) -> bool:
    """The crawler saved no response: only the header in the index, or no more than the header in the WARC."""
    index = [f['size'] for f in files if f['kind'] == 'index' and f['size'] is not None]
    return data_warcs(files) < EMPTY_WARC or bool(index) and max(index) <= EMPTY_INDEX


def is_part(files: List[Dict]) -> bool:
    """The upload of the WARC was cut: only `<name>.warc.gz.filepart` is there."""
    return not any(f['kind'] == 'warc' for f in files) and any(f['path'].endswith('.warc.gz.filepart') for f in files)


def resource(f: Dict) -> Dict:
    name = f['path'].rsplit('/', 1)[-1]
    kinds = {'service': 'service', 'warc': 'WARC', 'index': 'CDX', 'crawl-db': 'wpull database'}
    return {
        'name': name, 'url': CDN + f['path'], 'size': f['size'], 'modified': f['modified'].replace(' ', 'T'),
        'type': file_type(name) or kinds.get(f['kind'], ''), 'extension': extension(name),
    }


class Migration:
    def __init__(self, dry_run: bool):
        self.dry_run = dry_run
        self.stats: Counter = Counter()
        self.skipped: Dict[str, List[str]] = defaultdict(list)
        self.names = {}
        for path in (PROJECT_ROOT / 'data/collections').glob('*.yaml'):
            self.names[path.stem] = yaml.load(path.read_text(encoding='utf-8'), Loader=SafeLoader)['name']
        self.records = {}
        for path in sorted((PROJECT_ROOT / 'data/records').glob('*/*.yaml')):
            self.records[path.stem] = (path, yaml.load(path.read_text(encoding='utf-8'), Loader=SafeLoader))
        linked = {storage_path(url) for _, r in self.records.values() for x in r.get('resources') or []
                  for url in [x['url'], *x.get('mirrors', [])]}
        rows = [json.loads(line) for line in read_text(PROJECT_ROOT / 'data/datasets/files.jsonl.zst')]
        self.files = [f for f in rows if f['path'] not in linked]
        self.described = {p.rsplit('/', 1)[0] + '/' for p in linked if p and p.count('/') > 2}

    def write(self, path: Path, data: Dict) -> None:
        if not self.dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
                            encoding='utf-8')

    def add_collections(self) -> None:
        for collection, (name, description) in COLLECTIONS.items():
            if collection in self.names:
                continue
            self.names[collection] = name
            data = {'id': collection, 'slug': collection, 'name': name}
            if description:
                data['description'] = description
            if collection in REASON_URLS:
                data['reason_url'] = REASON_URLS[collection]
            self.write(PROJECT_ROOT / 'data/collections' / f'{collection}.yaml', {**data, 'num_records': 0, 'records': []})
            self.stats['collections added'] += 1

    def add_record(self, record: Dict, collection: str, resources: List[Dict]) -> None:
        if record['id'] in self.records:
            sys.exit(f"Record {record['id']} already exists")
        record['collection'] = {'id': collection, 'slug': collection, 'name': self.names[collection]}
        record['resources'] = resources
        path = PROJECT_ROOT / 'data/records' / collection / f"{record['id']}.yaml"
        self.records[record['id']] = (path, record)
        self.write(path, record)
        self.stats['records added'] += 1
        self.stats['resources added'] += len(resources)

    def crawl_captures(self) -> Dict[Tuple[str, str], List[Dict]]:
        captures = defaultdict(list)
        for f in self.files:
            for folder in CRAWLS:
                site, slash, _ = f['path'].removeprefix(folder).partition('/')
                if f['path'].startswith(folder) and slash and folder + site + '/' not in self.described:
                    captures[folder, site].append(f)
        return captures

    def add_crawls(self) -> None:
        captures = self.crawl_captures()
        twice = Counter()
        for (_, name), files in captures.items():
            if not is_empty(files) and not CRAWL_DIR.match(name):
                twice[host_address(name)[0].removeprefix('www.')] += 1
        by_path = {f['path']: f for f in self.files}
        sites = {(folder, crawled_site(name)) for folder, name in captures}
        for (folder, name), files in sorted(captures.items()):
            if any(d[4].startswith(folder + name) for d in DATA):
                continue
            if is_part(files):
                self.skipped['only a part of the WARC, no status'].append(folder + name)
            elif not any(f['kind'] == 'warc' for f in files):
                self.skipped['no archive'].append(folder + name)
                continue
            elif is_empty(files):
                self.skipped['empty'].append(folder + name)
                continue
            m = CRAWL_DIR.match(name)
            host, readable, path = host_address(crawled_site(name))
            bare = host.removeprefix('www.')
            # www stays where the site without it is in the same folder.
            www = host != bare and (folder, bare) in sites
            shown = readable if www else readable.removeprefix('www.')
            # A part of a WARC has the date of its upload.
            newest = max(f['modified'] for f in files if f['kind'] == 'warc' or f['kind'] == 'index' and is_part(files))
            created = m['date'] if m else newest.replace(' ', 'T')
            record_id = slug('-'.join(p for p in (host if www else bare, path) if p))
            if m:
                record_id += f"-{m['date']}-{m['hash']}"
            elif record_id in self.records or twice[bare] > 1:
                record_id += '-' + created[:10].replace('-', '')
            record = {
                'id': record_id, 'name': f"{shown}{'/' + path if path else ''} ({created[:10]})",
                'url': f"https://{host}{'/' + path if path else ''}", 'domain': bare, 'created': created,
            }
            size = data_warcs(files)
            if size >= FEW_RESPONSES:
                record.update(status='собран', status_id='collected')
            else:
                self.stats['records without a status'] += 1
            record.update(tools=['wpull'], format='warc', format_id='warc')
            listed = [f for f in files if f['kind'] != 'service' or re.search(r'\.(tmp|db-\w+|gz-wpullinc)$', f['path'])]
            resources = [resource(f) for f in sorted(listed, key=lambda f: f['path'])]
            for copy, original in COPIES.items():
                if original == folder:
                    for r in resources:
                        twin = by_path.get(copy + storage_path(r['url'])[len(folder):])
                        if twin and twin['size'] == r['size']:
                            r['mirrors'] = [CDN + twin['path']]
                            self.stats['copies in a second folder'] += 1
            self.add_record(record, CRAWLS[folder], resources)

    def add_data(self) -> None:
        for record_id, collection, name, url, place, date in DATA:
            files = [f for f in self.files if f['path'].startswith(place)]
            # Files unpacked next to an archive are not listed in the record, so they are still here on a second run.
            described = self.records.get(record_id, (None, {}))[1].get('collection', {}).get('slug') == collection
            if not files or described:
                continue
            record = {'id': record_id, 'name': name}
            if url:
                record.update(url=url, domain=re.sub(r'^https?://(www\.)?', '', url))
            record['created'] = date or max(f['modified'] for f in files if f['kind'] != 'service').replace(' ', 'T')
            record.update(status='собран', status_id='collected')
            if record_id in RESOURCE_TYPES:
                record['resource_type'], record['resource_type_id'] = RESOURCE_TYPES[record_id]
            self.add_record(record, collection, [resource(f) for f in main_files(files, place)])

    def add_wikis(self) -> None:
        for f in self.files:
            m = re.match(r'^wikicollect/(.+)-(\d{4})(\d\d)(\d\d)-wikidump\.7z$', f['path'])
            if m:
                host, date = WIKIS[m[1]], f'{m[2]}-{m[3]}-{m[4]}'
                self.add_record({
                    'id': f"{slug(host)}-wikidump-{date.replace('-', '')}", 'name': f'{host}: дамп вики ({date})',
                    'url': f'https://{host}', 'domain': host, 'created': date, 'status': 'собран',
                    'status_id': 'collected',
                }, 'wikicollect', [resource(f)])

    def change_records(self) -> None:
        for record_id, (path, record) in self.records.items():
            before = json.dumps(record, ensure_ascii=False, default=str)
            resources = record.get('resources') or []
            if record_id in WAITING and not resources:
                site = WAITING[record_id].split('/')[-2]
                pattern = re.compile(rf'^(sitearchive-)?{re.escape(site)}\.(warc\.gz|cdx|log|db)$')
                record['resources'] = [resource(f) for f in self.files if f['path'].startswith(WAITING[record_id])
                                       and pattern.match(f['path'][len(WAITING[record_id]):])]
                record.update(url=f'https://{site}', domain=site, status='собран', status_id='collected')
                self.stats['records given files'] += 1
            if record_id == 'echo-msk-ru-1' and not any(r['name'] == ECHO_INDEX['name'] for r in resources):
                resources.append(dict(ECHO_INDEX))
                self.stats['index of echo.msk.ru added'] += 1
            if record.get('status_id') == 'collected' and resources and has_only_empty_warc(resources):
                del record['status'], record['status_id']
                self.stats['status removed: the WARC is empty'] += 1
                self.skipped['status removed'].append(record_id)
            if json.dumps(record, ensure_ascii=False, default=str) != before:
                self.write(path, record)


def crawled_site(folder: str) -> str:
    """The folder of a crawl without the date and the hash that grab-site adds."""
    m = CRAWL_DIR.match(folder)
    return m['site'] if m else folder


def has_only_empty_warc(resources: List[Dict]) -> bool:
    warcs = [r for r in resources if '.warc' in r['name'] and not r['name'].endswith('-meta.warc.gz')]
    index = [r.get('size') for r in resources if '.cdx' in r['name'] and r.get('size') is not None]
    other = [r for r in resources if not r.get('type') and r not in warcs and not r['name'].endswith(('.mdb', '.db'))]
    known = warcs and not other and all(isinstance(r.get('size'), int) for r in warcs)
    return bool(known) and (sum(r['size'] for r in warcs) < EMPTY_WARC or bool(index) and max(index) <= EMPTY_INDEX)


def main_files(files: List[Dict], place: str) -> List[Dict]:
    """All files of a data set but service files and what is unpacked next to its archive."""
    archives = {ARCHIVE.sub('', f['path']) + '/' for f in files if ARCHIVE.search(f['path'])}
    # OGDHub/fom.ru/data/datz.zip has the content of the folders around it.
    if place == 'OGDHub/fom.ru/':
        return [f for f in files if f['path'].endswith('.zip')]
    found = [f for f in files if f['kind'] != 'service' and not any(f['path'].startswith(a) for a in archives)]
    if len(found) > MAX_LISTED:
        found = [f for f in found if '/' not in f['path'][len(place):]]
    return sorted(found, key=lambda f: f['path'])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    migration = Migration(args.dry_run)
    migration.add_collections()
    migration.add_crawls()
    migration.add_data()
    migration.add_wikis()
    migration.change_records()
    for key, value in migration.stats.items():
        print(f'{key}: {value}')
    for reason, names in migration.skipped.items():
        print(f'{reason}: {len(names)}' + ('' if len(names) > 40 else ' ' + ', '.join(names)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
