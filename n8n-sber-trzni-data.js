// n8n Code node: Mode = "Run Once for All Items", Language = JavaScript
// Jednorázový sběr tržních dat (prodej) pro trénink cenové kalkulačky – porovnávací metoda.
// Zdroje: sreality.cz + reality.idnes.cz (všechny nabídky, včetně realitek). Jen karty z výpisů, žádné detaily inzerátů.
// Vrací jednu položku na inzerát: { id, zdroj, kategorie, podkategorie, obec, cast_obce, ulice, okres, cena, plocha_m2, pozemek_m2, cena_m2, lat, lon, realitka, inzerent }
// realitka = true, pokud inzeruje realitní kancelář / makléř (Sreality: premise_id; iDNES: uveden inzerent mimo Bezrealitky)

// ---------------- NASTAVENÍ ----------------
const KATEGORIE = ['byty', 'domy', 'pozemky'];
const ZDROJE = ['sreality', 'idnes'];      // které portály stáhnout
const SREALITY_MAX_STRAN = 20;      // max stran po 500 na kraj a kategorii (sreality dovolí jen prvních 10 000 výsledků na dotaz,
                                    // proto se při KRAJ = null prochází všech 14 krajů zvlášť -> pokryje se celá nabídka)
const IDNES_MAX_STRAN = 600;        // pojistka: max stran výpisu iDNES na kraj a kategorii (~25 inzerátů/strana); prochází se až do konce výpisu
const KRAJ = null;                  // null = celá ČR, nebo např. 'praha', 'jihomoravsky', 'stredocesky' ... (výrazně zrychlí)
const CAS_LIMIT_S = 240;            // po této době se běh ukončí a vrátí se, co se stihlo (n8n má výchozí limit 300 s)
const PARALELNE = 6;                // kolik požadavků běží současně (Sreality)
const IDNES_PARALELNE = 3;          // iDNES omezuje (HTTP 429) -> méně souběžně a s pauzou
const IDNES_PAUZA_MS = 300;
const MIN_CENA = 150000;            // nižší cena = nesmysl / aukce / symbolická cena -> vyřadit
// --------------------------------------------

const SR_API = 'https://www.sreality.cz/api/v1/estates/search';
const SR_KAT = { byty: 1, domy: 2, pozemky: 3 };
const ID_KAT = { byty: 'byty', domy: 'domy', pozemky: 'pozemky' };
// ID krajů v API Sreality (ověřeno dotazem na locality.region): 1–9 = jihočeský … zlínský, 10 = Praha, 11 = středočeský, 12 = moravskoslezský, 13 = Vysočina, 14 = jihomoravský
const SR_KRAJE = { praha: 10, stredocesky: 11, jihocesky: 1, plzensky: 2, karlovarsky: 3, ustecky: 4, liberecky: 5, kralovehradecky: 6, pardubicky: 7, olomoucky: 8, zlinsky: 9, moravskoslezsky: 12, vysocina: 13, jihomoravsky: 14 };
const idKraj = (k) => (k === 'praha' ? 'praha' : k === 'vysocina' ? 'kraj-vysocina' : k + '-kraj');
const HEAD = { 'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36' };

const chyby = [];
const drop = { bez_ceny: 0, pod_limit: 0, aukce: 0, duplicita_zdroj: 0, duplicita_portaly: 0 };
const DEADLINE = Date.now() + CAS_LIMIT_S * 1000;
const vyprsel = () => Date.now() > DEADLINE;
const self = this;
async function get(url, qs, json) {
  for (let i = 0; i < 3; i++) {
    try {
      return await self.helpers.httpRequest({ method: 'GET', url, qs, headers: HEAD, timeout: 20000, json: !!json, encoding: json ? undefined : 'text' });
    } catch (e) { if (i === 2) throw e; }
  }
}
async function pool(items, n, fn) { // spouští fn nad items po n souběžně, zachová pořadí
  const res = new Array(items.length);
  let i = 0;
  await Promise.all(Array.from({ length: Math.min(n, items.length) }, async () => {
    while (i < items.length && !vyprsel()) { const k = i++; res[k] = await fn(items[k], k); }
  }));
  return res;
}

/* ---------------- POMOCNÉ FUNKCE ---------------- */
const decode = (s) => s.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#0?39;|&apos;/g, "'").replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
const strip = (s) => decode(s.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>/g, ' ').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim();
const norm = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '');
const num = (s) => parseInt(String(s).replace(/[^\d]/g, ''), 10);

// číslo s mezerami jako oddělovačem tisíců (i nbsp), např. "1 250 m²"; (?<![+\d]) brání spojení s dispozicí "3+1 550 m²"
const PLOCHA_RE = /(?<![+\d])(\d{1,3}(?:[\s ]\d{3})+|\d+)(?:[.,]\d+)?\s*m\s?[²2]/i;
const POZEMEK_RE = /pozemk\w*\s*(?:o\s+(?:v[ýy]m[ěe]ře|velikosti|rozloze)\s+)?(?:o\s+)?(\d{1,3}(?:[\s ]\d{3})+|\d+)(?:[.,]\d+)?\s*m\s?[²2]/i;
const AUKCE_RE = /aukc|dražb|drazb/i;

function parseParams(nazev, kat) {
  let t = nazev || '';
  let pozemek = null;
  if (kat === 'domy') {
    const m = t.match(POZEMEK_RE);
    if (m) { pozemek = num(m[1]); t = t.replace(m[0], ' '); } // pozemek vyříznout, ať se nezamění za užitnou plochu
  }
  const p = t.match(PLOCHA_RE);
  return { plocha: p ? num(p[1]) : null, pozemek };
}

function cleanObec(s) {
  let o = (s || '').split(' - ')[0].trim();         // "Brno - Žabovřesky" -> "Brno"
  o = o.replace(/^Praha\b.*$/i, 'Praha');           // "Praha 5", "Praha-Libeň" -> "Praha"
  return o || null;
}

function parseLokalita(l) { // iDNES: "Ulice, Obec - část, okres Xyz" (části mohou chybět)
  const parts = (l || '').split(',').map((x) => x.trim()).filter(Boolean);
  let okres = null;
  const rest = [];
  for (const p of parts) {
    const m = p.match(/^okres\s+(.+)$/i);
    if (m) okres = m[1]; else rest.push(p);
  }
  return { obec: cleanObec(rest[rest.length - 1]), okres };
}

function podkategorieIdnes(nazev, kat) {
  if (kat === 'byty') return ((nazev || '').match(/\b(\d\s?\+\s?(?:kk|\d)|atypick\w*|garsoni\w*)/i) || [])[1]?.replace(/\s/g, '') || null;
  const m = (nazev || '').replace(/^Prodej\s+/i, '').match(/^([^\d,]+)/);
  return m ? m[1].trim() || null : null;
}

// složí výsledný záznam; vrací null pro nesmyslné ceny a aukce
function zaznam({ id, zdroj, kategorie, podkategorie, obec, cast_obce, ulice, okres, nazev, cena, cena_m2, lat, lon, realitka, inzerent }) {
  if (!cena) { drop.bez_ceny++; return null; }
  if (cena < MIN_CENA) { drop.pod_limit++; return null; }
  if (AUKCE_RE.test(nazev || '')) { drop.aukce++; return null; }
  const { plocha, pozemek } = parseParams(nazev, kategorie);
  const cm2 = cena_m2 || (plocha > 0 ? Math.round(cena / plocha) : null);
  return { _id: zdroj + id, id, zdroj, kategorie, podkategorie: podkategorie || null, obec: obec || null, cast_obce: cast_obce || null, ulice: ulice || null, okres: okres || null,
    cena, plocha_m2: plocha, pozemek_m2: pozemek, cena_m2: cm2, lat: lat ?? null, lon: lon ?? null, realitka: !!realitka, inzerent: inzerent || null };
}

/* ---------------- SREALITY ---------------- */
async function sreality(kat) {
  const LIMIT = 500;
  const MAX_OFFSET = 9500; // API: offset >= 10000 -> 422 too_high_offset
  const regions = KRAJ ? [SR_KRAJE[KRAJ]] : Object.values(SR_KRAJE);
  const results = [];
  for (const region of regions) {
    if (vyprsel()) break;
    const base = { category_type_cb: 1, category_main_cb: SR_KAT[kat], limit: LIMIT, locality_region_id: region };
    const first = await get(SR_API, { ...base, offset: 0 }, true);
    const total = Math.min((first.pagination || {}).total || 0, MAX_OFFSET + LIMIT);
    const pages = Math.min(SREALITY_MAX_STRAN, Math.ceil(total / LIMIT));
    const rest = await pool(Array.from({ length: Math.max(pages - 1, 0) }, (_, i) => (i + 1) * LIMIT), PARALELNE,
      (offset) => get(SR_API, { ...base, offset }, true));
    results.push(...[first, ...rest].flatMap((d) => (d && d.results) || []));
  }
  const out = [];
  const seen = new Set();
  for (const e of results) {
    if (seen.has(e.hash_id)) { drop.duplicita_zdroj++; continue; }
    seen.add(e.hash_id);
    const l = e.locality || {};
    const z = zaznam({
      id: String(e.hash_id), zdroj: 'sreality', kategorie: kat,
      podkategorie: (e.category_sub_cb || {}).name, obec: cleanObec(l.city), cast_obce: l.citypart, ulice: l.street, okres: l.district,
      realitka: !!e.premise_id, inzerent: e.premise_id ? ((e.premise || {}).seo_name || String(e.premise_id)) : null,
      nazev: e.advert_name, cena: e.price_czk ? Math.round(e.price_czk) : null, cena_m2: e.price_czk_m2 || null,
      lat: l.gps_lat, lon: l.gps_lon,
    });
    if (z) out.push(z);
  }
  return out;
}

/* ---------------- iDNES (jen karty z výpisu) ---------------- */
function parseCards(html) {
  const cards = [];
  const re = /<article>([\s\S]*?)<\/article>/g;
  let m;
  while ((m = re.exec(html))) {
    const b = m[1];
    const a = b.match(/<a [^>]*href="(https:\/\/reality\.idnes\.cz\/detail\/[^"]+)"([^>]*)>/);
    if (!a) continue;
    const title = (b.match(/<h2[^>]*>([\s\S]*?)<\/h2>/) || [])[1];
    const info = (b.match(/c-products__info">([\s\S]*?)<\/p>/) || [])[1];
    const price = (b.match(/c-products__price">([\s\S]*?)<\/p>/) || [])[1];
    const priceTxt = price ? strip(price) : '';
    cards.push({
      id: a[1].split('/').filter(Boolean).pop(),
      brand: decode((a[2].match(/data-brand="([^"]*)"/) || [])[1] || ''),
      nazev: title ? strip(title) : '', lokalita: info ? strip(info) : '',
      // pozor: v kartě může být i cena za m² ("2 085 000 Kč 2 342 Kč/m²") -> brát jen první částku před "Kč"
      cena: (priceTxt.match(/(\d[\d\s\u00a0]*)\s*Kč/) || [])[1] ? parseInt(priceTxt.match(/(\d[\d\s\u00a0]*)\s*Kč/)[1].replace(/[^\d]/g, ''), 10) : null,
    });
  }
  return cards;
}

const spi = (ms) => new Promise((r) => setTimeout(r, ms));
// jedna strana výpisu iDNES: vrací { karty } | { konec: true } (404 = za koncem výpisu) | { chyba }; při omezení (429/403/503) čeká a zkouší znovu
async function idnesStrana(base, page) {
  for (let pokus = 1; pokus <= 6; pokus++) {
    try {
      const h = await self.helpers.httpRequest({ method: 'GET', url: base, qs: { page }, headers: HEAD, timeout: 20000, encoding: 'text' });
      return { karty: parseCards(String(h)) };
    } catch (e) {
      const msg = String(e.httpCode || '') + ' ' + String(e.message || '');
      if (/404/.test(msg)) return { konec: true };
      await spi(Math.min(5000 * pokus * pokus, 60000)); // 5 s, 20 s, 45 s, 60 s ... (429 = zpomalit)
      if (pokus === 6) return { chyba: msg.slice(0, 120) };
    }
  }
}

async function idnes(kat) {
  // po krajích (bez kraje iDNES míchá i zahraniční nabídky); strany po dávkách, dokud přibývají nové inzeráty
  const kraje = KRAJ ? [KRAJ] : Object.keys(SR_KRAJE);
  const seen = new Set();
  const out = [];
  for (const kraj of kraje) {
    const base = `https://reality.idnes.cz/s/prodej/${ID_KAT[kat]}/${idKraj(kraj)}/`;
    for (let start = 1; start <= IDNES_MAX_STRAN && !vyprsel(); start += IDNES_PARALELNE) {
      const pages = await pool(Array.from({ length: IDNES_PARALELNE }, (_, i) => start + i), IDNES_PARALELNE, async (page) => { await spi(IDNES_PAUZA_MS); return idnesStrana(base, page); });
      const chyba = pages.find((p) => p && p.chyba);
      if (chyba) { chyby.push(`idnes/${kat}/${kraj} od strany ${start}: ${chyba.chyba}`); break; } // nepovedlo se ani po opakování -> neukončovat potichu, zapsat chybu
      let novych = 0;
      for (const c of pages.flatMap((p) => (p && p.karty) || [])) {
        if (seen.has(c.id)) { drop.duplicita_zdroj++; continue; }
        seen.add(c.id);
        novych++;
        const { obec, okres } = parseLokalita(c.lokalita);
        const z = zaznam({ id: c.id, zdroj: 'idnes', kategorie: kat, podkategorie: podkategorieIdnes(c.nazev, kat), obec, okres, nazev: c.nazev, cena: c.cena, cena_m2: null, lat: null, lon: null,
          realitka: !!c.brand && !/bezrealitky/i.test(c.brand), inzerent: c.brand || null });
        if (z) out.push(z);
      }
      if (!novych) break; // všechny strany za koncem (404) nebo jen opakované inzeráty
    }
  }
  return out;
}

/* ---------------- RUN ---------------- */
const safe = (zdroj, kat, fn) => fn(kat).catch((e) => { chyby.push(`${zdroj}/${kat}: ${e.message}`); return []; });
const parts = await Promise.all(KATEGORIE.flatMap((kat) => [ZDROJE.includes('sreality') && safe('sreality', kat, sreality), ZDROJE.includes('idnes') && safe('idnes', kat, idnes)].filter(Boolean)));

// deduplikace napříč portály; sreality jde první (má GPS), iDNES duplicitu přeskočí
const vsechny = parts.flat().sort((a, b) => (a.zdroj === b.zdroj ? 0 : a.zdroj === 'sreality' ? -1 : 1));
const klice = new Map();
const vysl = [];
for (const r of vsechny) {
  // bez plochy by klíč slučoval nesouvisející inzeráty -> takové záznamy se nededuplikují
  const klic = r.plocha_m2
    ? `${norm(r.obec)}_${r.kategorie}_${Math.round(r.plocha_m2)}_${Math.round(r.cena / 10000)}`
    : `bez-plochy_${r._id}`;
  const prvni = klice.get(klic);
  if (prvni) { drop.duplicita_portaly++; if (r.realitka) prvni.realitka = true; continue; } // duplicitu zahodit, příznak realitky zachovat
  const { _id, ...cisty } = r;
  klice.set(klic, cisty);
  vysl.push({ json: cisty });
}

if (vyprsel()) chyby.push(`Vypršel časový limit ${CAS_LIMIT_S} s, výsledek je jen částečný. Zúži KATEGORIE / nastav KRAJ / sniž *_MAX_STRAN.`);
vysl.push({ json: { zdroj: 'info', chyba: chyby.join(' | ') || null, zahozeno: drop } }); // poslední položka (zdroj === 'info') = chyby a počty zahozených záznamů; před exportem do CSV ji odfiltruj
return vysl;
