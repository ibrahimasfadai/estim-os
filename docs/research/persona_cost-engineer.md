# Cost-engineer review of the Estim demo prototype (Mon 2026-12-07)

**Persona:** kalkylingenjör / kostnadsgranskare (cost engineer / bid auditor). I am a buyer who has to sign off on a bid.

## 0. What I checked myself

Everything was read-only. I did not open `test-sealed/`, ran no pipeline and wrote no files.

Nine findings shape the advice below:

1. **HSB Brf Opalen is the "~240 flats" stambyte, not Baggen.**
   - Baggen has 82 flats and no answer key: project.json says "No Volt calculation, offer or filled-in bid form exists".
   - Opalen has Volt's offer 261: `/Users/ibrahimasfadai/estim-os-data/projects/hsb-opalen/estimate/Offert.pdf`, 11 pages, version 1, status "Sparad".
   - It is priced as 9 package lines, totalling **19 100 000 kr exkl. moms**, which is **79 583 kr per flat**:

| Line | Qty | Unit price (kr) | Total (kr) |
|---|---|---|---|
| Centraler i lägenheter | 240 | 5 000 | 1 200 000 |
| Stigare med montageplåt och kabel i trh | 240 | 6 500 | 1 560 000 |
| Projektering | 240 | 1 500 | 360 000 |
| Elinstallationer i lägenheter | 240 | 39 000 | 9 360 000 |
| Golvvärme | 260 | 5 500 | 1 430 000 |
| Downlights badrum | 260 | 3 000 | 780 000 |
| Serviscentraler / tvättstugecentral / fastighetscentral | 5 | 170 000 | 850 000 |
| IMD | 240 | 2 500 | 600 000 |
| Belysning trapphus, källare, tvättstuga | 800 | 3 700 | 2 960 000 |

   - The lines add up to 19.1 Mkr exactly.
   - It also has an á-prislista: vägguttag 2 500, strömställare 1 000, belysningspunkt 3 000, dimmer 2 000, ny gruppledning 4 000, spisomkoppling 1 000, kabelreparation 5 000, DCL 300 kr.
   - The offer is to JWD and states "Omvänd betalningsskyldighet gäller".

2. **Volt's own Opalen offer has things to audit.**
   - Section 13 lists "Belysning i allmänna utrymmen" under "Separat prissatta optioner". Yet 2.96 Mkr of general-area lighting is inside the anbudsbelopp. That is either a double entry or a scope ambiguity.
   - There is no etablering or risk line, even though AF has vite (penalties) per stam.
   - Status is "Sparad", so it may not be the version Volt actually submitted.

3. **The Opalen AF terms are good material for risk in kronor.** File: `projects/hsb-opalen/tender/00001. HSB/AF_ABT06-Opalen.pdf`.
   - AFD.511: "Vite per påbörjad vecka är 35000 SEK ex moms", applied per stam.
   - AFD.23: an ÄTA (change order) not reported by the next byggmöte "anses… ingår i kontraktssumman".
   - AFD.471: 5-year guarantee.
   - AFD.611: påslag 8a as stated in the bid; "Ersättning för pkt 8b utgår ej".
   - AFD.614: fixed price without indexation.
   - AFD.132: working hours 07–17. AFD.133: residents stay in their flats (kvarboende).

4. **Opalen's E63 sheets are vector with a text layer, so counts are possible tonight.**
   - Luminaire tags counted from the text layer of 14 sheets: L3i 228, L1t 153, L5v 72, L2t 58, L1v 30, L6v 19, L6t 18.
   - E63-1-302 returns no tags; it contains only a logo image. That is an honest gap to show.
   - The Armaturförteckning (`Bilaga 2`) uses the codes **D1t…D6v** while the drawings use **L1t…L6v**. Showing that mismatch is a good demo moment.
   - The typplan sheets are titled "Typplan 11-15", so the count per sheet needs a floor multiplier before it can be compared with Volt's 800 / 260. INFERRED; it must be hand-checked first.

5. **Kv Venus (the balcony case) breaks down exactly.** Volt Opt1 is 5 625 984 kr:

| Line | Calculation | kr |
|---|---|---|
| Arbete | 4 h/lgh × 704 × 620 kr/h | 1 745 920 |
| Projektering | lump sum | 120 000 |
| FM (fixings) | 300 kr × 704 | 211 200 |
| **Relationsritningar** | 3 000 kr × 704 | **2 112 000 (37.5 % of the option)** |
| Material | sum of article rows | 1 436 864 |

   - The same 2.44 Mkr of contractor-added rows repeats in every option.

6. **The real engine output for Venus is not demo-safe.** File: `/Users/ibrahimasfadai/Documents/estim-v2/workspace/private/runs/venus_dev_2/estimate.json` and `gate.json`.
   - The gate has `pass:false` (identities "I4 1, I7 3"; I10b 143).
   - Package P10 has **negative hours** (−176.8 h in O3).
   - O5, O6 and O5+O6 have the identical total 6 182 673 kr.
   - The engine's "O2 = Option 1 (Meteorvägen)" comes to 20.4 Mkr against Volt's 5.6 Mkr.
   - The BASE range is 1.72–5.84 Mkr, i.e. −45 %/+85 %.
   - Setup and contingency are 0, and `model_share_pct` is 100.
   - **Do not show any of this tomorrow.**

7. **Karolinagården: the real bridge works and the prototype's explanation is wrong.**
   - Volt's Offert 198 gives arbete 53 000 + material 235 900 = 288 900 kr **inkl. moms**. Exkl. moms that is 42 400 + 188 720 = 231 120.
   - The prototype gives 57 520 + 197 827 + 17 874 (etablering 2 % + oförutsett 5 %) = 273 221 exkl. moms.
   - Bridge: 231 120 → +15 120 arbete → +9 107 material → +17 874 eta/ofo → 273 221. That adds up exactly.
   - The code attributes the gap to the cable schablon, but that explains only about 9.4 k of the 42 k.
   - Karolinagården has **no tender**. The "FFU" is Volt's own offer, so a comparison against Volt is circular as a reading test.

8. **Baggen's bid form** (`Anbudsformulär Baggen 250918.pdf`) asks for:
   - one lump sum;
   - "Färdigställande tid, antal produktionsveckor per etapp";
   - "Elektriker kr/tim" and "Brandtätare kr/tim";
   - "Påslag i procent… punkt 8a / 8b i ABT 06 kap 6 § 9".
   - The prototype fills none of these.

9. **LSS Vallentuna has the only real row-level Wikells calculation** (`projects/lss-vallentuna-berga/estimate/Kalkyl Wikells.pdf`, 10 pages).
   - Chapter totals: 1 Lägenheter 553 940, 2 Allmänna 71 766, 3 Kontor 111 505, 7 Vård 86 517, 10 Ledningar 101 095, 18 Kraftförsörjning 293 873. Total 1 218 700 exkl. moms.
   - It uses typrum rows, e.g. "4.002 Kök (mindre) 6 st, 8 515,37 kr, 15,85 tim/enh".
   - It is the best case for reconciling norms and unit prices, but its tender side is thin.

---

## A. What I need to SEE in 20–30 minutes (ranked)

1. **Pull one thread from total to source, live, in under 2 minutes.**
   - The path: Anbudssumma → section → post → formula ("240 lgh × 39 000" or "82 lgh × 7,16 h") → quantity source box on the page or drawing → norm source (ATL/Sektionsdata code, or "provisorisk schablon") → price source (rabattbrev/netto, or "provisoriskt").
   - *Why:* if I can't audit one number, I can't sign any of them. Today the chain stops at hours because PR=false hides kronor.

2. **A variance bridge against a real Volt offer, split into scope and price.**
   - Show a waterfall plus a post-to-post mapping table with a "gap type" per row: Omfattning saknas/extra (scope), Mängd, Norm h/enh, Timpris, Materialnetto, Påslag/eta/risk, Moms/presentation.
   - *Why:* this is the job I do, and no competitor has it: Brickanta has no numbers, Stiimo has no reconciliation, Accubid only compares versions.
   - The only honest place to show it is on a job with an answer key: Karolinagården, Venus, Opalen or LSS. Baggen has none.

3. **Coverage: what was read and what was not.**
   - Pages read against pages in the full FFU.
   - Documents the AF/handlingsförteckning promises against those received.
   - Paragraphs not reviewed (Kravkontroll admits "Inte genomgångna: AF, Rambeskrivning bygg och VVS").
   - *Why:* a silent omission costs more than a wrong unit price.

4. **AF risk in kronor, each with a disposition.**
   - Disposition means one of: in the price, reservation, question, or accepted.
   - *Why:* a flat 5 % oförutsett next to unpriced H-risks such as Baggen's etappvite of 3 500 kr/lgh/vecka or Opalen's 35 000 kr/vecka per stam cannot be signed.

5. **Confidence expressed as money.**
   - Share of the total resting on Antagen/schablon.
   - A range for each status, and the top 10 posts by kr × uncertainty.
   - Baggen today: 34.6 % of hours are Antagen and 3.1 % are schablon, so 37.7 % of hours have no document-backed quantity. Say that out loud.

6. **Price build-up I control.**
   - Inputs: timpris, rabattbrev/netto, påslag, etablering, risk, vinst/TB.
   - The estimator types their rate and the total moves. This is the most convincing honest moment available.

7. **Benchmarks against Volt history.**
   - kr/lgh and h/lgh against Opalen (79 583 kr/lgh), Venus (Opt1 7 991, Opt2 30 631, Opt3 23 253 kr/lgh; 4/32/24 h/lgh) and the Baggen meeting figure (~61 h/lgh, ~7.7 Mkr). The meeting figure must be labelled "möte, ingen kalkyl".

8. **Bid-form compliance.** Show the client's anbudsformulär filled from the kalkyl: lump sum, á-priser, reglerposter, ÄTA timpris and påslag 8a/8b, weeks per etapp.

9. **Audit trail and a frozen snapshot.** Who changed what, old → new, why, and a locked offer version.

10. **Questions during the bid period** (frågor under anbudstid), with deadline (Baggen AFB.35: 19 Nov 2025). Each question shows the posts and kronor it affects, and what happens to the kalkyl when the answer arrives.

---

## B. One-day plan

### Recommendation on cases

- Keep **Baggen** as the deep "reading and evidence" demo. Present it as 82 flats, not 240.
- Add **Karolinagården** to the start list. That is about 15 minutes of work.
- Make the third case **Opalen** (large stambyte with an answer key and vector E-drawings) **or** **Venus** (balcony, only 2 PDFs and 51 pages, answer key, cheapest to build).
- If there is time for only one new dataset, build an "Avstämning-only" Opalen: offer lines, AF risks, E63 counts, no full kalkyl. Label it "Avstämning mot Volts offert 261".
- Never present Karolinagården as "AI read the tender". Say "kalkyl and avstämning on Volt's offertbeskrivning".

### Top 5 must-haves

**M1. Turn prices on, with an honest price-source banner and the påslag stack.**

- Set `PR` from `st.priced` and test the price paths. Hide the "Beräknat" column on the list until it is on, so that list and project agree.
- Banner on every kr view: **"Priser: provisoriska schabloner (ej ATL/Sektionsdata, ej Volts rabattbrev). Ersätt med era."**
- Price summary card:

| Field | Baggen (default settings) |
|---|---|
| Arbete | 5 946,6 h × [800] kr/h = 4 757 288 kr |
| Material brutto / rabatt [30 %] / påslag [15 %] → netto | 2 357 928 kr |
| UE / offert (9.1 konstruktör) | 250 000 kr, status "mot offert" |
| Etablering | 355 761 kr |
| Projektering + relationshandlingar | posts 9.x, shown on their own line |
| Risk (from M3) | must not be a flat 5 % |
| Vinst/TB % | new field |
| **Anbudssumma exkl. moms** | 7 826 738 |
| Andel på Antagen/schablon | 37,7 % |
| Spann (range) | lo–hi from the status ranges |

- Show the total rounded (e.g. "7,83 Mkr ±x %"), not to the krona.
- **Large stambyte:** add "kr/lgh" and "h/lgh" as the first figures (Baggen 70,2 h/lgh, 95 448 kr/lgh).
- **EV:** "kr per laddpunkt" (273 221 / 14 = 19 516) and "timmar per laddpunkt" (5,1).
- **Balcony (Venus):** kr/lgh per option, with the shared rows (projektering, FM, relationsritningar) on separate lines.

**M2. Avstämning tab (reconciliation).**

Layout: a header with both totals and the delta in kr and %; a waterfall; then a mapping table with the columns:

`Volt-rad | Estim-poster | Mängd V/E | Enh-pris V/E | Δ kr | Typ (Omfattning / Mängd / Norm / Timpris / Material / Påslag / Moms) | Källa | Kommentar`

Plus a footer: "Δ som inte kan fördelas: X kr" and why.

- **EV (Karolinagården):**
  - Volt 231 120 → Arbete +15 120. Mark it **"Timmar × timpris ej delbart: Volt anger inte timmar"**. At 800 kr/h, Volt's 42 400 equals 53 h against Estim's 71,9 h, of which 7,2 h is the cable schablon.
  - Material +9 107: Witty unit price, holders, LLM.
  - Eta 2 % + oförutsett 5 % = +17 874. Volt has no separate line; servicebil, FM and avfall sit as offer rows. INFERRED: which bucket they fall in is unclear.
  - Result: 273 221 (+18,2 %).
  - State clearly: "Underlaget är Volts egen offert, ingen läsning av förfrågningsunderlag."
- **Large stambyte (Opalen):**
  - Volt's 9 lines as rows. Map Estim sections onto them.
  - Per flat: 39 000 for lägenhetsinstallation, 5 000 central, 6 500 stigare, 1 500 projektering, 2 500 IMD.
  - Flag Volt's own items: "Belysning allmänt: option enligt §13 men 2 960 000 kr ingår i anbudsbeloppet", "260 GV/DL mot 240 lgh: kontrollera typrumsbeskrivning", "Ingen post för vite AFD.511".
- **Balcony (Venus):**
  - Volt Opt1 5 625 984 = arbete 1 745 920 + projektering 120 000 + FM 211 200 + relationsritningar 2 112 000 + material 1 436 864.
  - Flags: "Relationsritningar 3 000 kr/lgh = 37,5 % av optionen", "Opt1 räknad på 704 lgh, TB:s option 1 avser Meteorvägen (264)" (verify), "Opt1 + Opt3 = 21 996 100 ≈ rubrikbelopp 22 000 000".

**M3. Risk register in kronor (Risker och avvikelser).**

Columns: `Risk | Källa (AF-kod + sida, box) | Formel | Exponering kr (lo–hi) | Bedömd sannolikhet (märkt "bedömning") | Väntevärde | Hantering [I priset / Reservation / Fråga / Accepterad] | Belopp i kalkyl | Post`

- **Large stambyte:**
  - Opalen AFD.511: 35 000 kr per påbörjad vecka per stam. For example, 2 weeks × 3 stammar = 210 000 kr; the values are editable.
  - AFD.23 ÄTA preclusion ("ej anmäld = ingår"). Handled as a process risk, with a checklist.
  - AFD.614: no index. Exposure = materialandel × expected price change × duration.
  - AFD.471: 5-year guarantee, with 2 service visits in Volt's offer.
  - AFD.611: 8b not paid.
  - Baggen: etappvite 3 500 kr/lgh/vecka "jämkas ej". An etapp of about 20 lgh × 1 week = 70 000 kr. Plus förseningsvite 0,5 % per påbörjad vecka.
- **EV:**
  - Servis and huvudsäkring unknown → option or reservation.
  - "Jordfelsbrytare typ A eller typ B" → choose and state it. The kr difference × 14.
  - "Produktbladet avser 22 kW-modell" → question.
- **Balcony:**
  - Work from scaffold or skylift and balcony sequencing tied to the builder's schedule.
  - Wind and winter work.
  - Drilling through the façade when asbestos/PCB status is unknown.

Make the "Frågor och risker" tab reachable by adding `fr` to PNAV.

**M4. Coverage and honesty panel (Vad estim har och inte har gjort).**

- Pages read / total. Baggen: **83 pages of 578 files (8-file test subset)**.
- Fix or reword the false "saknas" flags. K-utlåtande, Typrumsbeskrivning, Anbudsformulär, the A-ritningar (241209 HSARK) and the Jordgubbsprinsen offer all exist in the full FFU. Use "Saknas i uppladdningen (8 av 578 filer)", or remove the flags.
- Documents not reviewed: AF and bygg/VVS.
- Status share in kr: Bekräftad (only by a human) / Räknad / Antagen / Schablon / Saknar pris.
- "Manuellt ändrad" markers.
- **EV:** "0 förfrågningsdokument; 4 filer är Volts offert och produktblad".
- **Balcony:** "TB 13 s läst helt; 38 A-ritningar: balkongantal per hus räknat / ej räknat".

**M5. Make the Anbud tab reachable and fill the bid form.**

- **Baggen:**
  - Lump sum.
  - "Produktionsveckor per etapp" (etapp 1–4, from Tidsplan etapper plus manning).
  - Elektriker kr/tim, Brandtätare kr/tim (or "ej i el-UE").
  - Påslag 8a % / 8b %.
  - Reservations for the 6 vs 9 lokaler, the Ellevio servis fee and the 2025/2026 start date.
- **Opalen:** the 9 package lines, á-prislista, påslag 8a ("8b utgår ej"), "Omvänd betalningsskyldighet", giltighetstid (validity period).
- **EV:** lump sum exkl. and inkl. moms, the grant amount kept separate, exclusions (digging, servis upgrade, subscription).
- Remove or highlight every "[PRIS]/[DATUM]" placeholder. A visible "[PRIS]" in an offer kills credibility.

### 5 nice-to-haves

**N1. Benchmark strip.**
- Example: "Estim 70,2 h/lgh | Volt-möte Baggen ~61 h/lgh | Venus 4/32/24 h/lgh | Opalen 79 583 kr/lgh".
- Highlight outliers per section: section 1 alone is 19,7 h/lgh at Baggen.
- EV: kr per laddpunkt against Volt's 16 509 exkl. moms (231 120 / 14).

**N2. Sensitivity / tornado chart of the top 10 posts.**
- Baggen examples:
  - 2.7 bänkuttag 249 st "bänklängder saknas": going from 3 to 4 per kök adds 83 uttag × h × kr.
  - 1.6 lägenhetsmatning, where "Längden anges inte".
  - 6.3 / 6.8 / 7.14 schablon posts with their min–max from SCH.

**N3. Drawing count overlay** on Opalen E63 (see D).

**N4. Audit trail and snapshot.**
- Ändringslogg columns: `tid | användare | post | fält | gammalt → nytt | motivering`.
- "Lås anbudsversion v1".
- Clear localStorage `estim-granskning-v1` before the demo.

**N5. Frågebrev plus kompletterande FU.**
- Export the questions as a formal letter, with AFB references and deadline.
- Simulate one answer ("9 lokaler bekräftat") and show the kalkyl delta in kr. This is the Brickanta-beating moment: an answer becomes money.

---

## C. Distrust triggers

### Numbers

- **False precision.** "7 826 738 kr" when 37,7 % of hours rest on Antagen/schablon.
- **Ranges that are useless.** −45/+85 % from the engine.
- **Ranges that are absent.** Today's UI has none.
- **Impossible arithmetic.** Negative hours, a combined option equal to a single option, a 0 h scenario with kronor. All three are in venus_dev_2; never show raw bundles.
- **Calibrated norms.** Norms that are round numbers × 1,193 and material × 1,285 so that Baggen lands on Volt's 7,7 Mkr. If asked "var kommer 7,16 h ifrån?", the answer must be "provisorisk schablon, inte ATL", not "estims schablon". Do not show the Baggen vs 7,7 Mkr comparison as validation.
- **Moms mix-ups.** Comparing 273 221 exkl. with 288 900 inkl. Missing "omvänd betalningsskyldighet" on UE offers.
- **Counting errors.** "70 poster" when there are 69. The NAVI badge says 21 when it should be 23.
- **Wrong explanation.** The Karolinagården gap explanation (cable schablon about 9 k of a 42 k gap).

### Missing basics

- Påslag (shown separately for material, ÄTA 8a/8b and omkostnad).
- Risk and vinst as their own lines.
- ÄTA timpris and á-prislista.
- Indexering stance (AFD.614).
- Vite in kronor.
- Etablering (bodar, APD-plan, byggström, provisorier).
- Arbetsmiljö: BAS-P/BAS-U, arbetsmiljöplan, ID06/personalliggare, fallskydd/ställning (Venus), asbest/PCB miljöinventering before drilling.
- Projektering and relationshandlingar (Venus shows they can be 37 % of an option).
- Egenkontroll and provning, elinstallationsintyg, DU-instruktioner, slut- and garantibesiktning.
- Brandtätning after håltagning.
- Nätägare: Ellevio / Telge Nät anmälan, servis fee.
- Kvarboende logistics: avisering, daily cleaning, temporary power per trapphus.

### Wrong facts on screen

- "Saknas" flags for documents that are in the FFU.
- Role "Underentreprenör el" stated as fact when it is a judgement ("bedömt").
- Kund MCK vs Teoge.
- "Bekräftad" set by the model.
- Kravkontroll found by regexes and presented as complete.

### Terminology the UI must get right

| Use | Gloss / note |
|---|---|
| **Förfrågningsunderlag (FFU), kompletterande FU (KFU)** | tender documents, addenda |
| **AF / AFB.xx / AFD.xx** | administrative conditions. Clause numbers differ between AMA AF editions; never hard-key on them |
| **Anbudssumma / anbudsbelopp exkl. moms; kontraktssumma** | bid sum, contract sum |
| **Á-pris (à-pris), á-prislista, reglerpost** | unit price, unit-price list, adjustment items. Keep "A-pris" or "alternativ" separate from options and avgående (deductions) |
| **ÄTA** (ändrings-, tilläggs- och avgående arbeten); **påslag 8a/8b enligt ABT 06 kap 6 § 9** | change orders, ÄTA mark-ups |
| **Indexreglering** (AFD.614) | price indexation |
| **Vite**: förseningsvite, etappvite/delmomentsvite | liquidated damages |
| **Etablering, byggström, provisorier, håltagning, brandtätning** | site setup, temporary power, temporary works, holes, fire sealing |
| **Projektering (bygg-/systemhandling), relationshandlingar, DU-instruktioner, egenkontroll** | design, as-built drawings, O&M documentation, self-inspection |
| **ATL** (Elektrikernas ackordstidlista, SEF/Installatörsföretagen); **Sektionsdata El (Wikells): byggdel, typrum**; **rabattbrev, nettopris, IN Kalkyl EL** | norm and price sources. **Do not say "EBR"**: that is grid work (Energiföretagen) |
| **TE / GE / UE; ABT 06, AB 04, AB-U 07 / ABT-U 07; totalentreprenad vs utförandeentreprenad** | contract roles and forms |
| **Lägenhetscentral, minibrytarcentral, normkapsling, diazed, huvudledning/stigare, servis, IMD, TN-S, jordfelsbrytare typ A/B, personskyddsautomat (RCBO)** | electrical components |
| **Laddbox/laddpunkt, lastbalansering (LLM), huvudsäkring, spänningsfall** | EV terms. Use the grant name exactly as Volt's offer has it ("bidrag från Naturvårdsverket"); verify that "Klimatklivet" is correct for BRF charging in 2026 |
| Rename the Kalkyl column **"Säkerhet"** to **"Underlag" or "Status"** | in AF, "säkerhet" means a bank guarantee |
| Rename **"Rabatt 30 %"** to **"Rabatt enligt rabattbrev"** | so it is not read as a flat discount |

---

## D. CAD / drawing viewer

**Is it needed?** Yes, but as a PDF sheet viewer with evidence overlays, not a CAD editor. An el-kalkylator will ask "visa var de 228 downlightsen sitter" within minutes, and Stiimo, Trimble and Drawer all show quantities on the drawing. Brickanta has no viewer, so this sets Estim apart.

**What already exists:** page images with % boxes per post, and apartment boxes on Baggen's plan 5 and vind. Keep that.

**Minimum version that convinces me (Opalen, about 3–4 h):**

1. **Render the sheets.** E63-1-101…503 as PNG via pdftoppm.
2. **Tag boxes and counts.** Take tag boxes from `pdftotext -bbox`, colour them per type, and show a count chip per sheet, e.g. "E63-1-102 Entreplan: L3i 24 · L5v 8 · L1t 8".
3. **Legend panel beside the sheet.** Show the FÖRKLARINGAR crop and the Armaturförteckning row. Flag: **"Ritning L1t ↔ förteckning D1t: antagen motsvarighet, fråga"**.
4. **Multiplier row.** "Typplan 11-15 × [n] plan = …", editable, status "Förslag". Totals: sheet count × multiplier compared with Volt's 800 general luminaires and 260 bathroom downlights, with the delta in the Avstämning tab.
5. **Honest gap.** "E63-1-302 (Hus 13, Entreplan): inga läsbara beteckningar → räknas ej, lagd under Komplettera".
6. **Two-way links.** Click a box → its post; click a post → its sheet. Show the low-confidence or unclear bucket first, with click to add or remove a dot.

Hand-count 2 sheets before the demo. One wrong box is worse than no viewer.

**For each case:**
- **Baggen:** scanned A-plans. Show room-type boxes per apartment, plus "19 av 82 lgh från ritning, 32 antagna", with kr-at-risk.
- **Venus:** A-drawings, counting balconies per house and stair.
- **EV:** often no drawing. Show the product sheet and the pole list instead.

**Overkill for tomorrow:** DWG or IFC viewing or editing, live symbol detection, measuring cable lengths from scale, layer control, revision overlay.

---

## E. Three questions the founders must be ready for

1. **"Bridge your number to Volt's on a job you did not tune on. How much is scope and how much is price, and how do I know you didn't fit to the answer?"**
   - Prepare: the Karolinagården waterfall with its limits stated.
   - Admit that Baggen's norms were scaled to the meeting figure and that Venus is in-sample.
   - State the plan: sealed tenders, plus "price Volt's quantities with Estim's prices" to separate quantity variance from price variance.

2. **"Where do hours and prices come from, and who owns them? If I load my ATL/Sektionsdata norms and rabattbrev, what changes, and do you learn per company?"**
   - Prepare: a price-source column and the model-price share of the total.
   - "Inga modellpriser i ett anbud utan godkännande."
   - Export/import with Wikells/Bidcon on the roadmap.
   - Licence caveat on ATL/Wikells data.

3. **"How do I know what you missed? What is your miss rate on critical posts, how do you handle KFU and answers to questions, and who carries liability?"**
   - Prepare: the coverage ledger.
   - The eval bar: value coverage ≥95 %, 0 critical misses in the top 10 by kr, "Bekräftad" set only by a human.
   - How a new revision updates posts.
   - "Verktyget föreslår, kalkylatorn beslutar."

Backup questions, in case they come up:
- "Varför inte Stiimo plus Brickanta?" Answer: tender plus AF in kr plus kalkyl plus avstämning in one chain.
- "Var lagras vårt underlag?" Answer: the GDPR/ISO plan, and tenant names on drawings stay flagged.