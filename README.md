# Kalkulačka ceny nemovitostí

Statická webová kalkulačka, která odhadne orientační prodejní cenu bytu, rodinného domu, chaty / chalupy nebo pozemku v České republice. Odhad vychází z desetitisíců inzerovaných nabídek (Sreality, iDNES Reality) spárovaných s adresami z RÚIAN a z jednoduchého regresního modelu pro velikost a dispozici.

Výsledek je orientační a nenahrazuje znalecký posudek. Podrobnosti a omezení jsou v [docs/dokumentace.md](docs/dokumentace.md).

## Co umí

- 5 kroků: typ nemovitosti, lokalita (obec, ulice, číslo), rozměry, stav a vybavení, výsledek.
- Odhad prodejní ceny, rozmezí a rozpis výpočtu krok po kroku.
- Ukazatel spolehlivosti podle toho, kolik nabídek je v lokalitě k dispozici.
- Praha: základ ceny podle městské části.
- Rozpoznání objektů s evidenčním číslem (rekreační stavby) a nabídka ocenit je jako chatu.
- Žádný backend, žádný build, žádné závislosti. Stránka jen čte JSON soubory.

## Rychlý start

Stránka načítá data přes `fetch`, takže se nedá otevřít přímo ze souboru. Stačí lokální server:

```bash
cd web
python3 -m http.server 8000
```

Potom otevři `http://localhost:8000`.

## Struktura projektu

```text
kalkulacka-nemovitosti/
  web/                      statická aplikace (to se nasazuje)
    index.html              celá aplikace: HTML, CSS i JavaScript
    icons/                  SVG ikony použité v rozhraní
    data/
      model.json            koeficienty regresního modelu
      obce_index.json       mediány cen za m2 podle obcí a segmentů
      casti.json            mediány podle městských částí velkých měst (Praha, Brno, Ostrava…)
      praha_casti.json      (starší) mediány městských částí Prahy
      pozemky_typy.json     mediány pozemků podle typu (okres a ČR)
      adresy/               adresy po obcích (jeden JSON na obec, pro našeptávač)
  scraper/                  příprava dat
    run.mjs                 spouští sběr nabídek mimo n8n (Node 18+)
    slouci_ruian.py         sloučí soubory RÚIAN do jednoho CSV
    sparuj.py               spáruje nabídky s RÚIAN, opraví ceny, spočítá cenu bez provize
    statistiky.py           spočítá přehledové tabulky cen
    build_web_data.py       vygeneruje JSON soubory pro web/data
  n8n-sber-trzni-data.js    sběr nabídek (kód pro n8n Code node, používá ho i run.mjs)
  data/
    ruian_databaze/         sloučená databáze adres (ruian_adresy.csv, mimo git, ~350 MB)
    statistiky/             výstupy statistik (CSV, agregované mediány)
  docs/dokumentace.md       podrobná dokumentace
```

## Jak se data aktualizují

Pořadí kroků:

```bash
# 1. sběr nabídek (Sreality + iDNES), výstup do data/trzni-data/
node scraper/run.mjs

# 2. (jen při nové verzi RÚIAN) stáhnout soubory *_ADR.csv do data/ruian/ a sloučit je
python3 scraper/slouci_ruian.py

# 3. spárování nabídek s RÚIAN, výstup data/trzni-data/nemovitosti_spojene.csv
python3 scraper/sparuj.py

# 4. volitelně: přehledové statistiky
python3 scraper/statistiky.py

# 5. vygenerování dat pro web
python3 scraper/build_web_data.py
```

Python skripty potřebují balíčky z `requirements.txt` (`pip install -r requirements.txt`). Sběr nabídek trvá až několik hodin a portály omezují počet požadavků, proto ho spouštěj jen když je potřeba.

Složky `data/ruian/` a `data/trzni-data/` (surové soubory RÚIAN a surové nabídky z portálů) se do repozitáře neukládají. Hotové agregované výsledky jsou ve `web/data/` a `data/statistiky/`. Pro přegenerování dat je nutné kroky 1 a 3 znovu spustit.

## Důležité upozornění k odhadu

- Ceny vycházejí z inzerovaných nabídek, ne z uskutečněných prodejů. Převod na prodejní cenu dělá plošný koeficient (byty 0,93, domy a chaty 0,91, pozemky 0,92).
- Příplatky za stav, konstrukci, sítě a vybavení jsou expertní odhady, nikoli výsledek statistiky.
- Šířka rozmezí výsledku (zhruba ±18 až ±45 %) se odvíjí od typu nemovitosti a množství dat v lokalitě. Je odhadnutá z malého testu, není změřená na velkém vzorku.
- Nadstandardní nebo netypické nemovitosti (architektonické novostavby, bazény, velké pozemky) mohou být odhadnuty výrazně pod inzerovanou cenou.

## Zdroje dat a licence

- **Adresy:** RÚIAN, Český úřad zeměměřický a katastrální (ČÚZK), otevřená data. Před dalším použitím ověřte aktuální licenční podmínky na stránkách ČÚZK a uveďte zdroj.
- **Ceny:** z veřejných inzerátů na realitních portálech, zpracované do agregovaných mediánů po obcích. V repozitáři nejsou žádné jednotlivé inzeráty ani kontakty na prodejce.
- **Nasazení:** složka `web/` se nasazuje na GitHub Pages přes `.github/workflows/pages.yml` (Settings, Pages, Source: GitHub Actions).
- Kód pro sběr nabídek (`n8n-sber-trzni-data.js`, `scraper/run.mjs`) respektujte podmínky použití portálů a nezatěžujte je. Stránka žádné údaje uživatelů nesbírá ani neodesílá.
