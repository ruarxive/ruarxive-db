// Run: node --test tests/query.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';

import { search } from '../website/static/query.js';

const index = {
  collections: [['memorial', '«Мемориал», 2013–2017'], ['media', 'Медиа'], ['', 'webcollect2020/gov2020/']],
  rows: [
    ['memo.ru', '', 'memo-ru', 'Сайт «Мемориала»', 0, '2014-08-09', 600],
    ['memo.ru', '', '', '', 2, '2020-01-01', 900],
    ['lib.memo.ru', '', 'lib-memo-ru', 'Библиотека', 0, '2013-10-27', 40],
    ['dissident.memo.ru', '', 'dissident-memo-ru', '', 0, '2013-10-27', 50],
    ['t.me', '', 't-me-1', 'Телеграм канал Эхо Москвы', 1, '2022-03-04', 10, 't.me/echomsk'],
    ['t.me', '', 't-me-2', 'Телеграм канал Дождь', 1, '2022-03-04', 20, 't.me/tvrain'],
    ['мвд.рф', 'xn--b1aew.xn--p1ai', 'mvd', 'МВД', 1, '2017-01-01', 30],
    ['youtube.com', '', 'youtube', 'Канал', 1, '2022-03-04', 5, 'youtube.com/channel/ABC/videos'],
    ['', '', 'no-site', 'Запись без сайта', 1, '', 0],
  ],
};
const sites = (text) => search(index, text).found.map((item) => item.site);

test('the site itself comes before its subdomains', () => {
  assert.deepEqual(sites('memo.ru'), ['memo.ru', 'dissident.memo.ru', 'lib.memo.ru']);
});

test('a link to a page finds the site', () => {
  assert.equal(sites('https://www.memo.ru/ru-ru/memorial/?a=1#b')[0], 'memo.ru');
});

test('a page of an unknown subdomain finds the parent site', () => {
  assert.deepEqual(sites('news.lib.memo.ru'), ['lib.memo.ru', 'memo.ru']);
});

test('an address does not match the middle of a word', () => {
  assert.deepEqual(sites('t.me'), ['t.me']);
});

test('a link to an account puts its record first', () => {
  assert.deepEqual(search(index, 'https://t.me/echomsk').found[0].rows[0][2], 't-me-1');
  assert.deepEqual(search(index, 'https://t.me/tvrain/123').found[0].rows[0][2], 't-me-2');
  assert.deepEqual(search(index, 'youtube.com/channel/abc').found[0].rows[0][2], 'youtube');
});

test('a link to an account without a record is reported', () => {
  assert.equal(search(index, 'https://t.me/unknown').missing, 't.me/unknown');
  assert.equal(search(index, 'https://t.me/echomsk').missing, '');
  assert.equal(search(index, 'https://t.me').missing, '');
  assert.equal(search(index, 'https://memo.ru/page').missing, '');
});

test('Cyrillic domains are found in both forms', () => {
  assert.deepEqual(sites('МВД.рф'), ['мвд.рф']);
  assert.deepEqual(sites('xn--b1aew.xn--p1ai'), ['мвд.рф']);
});

test('titles and collections are found by words', () => {
  assert.deepEqual(search(index, 'эхо москвы').found[0].rows.map((row) => row[2]), ['t-me-1']);
  assert.deepEqual(search(index, 'мемориал').collections.map(([slug]) => slug), ['memorial']);
  assert.deepEqual(search(index, 'запись без').found.map((item) => item.rows[0][2]), ['no-site']);
});

test('uncatalogued folders are not offered as collections', () => {
  assert.deepEqual(search(index, 'webcollect2020').collections, []);
});

test('special characters and unknown words find nothing', () => {
  for (const text of ['%', '(', '[a', '\\', 'zzzz', '...', '://', 'https://']) assert.deepEqual(sites(text), [], text);
});
