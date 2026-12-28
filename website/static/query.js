// Finds sites and collections in search.json; Website.search_index of website/build.py describes its rows.

// Sites where every account is a separate archive.
const PLATFORMS = new Set(['t.me', 'vk.com', 'ok.ru', 'instagram.com', 'facebook.com', 'twitter.com', 'x.com', 'youtube.com',
  'vimeo.com', 'livejournal.com', 'sites.google.com']);

function parseQuery(text) {
  const address = text.trim().toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\//, '').replace(/^www\./, '').replace(/[?#].*$/, '')
    .replace(/\/+$/, '');
  const host = address.split('/')[0].replace(/:\d+$/, '');
  let ascii = host;
  try {
    ascii = new URL(`http://${host}/`).hostname;
  } catch {
    // Not a host name: the query is a title.
  }
  // Each word of the query must start a word of the text.
  const words = text.trim().split(/[\s«»"',]+/).filter(Boolean)
    .map((word) => new RegExp(`(^|[^\\p{L}\\p{N}])${word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`, 'iu'));
  return { address, host, ascii, words };
}

function matches(words, text) {
  return words.length > 0 && words.every((word) => word.test(text));
}

function score(row, query, collections) {
  const [site, slug, , name, collection, , , address] = row;
  const { host, ascii } = query;
  if (address && query.address.includes('/')) {
    const own = address.toLowerCase();
    if (own === query.address) return 130;
    if (query.address.startsWith(`${own}/`) || own.startsWith(`${query.address}/`)) return 120;
  }
  if (host && !host.includes(' ')) {
    if (site === host || slug === ascii) return 100;
    if (site.endsWith(`.${host}`) || slug.endsWith(`.${ascii}`)) return 80;
    if (site.startsWith(host)) return 70;
    if (site.includes('.') && host.endsWith(`.${site}`)) return 60 + Math.min(site.split('.').length, 9);
    // An address must match from the start of a label: t.me is not a part of dissident.memo.ru.
    if (host.length > 1 && (host.includes('.') ? `.${site}`.includes(`.${host}`) : site.includes(host))) return 50;
    if (address && address.toLowerCase().includes(host)) return 45;
  }
  if (matches(query.words, name)) return 40;
  return matches(query.words, `${name} ${site} ${collections[collection][1]}`) ? 20 : 0;
}

export function search(index, text) {
  const query = parseQuery(text);
  const sites = new Map();
  for (const row of index.rows) {
    const points = score(row, query, index.collections);
    if (!points) continue;
    // Records without a site are separate results.
    const key = row[0] || row[2];
    const found = sites.get(key) || { site: row[0], points: 0, bytes: 0, rows: [] };
    found.points = Math.max(found.points, points);
    found.bytes += row[6];
    found.rows.push([points, row]);
    sites.set(key, found);
  }
  const found = [...sites.values()].sort((a, b) => b.points - a.points || b.bytes - a.bytes);
  for (const item of found) item.rows = item.rows.sort((a, b) => b[0] - a[0] || b[1][6] - a[1][6]).map(([, row]) => row);
  const collections = index.collections.filter(([slug, name]) => slug && matches(query.words, name));
  // A link to an account that no record has; a record without an address may still be about it.
  const missing = query.address.includes('/') && PLATFORMS.has(query.host) && found.length > 0 && found[0].points === 100
    ? query.address : '';
  return { found, collections, missing };
}
