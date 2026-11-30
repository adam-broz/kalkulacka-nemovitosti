# Spáruje tržní data (Sreality + iDNES) s databází RÚIAN a spočítá cenu bez provize realitky.
# Použití: scraper/.venv/bin/python scraper/sparuj.py [trzni-data.csv]
import csv, glob, os, re, sys, unicodedata, collections
import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

PROVIZE_PCT = 0.04   # ODHAD: podíl provize realitky v ceně inzerátu (typicky 3–5 %); měň podle potřeby
MAX_VZDALENOST_M = 1500  # dál než tohle od nejbližší adresy RÚIAN už GPS nepovažujeme za spolehlivé

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
vstup = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(root, 'data', 'trzni-data', 'trzni-data-*.csv')))[-1]
ruian = os.path.join(root, 'data', 'ruian_databaze', 'ruian_adresy.csv')
vystup = os.path.join(root, 'data', 'trzni-data', 'nemovitosti_spojene.csv')

def norm(s):
    s = unicodedata.normalize('NFD', s or '')
    return re.sub(r'[^a-z0-9]+', '', ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower())

# ---- RÚIAN ----
kody, obce, casti, ulice, psc, ys, xs = [], [], [], [], [], [], []
with open(ruian, encoding='utf-8-sig', newline='') as f:
    r = csv.DictReader(f, delimiter=';')
    for row in r:
        if not row['souradnice_y'] or not row['souradnice_x']: continue
        kody.append(row['kod_obce']); obce.append(row['obec']); casti.append(row['cast_obce'])
        ulice.append(row['ulice']); psc.append(row['psc'])
        ys.append(float(row['souradnice_y'])); xs.append(float(row['souradnice_x']))
# RÚIAN CSV uvádí Y, X kladně; v EPSG:5514 (S-JTSK/Krovak East North) jsou obě záporné: east = -Y, north = -X
pts = np.column_stack([-np.array(ys), -np.array(xs)])
tree = cKDTree(pts)
print('RÚIAN adres s polohou:', len(pts))

jmeno2kody = collections.defaultdict(set)   # normalizovaný název -> {kod_obce}
kod2obec, kod2stred = {}, {}
sums = collections.defaultdict(lambda: [0.0, 0.0, 0])
for i, k in enumerate(kody):
    jmeno2kody[norm(obce[i])].add(k); kod2obec[k] = obce[i]
    s = sums[k]; s[0] += pts[i, 0]; s[1] += pts[i, 1]; s[2] += 1
to_wgs = Transformer.from_crs('EPSG:5514', 'EPSG:4326', always_xy=True)
to_jtsk = Transformer.from_crs('EPSG:4326', 'EPSG:5514', always_xy=True)
for k, (e, n, c) in sums.items():
    lon, lat = to_wgs.transform(e / c, n / c); kod2stred[k] = (lat, lon)

# ---- nabídky ----
with open(vstup, encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f, delimiter=';'))
print('nabídek:', len(rows), 'ze', vstup)

# 0) oprava iDNES cen: parser slepil cenu celku s cenou za m² ("2 085 000" + "2 342,7" -> 2085000023427).
#    Hledáme rozdělení číslice tak, aby prefix / plocha ≈ zbytek (zbytek může být v Kč/m² ×1, ×10 nebo ×100 kvůli desetinné čárce).
def rozdel(S, plocha):
    s = str(S)
    for i in range(len(s) - 2, 3, -1):
        p, q = int(s[:i]), int(s[i:])
        if q == 0 or p < 1000: continue   # cenu celku pod 150 000 Kč nejdřív správně rozdělíme, teprve potom ji podle zadání vyřadíme
        for f in (1, 10, 100):
            if abs(p / plocha - q / f) <= 0.02 * (q / f) + 1: return p
    return None
opraveno = zahozeno = 0
nove = []
for r in rows:
    if r['zdroj'] == 'idnes' and r['plocha_m2'] and float(r['plocha_m2']) > 0:
        c = int(float(r['cena'])); p = rozdel(c, float(r['plocha_m2']))
        if p is not None and p != c: r['cena'] = str(p); opraveno += 1
        elif c > 2_000_000_000: zahozeno += 1; continue
        if p is not None or c <= 2_000_000_000:
            r['cena_m2'] = str(round(float(r['cena']) / float(r['plocha_m2'])))
    nove.append(r)
pod_limit = sum(1 for r in nove if float(r['cena']) < 150000)
nove = [r for r in nove if float(r['cena']) >= 150000]
rows = nove
print(f'iDNES po opravě: vyřazeno {pod_limit} záznamů s cenou celku pod 150 000 Kč')
print(f'iDNES ceny: opraveno {opraveno}, zahozeno (nepodařilo se rozdělit) {zahozeno}')

# 0b) druhé kolo deduplikace mezi portály (po opravě cen); Sreality má přednost, příznak realitky se zachová
rows.sort(key=lambda r: r['zdroj'] != 'sreality')
videno = {}; bez_dup = []; dup = 0
for r in rows:
    if not r['plocha_m2']: bez_dup.append(r); continue
    k = f"{norm(r['obec'])}_{r['kategorie']}_{round(float(r['plocha_m2']))}_{round(float(r['cena']) / 10000)}"
    if k in videno:
        dup += 1
        if r['realitka'] == 'true': videno[k]['realitka'] = 'true'
        continue
    videno[k] = r; bez_dup.append(r)
rows = bez_dup
print('další duplicity po opravě cen:', dup)

# 1) GPS (Sreality) -> nejbližší adresa RÚIAN
idx = [i for i, r in enumerate(rows) if r['lat'] and r['lon']]
e, n = to_jtsk.transform([float(rows[i]['lon']) for i in idx], [float(rows[i]['lat']) for i in idx])
dist, nn = tree.query(np.column_stack([e, n]))
for j, i in enumerate(idx):
    r = rows[i]
    if dist[j] <= MAX_VZDALENOST_M:
        a = int(nn[j]); r['kod_obce'] = kody[a]; r['obec_ruian'] = obce[a]; r['cast_obce_ruian'] = casti[a]
        r['ulice_ruian'] = ulice[a]; r['psc'] = psc[a]; r['vzdalenost_m'] = round(float(dist[j]))
        r['parovani'] = 'gps'; r['gps_zdroj'] = 'inzerat'

# 2) odvození okresu pro obec (kod_obce -> nejčastější okres ze Sreality) – k rozlišení stejnojmenných obcí
okres_kod = collections.defaultdict(collections.Counter)
for r in rows:
    if r.get('kod_obce') and r['okres']: okres_kod[r['kod_obce']][norm(r['okres'])] += 1
kod2okres = {k: c.most_common(1)[0][0] for k, c in okres_kod.items()}

# 3) bez GPS (iDNES) -> název obce (+ okres)
for r in rows:
    if r.get('kod_obce'): continue
    kand = jmeno2kody.get(norm(r['obec']), set())
    if len(kand) == 1:
        k = next(iter(kand)); r['parovani'] = 'nazev'
    elif len(kand) > 1 and r['okres']:
        sh = [k for k in kand if kod2okres.get(k) == norm(r['okres'])]
        if len(sh) == 1: k = sh[0]; r['parovani'] = 'nazev+okres'
        else: r['parovani'] = 'nejednoznacne'; continue
    elif len(kand) > 1: r['parovani'] = 'nejednoznacne'; continue
    else: r['parovani'] = 'nenalezeno'; continue
    r['kod_obce'] = k; r['obec_ruian'] = kod2obec[k]
    if not r['lat']:
        r['lat'], r['lon'] = kod2stred[k]; r['gps_zdroj'] = 'stred_obce'

# 4) cena bez provize
for r in rows:
    cena = float(r['cena']); real = r['realitka'] == 'true'
    r['provize_pct'] = PROVIZE_PCT if real else 0
    r['cena_bez_provize'] = round(cena * (1 - r['provize_pct']))
    r['cena_m2_bez_provize'] = round(r['cena_bez_provize'] / float(r['plocha_m2'])) if r['plocha_m2'] and float(r['plocha_m2']) > 0 else ''

cols = list(rows[0].keys())
extra = ['kod_obce', 'obec_ruian', 'cast_obce_ruian', 'ulice_ruian', 'psc', 'vzdalenost_m', 'parovani', 'gps_zdroj', 'provize_pct', 'cena_bez_provize', 'cena_m2_bez_provize']
cols = [c for c in cols if c not in extra] + extra
with open(vystup, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=cols, delimiter=';', extrasaction='ignore'); w.writeheader()
    for r in rows: w.writerow({c: r.get(c, '') for c in cols})

c = collections.Counter((r['zdroj'], r.get('parovani', 'bez')) for r in rows)
print('Párování:'); [print(' ', k, v) for k, v in sorted(c.items())]
print('Realitky:', sum(r['realitka'] == 'true' for r in rows), '/', len(rows))
print('Uloženo:', vystup)
