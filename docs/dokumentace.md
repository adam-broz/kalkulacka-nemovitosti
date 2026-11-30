# Dokumentace

Tento dokument popisuje, odkud se berou data, jak se z nich staví model a jak kalkulačka počítá výsledek. Rychlý přehled je v [README.md](../README.md).

## 1. Přehled architektury

```text
sběr nabídek  ->  sloučení RÚIAN  ->  spárování  ->  statistiky / build  ->  web/data/*.json  ->  web/index.html
(run.mjs)         (slouci_ruian)      (sparuj)       (build_web_data)
```

- **Data se připravují offline** Python a Node skripty ve složce `scraper/`.
- **Web je čistě statický.** Soubor `web/index.html` obsahuje celou aplikaci (HTML, CSS i JavaScript) a při startu načítá JSON soubory ze `web/data/`. Výpočet běží v prohlížeči, nic se neposílá na server.
- Soubory ve `web/data/adresy/` se načítají až po výběru obce.

## 2. Zdroje dat

| Zdroj | Co obsahuje | Jak se získává |
| --- | --- | --- |
| Sreality | inzeráty na prodej (byty, domy, pozemky), s GPS | `n8n-sber-trzni-data.js` / `scraper/run.mjs` |
| iDNES Reality | inzeráty na prodej, bez GPS | stejný skript |
| RÚIAN | adresní místa (obec, část obce, ulice, čísla, souřadnice) | soubory `*_ADR.csv` z ČÚZK (po sloučení jen `data/ruian_databaze/ruian_adresy.csv`, mimo git) |

Sběr bere jen karty z výpisů, ne detaily inzerátů. U každého inzerátu se ukládá: `id, zdroj, kategorie, podkategorie, obec, cast_obce, ulice, okres, cena, plocha_m2, pozemek_m2, cena_m2, lat, lon, realitka, inzerent`. Pole `realitka` je `true`, pokud inzeruje realitní kancelář nebo makléř.

Nastavení sběru (kategorie, zdroje, kraj, limity) je na začátku `n8n-sber-trzni-data.js`. `run.mjs` ho spouští mimo n8n, zvedá časový limit na 3 hodiny a umožňuje zdroje zadat proměnnou prostředí `ZDROJE` (například `ZDROJE=sreality node scraper/run.mjs`).

## 3. Zpracování dat

### 3.1 `slouci_ruian.py`

Sloučí soubory `*_ADR.csv` z ČÚZK (po sloučení jen `data/ruian_databaze/ruian_adresy.csv`, mimo git) (kódování cp1250, oddělovač `;`) do jednoho UTF-8 souboru `data/ruian_databaze/ruian_adresy.csv` a vytvoří přehled po obcích `ruian_prehled_obci.csv`.

### 3.2 `sparuj.py`

Připojí k nabídkám kód obce a adresu z RÚIAN a vyčistí ceny:

1. **Oprava cen z iDNES.** Parser občas slepí cenu celku s cenou za m2. Skript hledá rozdělení číslic tak, aby sedělo na plochu, a nepodařené záznamy zahodí.
2. **Deduplikace mezi portály.** Klíč je obec, kategorie, plocha a cena zaokrouhlená na 10 000 Kč. Sreality má přednost a příznak `realitka` se zachová.
3. **Párování přes GPS** (Sreality): nejbližší adresa RÚIAN do 1 500 m (souřadnice se převádějí do S-JTSK).
4. **Párování přes název obce** (iDNES), při shodě názvů se rozlišuje okresem. Nejednoznačné nebo nenalezené záznamy bez kódu obce se dál nepoužijí.
5. **Cena bez provize.** U inzerátů od realitek se odečítá `PROVIZE_PCT = 4 %` (jde o odhad, běžně 3 až 5 %). Vznikají sloupce `cena_bez_provize` a `cena_m2_bez_provize`.

Výstup je `data/trzni-data/nemovitosti_spojene.csv`.

### 3.3 `statistiky.py`

Z výstupu spárování spočítá přehledové tabulky do `data/statistiky/*.csv` (ČR, okresy, obce, dispozice bytů, městské části, typy pozemků). Odlehlé hodnoty (mimo 0,5. až 99,5. percentil ceny za m2 v rámci kategorie) se vyřadí.

### 3.4 `build_web_data.py`

Vytvoří všechna data pro web. Jádrem je výběr základní ceny za m2.

**Segmenty:** `byty`, `domy`, `chaty` (domy s podkategorií chata nebo chalupa), `pozemky` (stavební) a `pozemky_jine` (ostatní typy pozemků).

**Základ ceny za m2 pro obec** (`obce_index.json`, u každého segmentu pole `[cena, úroveň, počet nabídek]`):

| Počet nabídek v obci | Použitá hodnota | Úroveň |
| --- | --- | --- |
| 8 a více | medián obce | 0 |
| 3 až 7 | vážený průměr mediánu obce a okresu: `(n * obec + 8 * okres) / (n + 8)` | 1 |
| méně než 3, okres má aspoň 8 nabídek | medián okresu | 2 |
| jinak | medián ČR | 3 |

Okres obce se bere z nabídek. U obcí bez nabídek se určí hlasováním 5 nejbližších obcí se známým okresem (takové obce mají v indexu příznak `x`).

**Praha** (`praha_casti.json`): medián podle městské části, pokud je v ní aspoň 5 nabídek daného segmentu.

**Pozemky jiného typu než stavební** (`pozemky_typy.json`): medián podle typu pozemku v okrese (aspoň 5 nabídek), jinak za ČR.

**Model** (`model.json`): regrese logaritmu ceny za m2 s fixními efekty okresů.

- `beta`: elasticita ceny za m2 na velikosti (log plochy). Je omezena na rozumný rozsah (byty od -0,4 do 0, domy a chaty od -0,5 do 0, pozemky od -0,6 do 0).
- `gamma`: elasticita na velikosti pozemku u domů a chat (omezena na -0,1 až 0,3). Web ji v aktuálním výpočtu nepoužívá, pozemek se řeší samostatně (viz 4.3).
- `ref`, `ref_pozemek`: referenční (mediánová) plocha a pozemek.
- `disp` (jen byty): koeficienty dispozic proti 3+kk, zmírněné odmocninou, protože dispozice částečně zastupuje panel nebo stáří domu, které uživatel zadává zvlášť.

## 4. Jak web počítá odhad

Výpočet je funkce `spocti()` v `web/index.html`. Postup:

### 4.1 Základ

`základ = medián Kč/m2 v lokalitě * plocha`

Medián se vybere funkcí `zaklad()` podle tabulky v 3.4. U bytů se později přičítá hodnota balkonu nebo terasy (až 40 m2, počítá se 35 % plochy, v cenovém rozpisu je to samostatný řádek).

### 4.2 Velikost a dispozice

`koeficient velikosti = (plocha / ref) ^ beta`, omezeno na 0,7 až 1,35 (u pozemků 0,5 až 1,35). U bytů se násobí koeficientem dispozice z `model.json`.

### 4.3 Pozemek (domy a chaty)

Medián ceny domu už obsahuje typický pozemek, proto se počítá jen rozdíl proti typické velikosti (`ref_pozemek`).

- Efektivní plocha je degresivní: do 800 m2 plná, 800 až 2 000 m2 se počítá 40 %, nad 2 000 m2 15 %.
- Větší pozemek: přírůstek `(efekt(pozemek) - efekt(typický)) * koeficient charakteru * cena pozemku za m2`, nikdy záporný. Cena pozemku je medián stavebních pozemků v obci (minimálně 300 Kč/m2).
- Menší pozemek: odečte se chybějící část a mírná srážka za charakter (svah 5 %, les 10 %).
- Celková úprava je omezena na -10 % až +60 % mezisoučtu.
- Charakter pozemku: běžná zahrada 1,0, svah 0,8, lesní nebo neoplocený 0,3.

### 4.4 Byty: podlaží

Přízemí 0,94. Čtvrté patro a výš bez výtahu 0,96.

### 4.5 Stav, konstrukce, sítě, vybavení

Koeficienty se násobí.

| Položka | Hodnoty |
| --- | --- |
| Stav | novostavba 1,12; po rekonstrukci 1,06; dobrý stav 1,0; před rekonstrukcí 0,85 |
| Konstrukce byty | cihla 1,0; panel 0,94 |
| Konstrukce domy | zděná 1,0; dřevostavba nebo montovaná 0,9 |
| Konstrukce chaty | dřevostavba 1,0; zděná 1,05 |
| Chybí vodovod / příjezd / kanalizace (domy, pozemky) | 0,87 / 0,82 / 0,90 |
| Chybí vodovod / příjezd / kanalizace (chaty) | 0,92 / 0,88 / 0,98 |
| Bonusy byty | výtah 1,03; sklep 1,01; garáž 1,04; zateplení 1,02 |
| Bonusy domy a chaty | tepelné čerpadlo nebo FVE 1,065; bazén 1,04; garáž 1,03 |

U chat je celková srážka omezena stropem: nejnižší koeficient 0,75 (před rekonstrukcí 0,65).

### 4.6 Převod na prodejní cenu a rozmezí

`prodejní cena = mezisoučet * koeficient`

| Typ | Koeficient |
| --- | --- |
| byty | 0,93 |
| domy | 0,91 |
| chaty | 0,91 |
| pozemky | 0,92 |

Rozmezí je `prodejní cena * (1 plus mínus 0,045)`.

### 4.7 Spolehlivost

| Podmínka | Štítek |
| --- | --- |
| úroveň 0 a aspoň 8 nabídek | vysoká |
| úroveň 1 | střední |
| úroveň 2 | střední až nižší |
| úroveň 3 | nízká |

### 4.8 Omezení vstupů

Povolená plocha: byty 10 až 500 m2, domy 20 až 1 500 m2, chaty 10 až 600 m2, pozemky 20 až 5 000 000 m2.

## 5. Struktura dat ve `web/data`

| Soubor | Obsah |
| --- | --- |
| `obce_index.json` | `{ cr: { segment: medián }, obce: [ { k: kód, n: název, o: okres, a: počet adres, b/d/p/c: [cena, úroveň, počet], x: 1 } ] }` |
| `praha_casti.json` | `{ "Praha 5": { b: [cena, počet], d: [...], p: [...] } }` |
| `pozemky_typy.json` | `{ cr: { typ: [cena, počet] }, okres: { "okres": { typ: [cena, počet] } } }` |
| `model.json` | viz 3.4 |
| `adresy/{kód_obce}.json` | `{ c: [části obce], u: [ [ulice, [ [číslo, index části], ... ] ], ... ] }`. Čísla evidenční mají předponu `ev.` |

## 6. Známá omezení

- **Inzerované ceny.** Model nezná skutečné prodejní ceny. Koeficient 0,91 až 0,93 je plošná sleva z vyjednávání.
- **Provize.** Základní ceny za m2 v `build_web_data.py` se počítají z `cena_m2` (včetně případné provize). Sloupec `cena_m2_bez_provize` vzniká v `sparuj.py` a využívá ho jen `statistiky.py`. Procento provize je odhad.
- **Ruční koeficienty.** Stav, konstrukce, sítě, vybavení, charakter pozemku a podlaží jsou expertní odhady, ne výsledek statistiky.
- **Rozmezí.** Šířka (±18 až ±45 %) se odvíjí od typu a množství dat v lokalitě. Není změřená na velkém vzorku.
- **Netypické nemovitosti.** Architektonické novostavby, domy s bazénem nebo velkým pozemkem a nadstandardně vybavené nemovitosti mohou být odhadnuty výrazně pod inzerovanou cenou.
- **Chybějící surová data.** Složka `data/trzni-data/` s nabídkami a spárovaným souborem v projektu aktuálně není, takže se nedají znovu postavit data pro web ani zpětně otestovat přesnost modelu, dokud se sběr nespustí znovu.
- **Soukromí.** Formulář pro zpětnou vazbu byl z aplikace odstraněn. Aplikace nic neukládá ani neodesílá.

## 7. Jak upravit model

- **Koeficienty a rozmezí:** konstanty na začátku skriptu v `web/index.html` (`KOEF`, `ROZPETI`, `STAV`, `KONSTR`, `BONUS`, `PODLAZI` a další).
- **Mediány a regrese:** `scraper/build_web_data.py`, poté ho znovu spustit.
- **Procento provize:** `PROVIZE_PCT` v `scraper/sparuj.py`.
- **Ikony:** používají se SVG z knihovny ikon, do projektu se kopírují do `web/icons/`. V projektu se nepoužívají emoji.

## 8. Doporučené vylepšení

1. Zpětný test (leave-one-out) na nabídkách a rozmezí odvozené z empirických chyb místo pevných plus mínus 4,5 %.
2. Ruční příplatky odhadnout z dat, pokud jsou příznaky (novostavba, bazén) k dispozici.
3. Základ ceny z nejbližších srovnatelných nabídek místo mediánu obce nebo okresu.
4. Zobrazovat u výsledku několik nejbližších srovnatelných nabídek.
