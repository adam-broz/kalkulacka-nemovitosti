# Spočítá ceny za m² podle lokalit z data/trzni-data/nemovitosti_spojene.csv -> data/statistiky/*.csv
import os, pandas as pd, numpy as np
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
out = os.path.join(root, 'data', 'statistiky'); os.makedirs(out, exist_ok=True)
df = pd.read_csv(os.path.join(root, 'data', 'trzni-data', 'nemovitosti_spojene.csv'), sep=';', encoding='utf-8-sig', dtype={'kod_obce': str, 'psc': str})
n0 = len(df)
df = df[df['cena_m2'].notna() & (df['cena_m2'] > 0) & df['kod_obce'].notna()].copy()
# odlehlé hodnoty: mimo 0,5.–99,5. percentil ceny za m² v rámci kategorie
lo = df.groupby('kategorie')['cena_m2'].transform(lambda s: s.quantile(0.005))
hi = df.groupby('kategorie')['cena_m2'].transform(lambda s: s.quantile(0.995))
df = df[(df['cena_m2'] >= lo) & (df['cena_m2'] <= hi)]
print(f'použito {len(df)} z {n0} nabídek (bez ceny/plochy/lokality a odlehlých hodnot odstraněno {n0-len(df)})')

def stat(g, sloupec='cena_m2'):
    s = g[sloupec]
    return pd.Series({'pocet': len(s), 'median': s.median(), 'prumer': s.mean(), 'p25': s.quantile(.25), 'p75': s.quantile(.75),
                      'min': s.min(), 'max': s.max(), 'median_plocha_m2': g['plocha_m2'].median(), 'median_cena': g['cena'].median(),
                      'median_bez_provize': g['cena_m2_bez_provize'].median(), 'podil_realitek': g['realitka'].mean()})
def tabulka(klice, nazev, min_n=1):
    t = df.groupby(klice, dropna=False).apply(stat, include_groups=False).reset_index()
    t = t[t['pocet'] >= min_n]
    t[['median', 'prumer', 'p25', 'p75', 'min', 'max', 'median_cena', 'median_bez_provize', 'median_plocha_m2']] = t[['median', 'prumer', 'p25', 'p75', 'min', 'max', 'median_cena', 'median_bez_provize', 'median_plocha_m2']].round(0)
    t['podil_realitek'] = t['podil_realitek'].round(3)
    t.to_csv(os.path.join(out, nazev), sep=';', index=False, encoding='utf-8-sig')
    return t

# okres: odvodit pro každý kód obce nejčastější okres (i pro iDNES záznamy bez okresu)
ok = df[df['okres'].notna()].groupby('kod_obce')['okres'].agg(lambda s: s.value_counts().idxmax())
df['okres'] = df['okres'].fillna(df['kod_obce'].map(ok))
obec_nazev = df.groupby('kod_obce')['obec_ruian'].first()

cr = tabulka(['kategorie'], '01_cr_podle_kategorie.csv')
okr = tabulka(['okres', 'kategorie'], '02_okres_kategorie.csv')
obc = tabulka(['kod_obce', 'obec_ruian', 'kategorie'], '03_obec_kategorie.csv')
byt = tabulka(['okres', 'podkategorie'], '04_okres_dispozice_byty.csv', 5) if False else None
d = df[df['kategorie'] == 'byty']
byt = d.groupby(['okres', 'podkategorie']).apply(stat, include_groups=False).reset_index()
byt = byt[byt['pocet'] >= 5].round({'median': 0, 'prumer': 0, 'p25': 0, 'p75': 0})
byt.to_csv(os.path.join(out, '04_okres_dispozice_byty.csv'), sep=';', index=False, encoding='utf-8-sig')
# městské části (Praha, Brno, Ostrava, Plzeň, ...): část obce z RÚIAN u velkých měst
vel = df[df['obec_ruian'].isin(['Praha', 'Brno', 'Ostrava', 'Plzeň', 'Olomouc', 'Liberec', 'České Budějovice', 'Hradec Králové', 'Pardubice', 'Zlín'])]
cas = vel.groupby(['obec_ruian', 'cast_obce_ruian', 'kategorie']).apply(stat, include_groups=False).reset_index()
cas = cas[cas['pocet'] >= 5].round({'median': 0, 'prumer': 0, 'p25': 0, 'p75': 0})
cas.to_csv(os.path.join(out, '05_mestske_casti.csv'), sep=';', index=False, encoding='utf-8-sig')

# vyhledávací tabulka pro kalkulačku: pro obec × kategorie nejlepší dostupná úroveň (obec, pokud n >= 8, jinak okres, jinak ČR)
MIN_N = 8
okr_i = okr.set_index(['okres', 'kategorie']); cr_i = cr.set_index('kategorie')
obce_okres = df.groupby('kod_obce')['okres'].first()
rad = []
for _, r in obc.iterrows():
    if r['pocet'] >= MIN_N: uroven, src = 'obec', r
    elif (obce_okres.get(r['kod_obce']), r['kategorie']) in okr_i.index and okr_i.loc[(obce_okres[r['kod_obce']], r['kategorie'])]['pocet'] >= MIN_N: uroven, src = 'okres', okr_i.loc[(obce_okres[r['kod_obce']], r['kategorie'])]
    else: uroven, src = 'cr', cr_i.loc[r['kategorie']]
    rad.append({'kod_obce': r['kod_obce'], 'obec': r['obec_ruian'], 'okres': obce_okres.get(r['kod_obce']), 'kategorie': r['kategorie'], 'uroven': uroven,
                'pocet_v_obci': int(r['pocet']), 'median_cena_m2': src['median'], 'p25': src['p25'], 'p75': src['p75'], 'pocet_zdroj': int(src['pocet'])})
pd.DataFrame(rad).to_csv(os.path.join(out, '06_vyhledavaci_tabulka.csv'), sep=';', index=False, encoding='utf-8-sig')
print(cr[['kategorie', 'pocet', 'median', 'p25', 'p75']].to_string(index=False))
print('obec×kategorie:', len(obc), '| s n>=8:', int((obc['pocet'] >= MIN_N).sum()), '| okres×kategorie:', len(okr))
print(okr.sort_values('median', ascending=False).query("kategorie=='byty' and pocet>=30")[['okres', 'pocet', 'median']].head(5).to_string(index=False))
print(okr.sort_values('median').query("kategorie=='byty' and pocet>=30")[['okres', 'pocet', 'median']].head(5).to_string(index=False))

# pozemky: sjednocení typu (Sreality: Bydlení/Pole/Zahrady..., iDNES: stavebního pozemku/pole/lesa/...) – jinak je medián smíchaný z drahých parcel a polí
def typ_pozemku(x):
    x = str(x).lower()
    if 'bydlen' in x or 'stavebn' in x: return 'stavební'
    if 'zahrad' in x: return 'zahrada'
    if 'pole' in x or 'orn' in x or 'orná' in x: return 'pole'
    if 'les' in x: return 'les'
    if 'lou' in x or 'trvaly' in x or 'trval' in x or 'pastv' in x: return 'louka/pastvina'
    if 'komer' in x: return 'komerční'
    return 'ostatní'
pz = df[df['kategorie'] == 'pozemky'].copy(); pz['typ_pozemku'] = pz['podkategorie'].map(typ_pozemku)
pz.groupby('typ_pozemku').apply(stat, include_groups=False).reset_index().round({'median': 0, 'prumer': 0, 'p25': 0, 'p75': 0}).to_csv(os.path.join(out, '07_pozemky_typ_cr.csv'), sep=';', index=False, encoding='utf-8-sig')
g = pz.groupby(['okres', 'typ_pozemku']).apply(stat, include_groups=False).reset_index(); g = g[g['pocet'] >= 5].round({'median': 0, 'prumer': 0, 'p25': 0, 'p75': 0})
g.to_csv(os.path.join(out, '08_pozemky_okres_typ.csv'), sep=';', index=False, encoding='utf-8-sig')
print(pd.read_csv(os.path.join(out, '07_pozemky_typ_cr.csv'), sep=';')[['typ_pozemku', 'pocet', 'median', 'p25', 'p75']].to_string(index=False))
