// Spouští n8n-sber-trzni-data.js mimo n8n (Node 18+). Použití: node scraper/run.mjs [vystupni_slozka]
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const outDir = process.argv[2] || join(root, 'data', 'trzni-data');
mkdirSync(outDir, { recursive: true });

// bez limitu n8n (300 s) – necháme běžet až 3 hodiny
const code = readFileSync(join(root, 'n8n-sber-trzni-data.js'), 'utf8').replace(/const CAS_LIMIT_S = \d+;/, 'const CAS_LIMIT_S = 10800;')
  .replace(/const ZDROJE = \[[^\]]*\];/, `const ZDROJE = ${JSON.stringify((process.env.ZDROJE || 'sreality,idnes').split(','))};`);

let n = 0;
const t0 = Date.now();
const helpers = {
  async httpRequest({ url, qs, headers, timeout, json }) {
    const u = new URL(url);
    for (const [k, v] of Object.entries(qs || {})) u.searchParams.set(k, v);
    const r = await fetch(u, { headers, signal: AbortSignal.timeout(timeout || 20000) });
    if (!r.ok) { const e = new Error(`HTTP ${r.status} ${u}`); e.httpCode = r.status; throw e; }
    if (++n % 100 === 0) console.error(`[${Math.round((Date.now() - t0) / 1000)} s] ${n} požadavků`);
    const body = json ? await r.json() : await r.text();
    const total = json && body.pagination && body.pagination.total;
    if (total > 10000) console.error(`POZOR: ${u.search} má ${total} výsledků (>10000, API jich vydá max 10000)`);
    return body;
  },
};

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const items = await new AsyncFunction(code).call({ helpers });

const data = items.map((i) => i.json);
const info = data.filter((d) => d.zdroj === 'info');
const rows = data.filter((d) => d.zdroj !== 'info');
const stamp = new Date().toISOString().slice(0, 10);
const cols = ['id', 'zdroj', 'kategorie', 'podkategorie', 'obec', 'cast_obce', 'ulice', 'okres', 'cena', 'plocha_m2', 'pozemek_m2', 'cena_m2', 'lat', 'lon', 'realitka', 'inzerent'];
const esc = (v) => (v == null ? '' : /[",;\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
writeFileSync(join(outDir, `trzni-data-${stamp}.csv`), '﻿' + [cols.join(';'), ...rows.map((r) => cols.map((c) => esc(r[c])).join(';'))].join('\n'));
writeFileSync(join(outDir, `trzni-data-${stamp}.json`), JSON.stringify(rows));

const stat = {};
for (const r of rows) { const k = `${r.zdroj}/${r.kategorie}`; stat[k] = (stat[k] || 0) + 1; }
console.error('Hotovo:', rows.length, 'záznamů za', Math.round((Date.now() - t0) / 1000), 's', stat);
if (info.length) console.error('INFO:', JSON.stringify(info[0]));
