# Sestaví kompaktní JSON data pro web/ z nemovitosti_spojene.csv a RÚIAN.
# Výstup: web/data/obce_index.json, praha_casti.json, pozemky_typy.json, model.json, adresy/{kod_obce}.json
import json, os, re, collections
import numpy as np, pandas as pd
from scipy.spatial import cKDTree

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
out = os.path.join(root, 'web', 'data'); os.makedirs(os.path.join(out, 'adresy'), exist_ok=True)
MIN_N = 8          # od kolika nabídek bereme medián obce přímo
MIN_MIX = 3        # 3–7 nabídek: medián obce se zřeďuje okresním (vážený průměr)
PRAHA = '554782'

def typ_pozemku(x):
    x = str(x).lower()
    if 'bydlen' in x or 'stavebn' in x: return 'stavební'
    if 'zahrad' in x: return 'zahrada'
    if 'pole' in x or 'orn' in x: return 'pole'
    if 'les' in x: return 'les'
    if 'lou' in x or 'trval' in x or 'pastv' in x: return 'louka'
    if 'komer' in x: return 'komerční'
    return 'ostatní'
def dispozice(x):
    m = re.match(r'\s*(\d)\s*\+\s*(kk|1)', str(x), re.I)
    if not m: return None
    n = int(m.group(1)); return f'{n}+{m.group(2).lower()}' if n <= 4 else '5+'

# ---------- nabídky ----------
df = pd.read_csv(os.path.join(root, 'data', 'trzni-data', 'nemovitosti_spojene.csv'), sep=';', encoding='utf-8-sig', dtype={'kod_obce': str, 'psc': str}, low_memory=False)
df = df[df['cena_m2'].notna() & (df['cena_m2'] > 0) & df['kod_obce'].notna() & df['plocha_m2'].notna() & (df['plocha_m2'] > 0)].copy()
lo = df.groupby('kategorie')['cena_m2'].transform(lambda s: s.quantile(0.005)); hi = df.groupby('kategorie')['cena_m2'].transform(lambda s: s.quantile(0.995))
df = df[(df['cena_m2'] >= lo) & (df['cena_m2'] <= hi)].copy()
df['typ'] = np.where(df['kategorie'] == 'pozemky', df['podkategorie'].map(typ_pozemku), '')
chata = (df['kategorie'] == 'domy') & df['podkategorie'].fillna('').str.contains(r'chat|chalup', case=False, regex=True)
df['seg'] = np.where(df['kategorie'] == 'pozemky', np.where(df['typ'] == 'stavební', 'pozemky', 'pozemky_jine'), np.where(chata, 'chaty', df['kategorie']))
print('chaty/chalupy:', int(chata.sum()), '| domy:', int((df['seg'] == 'domy').sum()))
print('nabídek pro model:', len(df))

# ---------- RÚIAN ----------
ru = pd.read_csv(os.path.join(root, 'data', 'ruian_databaze', 'ruian_adresy.csv'), sep=';', encoding='utf-8-sig', dtype=str, keep_default_na=False)
ru['e'] = -pd.to_numeric(ru['souradnice_y'], errors='coerce'); ru['n'] = -pd.to_numeric(ru['souradnice_x'], errors='coerce')
obce = ru.groupby('kod_obce').agg(nazev=('obec', 'first'), e=('e', 'mean'), n=('n', 'mean'), adres=('kod_adm', 'size')).reset_index()
print('obcí v RÚIAN:', len(obce))

# okres obce: z nabídek; pro obce bez nabídek hlasování 5 nejbližších obcí se známým okresem
okres = df[df['okres'].notna()].groupby('kod_obce')['okres'].agg(lambda s: s.value_counts().idxmax()).to_dict()
okres[PRAHA] = 'Praha'
mapa = obce.dropna(subset=['e', 'n']).reset_index(drop=True)
znamy = mapa[mapa['kod_obce'].isin(okres)]; tree = cKDTree(znamy[['e', 'n']].values)
_, nn = tree.query(mapa[['e', 'n']].values, k=5)
odhad = set()
for i, row in mapa.iterrows():
    if row['kod_obce'] not in okres:
        okres[row['kod_obce']] = collections.Counter(znamy['kod_obce'].iloc[nn[i]].map(okres)).most_common(1)[0][0]; odhad.add(row['kod_obce'])
df['okres_n'] = df['kod_obce'].map(okres)
print('obcí s okresem odhadnutým z okolí:', len(odhad))

# ---------- mediány ----------
def med(g): return g.groupby(['seg']).cena_m2.agg(['median', 'size'])
cr = {s: (v['median'], int(v['size'])) for s, v in med(df).iterrows()}
ok = df.groupby(['okres_n', 'seg']).cena_m2.agg(['median', 'size'])
ob = df.groupby(['kod_obce', 'seg']).cena_m2.agg(['median', 'size'])
SEGS = [('b', 'byty'), ('d', 'domy'), ('p', 'pozemky'), ('c', 'chaty')]
def odhad_seg(kod, ok_name, seg):
    # vrací [medián Kč/m², úroveň 0 obec / 1 zřeďováno okresem / 2 okres / 3 celá ČR, počet nabídek v obci]
    if (ok_name, seg) in ok.index and ok.loc[(ok_name, seg), 'size'] >= MIN_N: base, lv = ok.loc[(ok_name, seg), 'median'], 2
    else: base, lv = cr[seg][0], 3
    n = int(ob.loc[(kod, seg), 'size']) if (kod, seg) in ob.index else 0
    m = ob.loc[(kod, seg), 'median'] if n else None
    if n >= MIN_N: return [round(m), 0, n]
    if n >= MIN_MIX: return [round((n * m + MIN_N * base) / (n + MIN_N)), 1, n]
    return [round(base), lv, n]

index = []
for _, r in obce.iterrows():
    k = r['kod_obce']; o = okres.get(k, '')
    e = {'k': k, 'n': r['nazev'], 'o': o, 'a': int(r['adres'])}
    for key, seg in SEGS: e[key] = odhad_seg(k, o, seg)
    if k in odhad: e['x'] = 1   # okres odhadnut z okolních obcí
    index.append(e)
index.sort(key=lambda e: e['n'])
json.dump({'cr': {k: round(v[0]) for k, v in cr.items()}, 'obce': index}, open(os.path.join(out, 'obce_index.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

# ---------- pozemky podle typu (okres + ČR) ----------
pz = df[df['kategorie'] == 'pozemky']
typy = {'cr': {t: [round(g.cena_m2.median()), len(g)] for t, g in pz.groupby('typ')}, 'okres': {}}
for (o, t), g in pz.groupby(['okres_n', 'typ']):
    if len(g) >= 5: typy['okres'].setdefault(o, {})[t] = [round(g.cena_m2.median()), len(g)]
json.dump(typy, open(os.path.join(out, 'pozemky_typy.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

# ---------- Praha: městské části ----------
casti = {}
pr = df[df['kod_obce'] == PRAHA]
for (c, seg), g in pr.groupby(['cast_obce_ruian', 'seg']):
    if len(g) >= 5 and isinstance(c, str):
        casti.setdefault(c, {})[{'byty': 'b', 'domy': 'd', 'pozemky': 'p'}.get(seg, seg)] = [round(g.cena_m2.median()), len(g)]
json.dump(casti, open(os.path.join(out, 'praha_casti.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('částí Prahy s daty:', len(casti))

# ---------- městské části velkých měst (obce s >= 300 nabídkami): casti.json {kod_obce: {část: {b|d|p|c: [medián, n]}}} ----------
vel = df['kod_obce'].value_counts(); vel = vel[vel >= 300].index
mc = {}
for kod in vel:
    g = df[df['kod_obce'] == kod]
    for (c, seg), gg in g.groupby(['cast_obce_ruian', 'seg']):
        if len(gg) >= 8 and isinstance(c, str) and seg in ('byty', 'domy', 'pozemky', 'chaty'):
            mc.setdefault(kod, {}).setdefault(c, {})[{'byty': 'b', 'domy': 'd', 'pozemky': 'p', 'chaty': 'c'}[seg]] = [round(gg.cena_m2.median()), len(gg)]
json.dump(mc, open(os.path.join(out, 'casti.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('města s částmi:', {k: len(v) for k, v in mc.items()})

# ---------- model: elasticity a dispozice (fixní efekty okresů) ----------
def within(d, cols):
    return d[cols] - d.groupby('okres_n')[cols].transform('mean')
model = {}
b = df[df['seg'] == 'byty'].copy(); b['disp'] = b['podkategorie'].map(dispozice); b = b[b['disp'].notna()]
b['ly'] = np.log(b['cena_m2']); b['lp'] = np.log(b['plocha_m2'])
dums = ['1+kk', '1+1', '2+kk', '2+1', '3+1', '4+kk', '4+1', '5+']   # základ 3+kk
for dd in dums: b['d_' + dd] = (b['disp'] == dd).astype(float)
X = within(b, ['lp'] + ['d_' + x for x in dums]); y = within(b, ['ly'])['ly']
beta = np.linalg.lstsq(X.values, y.values, rcond=None)[0]
bm = {'ref': float(b['plocha_m2'].median()), 'beta': float(np.clip(beta[0], -0.4, 0.0)), 'disp': {'3+kk': 1.0}}
for dd, c in zip(dums, beta[1:]): bm['disp'][dd] = float(np.sqrt(np.clip(np.exp(c), 0.85, 1.15)))   # zmírněno odmocninou: dispozice je částečně zástupná za panel/stáří, které volí uživatel zvlášť
model['byty'] = bm
d = df[(df['seg'] == 'domy') & df['pozemek_m2'].notna() & (df['pozemek_m2'] > 0)].copy()
d['ly'] = np.log(d['cena_m2']); d['lp'] = np.log(d['plocha_m2']); d['lz'] = np.log(d['pozemek_m2'])
bd = np.linalg.lstsq(within(d, ['lp', 'lz']).values, within(d, ['ly'])['ly'].values, rcond=None)[0]
model['domy'] = {'ref': float(df[df['seg'] == 'domy']['plocha_m2'].median()), 'beta': float(np.clip(bd[0], -0.5, 0.0)),
                 'ref_pozemek': float(d['pozemek_m2'].median()), 'gamma': float(np.clip(bd[1], -0.1, 0.3))}
c = df[(df['seg'] == 'chaty') & df['pozemek_m2'].notna() & (df['pozemek_m2'] > 0)].copy()
c['ly'] = np.log(c['cena_m2']); c['lp'] = np.log(c['plocha_m2']); c['lz'] = np.log(c['pozemek_m2'])
bc = np.linalg.lstsq(within(c, ['lp', 'lz']).values, within(c, ['ly'])['ly'].values, rcond=None)[0]
model['chaty'] = {'ref': float(df[df['seg'] == 'chaty']['plocha_m2'].median()), 'beta': float(np.clip(bc[0], -0.5, 0.0)),
                  'ref_pozemek': float(c['pozemek_m2'].median()), 'gamma': float(np.clip(bc[1], -0.1, 0.3)), 'n': int(len(df[df['seg'] == 'chaty']))}
p = df[df['seg'] == 'pozemky'].copy(); p['ly'] = np.log(p['cena_m2']); p['lp'] = np.log(p['plocha_m2'])
bp = np.linalg.lstsq(within(p, ['lp']).values, within(p, ['ly'])['ly'].values, rcond=None)[0]
model['pozemky'] = {'ref': float(p['plocha_m2'].median()), 'beta': float(np.clip(bp[0], -0.6, 0.0))}
json.dump(model, open(os.path.join(out, 'model.json'), 'w'), indent=1)
print(json.dumps(model, indent=1))

# ---------- adresy po obcích ----------
def cislo(r):
    s = ('ev.' if r.typ_so.startswith('č.ev') else '') + r.cislo_domovni
    o = r.cislo_orientacni + r.znak_orientacniho
    return s + ('/' + o if o else '')
cnt = 0
for kod, g in ru.groupby('kod_obce'):
    cn = sorted(set(g['cast_obce'])); ci = {c: i for i, c in enumerate(cn)}
    ul = collections.defaultdict(set)
    for r in g.itertuples():
        ul[r.ulice].add((cislo(r), ci[r.cast_obce]))
    def klic(t):
        m = re.match(r'(?:ev\.)?(\d+)', t[0]); return (t[0].startswith('ev.'), int(m.group(1)) if m else 0, t[0])
    data = {'c': cn, 'u': [[u, [list(x) for x in sorted(v, key=klic)]] for u, v in sorted(ul.items())]}
    json.dump(data, open(os.path.join(out, 'adresy', f'{kod}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); cnt += 1
print('adresních souborů:', cnt)
