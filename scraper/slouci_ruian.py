# Sloučí data/ruian/*.csv (cp1250, ;) do jednoho UTF-8 CSV + přehled po obcích.
import csv, glob, os, collections
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
out = os.path.join(root, 'data', 'ruian_databaze'); os.makedirs(out, exist_ok=True)
cols = ['kod_adm','kod_obce','obec','kod_momc','momc','kod_obvodu_prahy','obvod_prahy','kod_casti_obce','cast_obce',
        'kod_ulice','ulice','typ_so','cislo_domovni','cislo_orientacni','znak_orientacniho','psc','souradnice_y','souradnice_x','plati_od']
files = sorted(glob.glob(os.path.join(root, 'data', 'ruian', '*_ADR.csv')))
prehled = collections.OrderedDict(); n = 0; bad = []
with open(os.path.join(out, 'ruian_adresy.csv'), 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.writer(fo, delimiter=';'); w.writerow(cols)
    for f in files:
        with open(f, encoding='cp1250', newline='') as fi:
            r = csv.reader(fi, delimiter=';'); next(r)
            for row in r:
                if len(row) != len(cols): bad.append(f); continue
                w.writerow(row); n += 1
                p = prehled.setdefault(row[1], {'obec': row[2], 'adres': 0, 'ulic': set(), 'casti': set(), 'psc': set()})
                p['adres'] += 1; p['ulic'].add(row[9]) if row[9] else None; p['casti'].add(row[7]); p['psc'].add(row[15])
with open(os.path.join(out, 'ruian_prehled_obci.csv'), 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.writer(fo, delimiter=';'); w.writerow(['kod_obce','obec','pocet_adres','pocet_ulic','pocet_casti_obce','pocet_psc'])
    for k, p in sorted(prehled.items(), key=lambda kv: -kv[1]['adres']):
        w.writerow([k, p['obec'], p['adres'], len(p['ulic']), len(p['casti']), len(p['psc'])])
print('soubory', len(files), '| adres', n, '| obci', len(prehled), '| vadne radky', len(bad))
