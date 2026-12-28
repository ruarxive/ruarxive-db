// The search form of the home page.
import { search } from './query.js';

const MAX_SITES = 50;
const MAX_ROWS = 5;

const results = document.getElementById('results');
const overview = document.getElementById('overview');
const input = document.getElementById('q');
const base = results.dataset.base;
let index = null;
let latest = 0;

const plural = new Intl.PluralRules('ru');
const integer = new Intl.NumberFormat('ru');

function count(n, one, few, many) {
  return `${integer.format(n)}\u00a0${{ one, few }[plural.select(n)] || many}`;
}

function size(bytes) {
  const units = ['байт', 'КБ', 'МБ', 'ГБ', 'ТБ'];
  let unit = 0;
  while (bytes >= 999.5 && unit < units.length - 1) {
    bytes /= 1000;
    unit += 1;
  }
  const digits = unit === 0 ? 0 : unit === 4 ? 2 : bytes < 99.95 ? 1 : 0;
  return `${bytes.toFixed(digits).replace('.', ',')}\u00a0${units[unit]}`;
}

function element(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function anchor(path, text) {
  const node = element('a', '', text);
  node.href = base + path;
  return node;
}

function rowItem(row) {
  const [site, , id, name, collection, date, bytes] = row;
  const label = index.collections[collection][1];
  const facts = [date.slice(0, 4), bytes ? size(bytes) : '', label].filter(Boolean).join(', ');
  const title = id ? anchor(`/records/${id}/`, name || site) : 'Файлы без записи';
  return element('li', '', title, ' ', element('span', 'meta', facts));
}

function siteItem(site, matched) {
  const all = index.bySite.get(site);
  const item = element('li', '');
  const [first] = all;
  if (site) item.append(element('h3', '', anchor(`/sites/${first[1] || site}/`, site)));
  item.append(element('ul', '', ...matched.slice(0, MAX_ROWS).map(rowItem)));
  if (site && all.length > Math.min(matched.length, MAX_ROWS)) {
    item.append(anchor(`/sites/${first[1] || site}/`, `Все копии: ${all.length}`));
  }
  return item;
}

function show(text) {
  const { found, collections, missing } = search(index, text);
  const nodes = [];
  if (collections.length) {
    const links = collections.slice(0, MAX_ROWS).map(([slug, name]) => element('li', '', anchor(`/collections/${slug}/`, name)));
    nodes.push(element('h2', '', 'Коллекции'), element('ul', '', ...links));
  }
  if (missing) {
    nodes.push(element('p', '', `Адреса ${missing} в каталоге нет. Проверьте названия ниже: у части записей адрес не указан.`));
  }
  if (found.length) {
    nodes.push(element('h2', '', `Найдено: ${count(found.length, 'сайт', 'сайта', 'сайтов')}`));
    nodes.push(element('ul', 'found', ...found.slice(0, MAX_SITES).map((item) => siteItem(item.site, item.rows))));
    if (found.length > MAX_SITES) {
      nodes.push(element('p', 'note', `Показаны первые ${MAX_SITES}. Уточните запрос, чтобы увидеть остальные.`));
    }
  } else if (!collections.length) {
    const help = element('p', '', 'Попробуйте часть адреса или название. Каталог неполный: сайт мог войти в архив целой организации. ');
    help.append(anchor('/collections/', 'Посмотреть коллекции'));
    nodes.push(element('h2', '', 'В архиве ничего не нашлось'), help);
  }
  results.replaceChildren(...nodes);
}

async function load() {
  const response = await fetch(`${base}/search.json`);
  if (!response.ok) throw new Error(`search.json: HTTP ${response.status}`);
  const data = await response.json();
  data.bySite = new Map();
  for (const row of data.rows) {
    if (!data.bySite.has(row[0])) data.bySite.set(row[0], []);
    data.bySite.get(row[0]).push(row);
  }
  return data;
}

async function update() {
  const text = input.value.trim();
  const turn = ++latest;
  overview.hidden = Boolean(text);
  const address = new URL(window.location);
  if (text) address.searchParams.set('q', text);
  else address.searchParams.delete('q');
  window.history.replaceState(null, '', address);
  if (!text) {
    results.replaceChildren();
    return;
  }
  try {
    if (!index) {
      results.replaceChildren(element('p', 'note', 'Загружаю каталог…'));
      index = await load();
    }
    if (turn === latest) show(text);
  } catch {
    if (turn === latest) {
      results.replaceChildren(element('p', '', 'Не удалось загрузить каталог. Проверьте соединение и повторите поиск.'));
    }
  }
}

input.value = new URLSearchParams(window.location.search).get('q') || '';
let timer = 0;
input.addEventListener('input', () => {
  clearTimeout(timer);
  timer = setTimeout(update, 150);
});
input.form.addEventListener('submit', (event) => {
  event.preventDefault();
  clearTimeout(timer);
  update();
});
if (input.value) update();
