// Signs x-client-transaction-id by running X's own generator from the live
// x-web bundle under Node + jsdom.
//
// Why: X moved the client from `responsive-web/client-web` (webpack, chunk map
// inline in the HTML) to `x-web/x-web` (Vite, lazily imported chunks). The
// chunk map is gone from the page, so twikit's ondemand.s regex cannot run.
// The generator module is still served, at assets/<hash>.js, reachable by
// reading the entry bundle, so we execute that instead of reimplementing it.
//
// Usage: node sign.mjs <METHOD> <PATH> [<METHOD> <PATH> ...]
//        node sign.mjs --refresh <METHOD> <PATH> ...
// Output: one JSON object per line: {"method","path","txid"} or {"...","error"}
// Exit:   0 all signed, 2 import/load failure, 3 generator not callable.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { JSDOM } from 'jsdom';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const COOKIES = process.env.X_COOKIES || '/Users/nova/.hermes/skills/x-cli/cookies.json';
const CACHE = process.env.X_TXID_PAGE || path.join(HERE, 'page.home.html');
const TTL = Number(process.env.X_TXID_PAGE_TTL ?? 900); // X rotates keys per session, not per request
const ENTRY_DIR = process.env.X_TXID_ENTRY || path.join(HERE, 'entry');

const UA =
  process.env.X_TXID_UA ||
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';

const argv = process.argv.slice(2);
const refresh = argv.includes('--refresh');
const rest = argv.filter((a) => a !== '--refresh');
const pairs = [];
for (let i = 0; i + 1 < rest.length; i += 2) pairs.push([rest[i], rest[i + 1]]);
if (!pairs.length) {
  console.error('usage: node sign.mjs [--refresh] <METHOD> <PATH> ...');
  process.exit(3);
}

function cookieHeader() {
  const raw = JSON.parse(fs.readFileSync(COOKIES, 'utf8'));
  return Object.entries(raw)
    .map(([k, v]) => `${k}=${v && typeof v === 'object' ? v.value : v}`)
    .join('; ');
}

function cacheFresh() {
  try {
    const st = fs.statSync(CACHE);
    // Signing keys are fetched as one client; a page fetched with a different
    // UA is not interchangeable, so the UA is part of the cache identity.
    const stamp = fs.existsSync(`${CACHE}.ua`) ? fs.readFileSync(`${CACHE}.ua`, 'utf8') : '';
    return !refresh && stamp === UA && Date.now() - st.mtimeMs < TTL * 1000;
  } catch {
    return false;
  }
}

async function pageHtml() {
  // A caller that already fetched the page through its own transport can hand
  // it over; signing keys must come from the same client that will post.
  const override = process.env.X_TXID_HTML;
  if (override && fs.existsSync(override)) return fs.readFileSync(override, 'utf8');
  if (cacheFresh()) return fs.readFileSync(CACHE, 'utf8');
  const res = await fetch('https://x.com/home', {
    headers: { 'user-agent': UA, cookie: cookieHeader(), accept: 'text/html' },
    redirect: 'follow',
  });
  const html = await res.text();
  if (res.status !== 200 || html.length < 50000 || !html.includes('twitter-site-verification')) {
    // Keep the old page: a failed fetch must not poison a working cache.
    console.error(`[sign] home fetch unusable: ${res.status} ${html.length}B`);
    if (fs.existsSync(CACHE)) return fs.readFileSync(CACHE, 'utf8');
    process.exit(2);
  }
  fs.mkdirSync(path.dirname(CACHE), { recursive: true });
  fs.writeFileSync(CACHE, html);
  fs.writeFileSync(`${CACHE}.ua`, UA);
  return html;
}

// The bundle names are content-hashed, so they rotate with every deploy. Keep a
// cache keyed by the entry filename and re-download when it changes.
const RESOLVED = path.join(ENTRY_DIR, 'resolved.json');

async function fetchAsset(name, dir) {
  const target = path.join(dir, name);
  if (fs.existsSync(target)) return fs.readFileSync(target, 'utf8');
  const r = await fetch(`https://abs.twimg.com/x-web/x-web/assets/${name}`, { headers: { 'user-agent': UA } });
  if (r.status !== 200) return null;
  const text = await r.text();
  fs.writeFileSync(target, text);
  return text;
}

async function loadBundle(html) {
  fs.mkdirSync(ENTRY_DIR, { recursive: true });
  const entryUrl = (html.match(/https:\/\/abs\.twimg\.com\/x-web\/x-web\/(entry-client-[A-Za-z0-9_-]+\.js)/) || [])[1];
  if (!entryUrl) {
    console.error('[sign] no entry-client bundle in the page');
    process.exit(2);
  }
  const entryName = path.basename(entryUrl);
  const entryPath = path.join(ENTRY_DIR, entryName);
  if (!fs.existsSync(entryPath)) {
    const r = await fetch(`https://abs.twimg.com/x-web/x-web/${entryUrl}`, { headers: { 'user-agent': UA } });
    if (r.status !== 200) {
      console.error(`[sign] entry fetch ${r.status}`);
      process.exit(2);
    }
    fs.writeFileSync(entryPath, await r.text());
  }

  // Resolution is only valid for one entry build, so it is keyed by entry name.
  let resolved = null;
  try {
    const cached = JSON.parse(fs.readFileSync(RESOLVED, 'utf8'));
    if (cached.entry === entryName && cached.gen && fs.existsSync(path.join(ENTRY_DIR, cached.gen))) {
      resolved = cached.gen;
    }
  } catch {
    /* no usable cache */
  }

  if (!resolved) {
    const entry = fs.readFileSync(entryPath, 'utf8');
    // The interceptor lives in an app chunk, not the entry: the entry only lists
    // the asset filenames it can reach. Scan those for the header it produces,
    // then read the generator name out of the lazy import beside it.
    const names = [...new Set([...entry.matchAll(/assets\/([A-Za-z0-9_-]{4,40})/g)].map((m) => m[1]))];
    const HIT = 'x-client-transaction-id';
    const BATCH = 12;
    for (let i = 0; i < names.length && !resolved; i += BATCH) {
      const slice = names.slice(i, i + BATCH);
      const texts = await Promise.all(slice.map((n) => fetchAsset(`${n}.js`, ENTRY_DIR)));
      for (let j = 0; j < slice.length; j += 1) {
        const text = texts[j];
        if (!text || !text.includes(HIT)) continue;
        const m = text.match(/import\(`\.\/([A-Za-z0-9_-]+\.js)`\)\.then\(([A-Za-z_$][\w$]*)=>[^)]*\.default\(\)\)/);
        if (m) {
          resolved = m[1];
          break;
        }
      }
    }
    if (!resolved) {
      console.error('[sign] could not locate the generator chunk through the entry asset list');
      process.exit(2);
    }
    fs.writeFileSync(RESOLVED, JSON.stringify({ entry: entryName, gen: resolved }, null, 2));
  }

  const genSrc = await fetchAsset(resolved, ENTRY_DIR);
  if (!genSrc) {
    console.error(`[sign] generator fetch failed: ${resolved}`);
    process.exit(2);
  }
  // Its only sibling import is the crypto helper; mirror the filename so the
  // relative specifier resolves from the cache dir.
  for (const dep of genSrc.matchAll(/from"\.\/([A-Za-z0-9_-]+\.js)"/g)) {
    if (!(await fetchAsset(dep[1], ENTRY_DIR))) {
      console.error(`[sign] dep fetch failed: ${dep[1]}`);
      process.exit(2);
    }
  }
  return path.join(ENTRY_DIR, resolved);
}

const html = await pageHtml();

const dom = new JSDOM(html, { url: 'https://x.com/home', pretendToBeVisual: true, runScripts: 'outside-only' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.location = dom.window.location;
globalThis.DOMParser = dom.window.DOMParser;
globalThis.Node = dom.window.Node;
globalThis.Element = dom.window.Element;
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.SVGElement = dom.window.SVGElement;
globalThis.localStorage = dom.window.localStorage;
// jsdom's crypto has no subtle; the bundle needs crypto.subtle.digest.
Object.defineProperty(dom.window, 'crypto', { value: globalThis.crypto, configurable: true, writable: true });
for (const [k, v] of Object.entries({ navigator: dom.window.navigator, screen: dom.window.screen })) {
  try {
    Object.defineProperty(globalThis, k, { value: v, configurable: true, writable: true });
  } catch {
    /* read-only in this Node build */
  }
}

const genPath = await loadBundle(html);
let gen;
try {
  const mod = await import(`file://${genPath}`);
  // The default export is a factory. The interceptor calls m.default() and
  // then awaits the result as the signer.
  gen = typeof mod.default === 'function' ? await mod.default() : mod.default;
} catch (e) {
  console.error('[sign] generator import failed:', e?.message ?? e);
  process.exit(2);
}
if (typeof gen !== 'function') {
  console.error('[sign] generator is not callable:', typeof gen);
  process.exit(3);
}

for (const [method, rawPath] of pairs) {
  // The real interceptor strips the query before signing; do the same.
  const p = (rawPath || '').split('?')[0].trim();
  try {
    const txid = await gen(p, method.toUpperCase());
    console.log(JSON.stringify({ method: method.toUpperCase(), path: p, txid }));
  } catch (e) {
    console.log(JSON.stringify({ method, path: p, error: String((e && e.stack) || e).slice(0, 300) }));
  }
}
