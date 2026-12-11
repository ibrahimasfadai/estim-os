I've built the full blueprint below. Every count comes from the PDF text layers (`pdftotext -bbox`, filtered by position) or from the xlsx XML. Anything I estimated or inferred is marked **Antagen** or INFERRED. I didn't open `test-sealed/` and created no files.

Three things you should know first, because they change what the demo can claim:
- **There is no answer key.** All hours below are Estim's own estimate, built on Volt's norms where they exist.
- **The 825 L1i labels look like real fixtures, not duplicates**, but the scale doesn't match the environmental survey (196 existing fixtures). Treat it as a counted figure to verify, not a confirmed one.
- **I found contradictions the scout missed.** The most visible one: the title block on `E-61-01-1100` names the wrong sheet. The full list is in section 8.

Base folder: `/Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/`

---

## 1. Inventory (102 files: AF 1, EL 16, Övriga 5, A 80)

**El-relevanta handlingar (the ~13 an EL estimator needs)**

| # | File (absolute) | Pages / size | Text | Summary (Swedish) |
|---|---|---|---|---|
| 1 | `…/tender/EL/E-BSK.pdf` | 28, A4 | ja | Rambeskrivning el & tele (AMA EL 22), 2025-04-25: omfattning, centraler, belysning, optioner, Tanka, laddare |
| 2 | `…/tender/EL/E-HF.pdf` | 1, A4 liggande | ja | E-handlingsförteckning 2025-04-25: BSK, 2 bilagor, 11 ritningar |
| 3 | `…/tender/EL/E-Bilaga 1.pdf` | 9, A4 | ja | Armaturförteckning L1i–L17v, KS1/KS2, N1/N2 (inga mängder) |
| 4 | `…/tender/EL/E-Bilaga 2.pdf` | 9, A4 | bara p1 | Preliminärt enlinjeschema A1J. Sidorna 2–9 är vektorgrafik med text som konturer, går ej att söka i |
| 5 | `…/tender/EL/E-6*.pdf` (11 sheets) | 1 each | ja | Planer (kanalisation, kraft, belysning, tele), VPS-uppställning, huvudledningsschema |
| 6 | `…/tender/AF-del Bilia Södertälje (250519).pdf` | 26, A4 | ja | AF (AF AMA 12): totalentreprenad, självkostnad med riktpris 50/50, viten, ingen index |
| 7 | `…/tender/Övriga handlingar/Anbudsformulär Bilia Södertöje (250519).xlsx` | 2 flikar | xlsx | Anbudsformulär och riktprissammanställning per 7 områden (dummysiffror) |
| 8 | `…/tender/Övriga handlingar/Bilia Södertälje Brandskyddsbeskrivning FU (1).pdf` | 24 (p1–22 A4, p23–24 A3 brandskisser) | ja | BSB 2025-04-29: utrymningsskyltar p15, brand-/utrymningslarm p16–17, EX p8/p18 |
| 9 | `…/tender/Övriga handlingar/Utkast etappindelning - Bilia Södertälje (250519).pdf` | 8, A4 | delvis | Etapper F1–F3, V1–V3, L1, P1–P2, R1–R2, juni–januari |
| 10 | `…/tender/Övriga handlingar/Miljö- Och materialinventering Bilia Södertälje.pdf` | 17, A4 | ja | Farligt avfall 2023-09-19. p4: armaturer "196 st", lysrör "392 st", elcentraler |
| 11 | `…/tender/Övriga handlingar/Definition av områden - Bilia Södertälje (250519).pdf` | 1, A4 | nej (raster) | Områdesindelning för riktpris (bild, ej läsbar som text) |
| 12 | `…/tender/A/A-48-1-01-1000 NYCKELTALSYTOR.pdf` | 1, A2 | ja | BTA: källare 256,57 + botten 8 352,50 + över 987,62 = 9 596,70 m² |
| 13 | `…/tender/A/A-46-4-1010 PENTRYUPPSTÄLLNING.pdf` | 1, A1 | ja | Pentry plan 2: DM, K/F, "MICRO ENL. EL" (BSK p12 hänvisar hit) |
| 14 | `…/tender/A/A-PM-02 ÄNDRINGS_PM_02.pdf` | 1, A4 | ja | Porthöjder PY01/PY11/PI109 ändras till 3500 (berör portautomatik) |
| (15) | `…/tender/A/A-99-1-1100 / -1110 BRANDRITNINGAR` | A2 | ja | Brandceller/utrymning (hänvisningsomfattning) |

**A set: everything else is "inget för el".** All files are in `/Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/A/`, 1 page each unless stated. All have a text layer, status SYSTEMHANDLING, and the title block reads "BILIA SÖDERTÄLJE / SCHARC ARCHITECTS AB / SVEN STAIGER / +46 706242443".
- **A-01-1-* (A3)**: översiktsplaner källare/botten/över/tak (1090, 1091, 1100, 1101, 1102, 1110, 1111, 1112, 1120).
- **A-01-2-1001/1002, A-01-3-1001 (A3)**: sektioner och fasader.
- **A-02-1-* (A3)**: befintliga planer.
- **A-03-1-* (A3)**: ombyggnadsplaner (användbara för rumsnamn).
- **A-04-1-* (A3)**: rivningsplaner.
- **A-40-01-1100/1110 (5669×2384 pt)**: plan 1:100, samma format och koordinatsystem som E-planerna.
- **A-40-02-* (A1)**: sektioner. **A-40-03-* (2494×1772 pt)**: fasader.
- **A-42-4-1001/1002**: glaspartier.
- **A-42-4-1003 ENTRÉPORTAL VOLVO (A1)**: contains the price note "Ca 357 500 SEK (den 5/2-22)" plus a supplier phone number.
- **A-42-5-***: dörrar, port, fönster. **A-43-01-1101**: innertak verkstad (marginellt el: infällda armaturer).
- **A-43-4-***: väggar/absorbenter. **A-43-5-***: invändiga partier och dörrar.
- **A-46-4-1001**: VÅTRUMSUPPSTÄLLNINGAR VOLVO.
- **A-48-1-02..06 (A2/A3)**: väggtyper, innertakstyper, golv, dörrtyper, färger.
- **A-99-2-1000**: brand 3D.
- **A-FM-101**: 22 p, färg/material. **A-HF-101**: 3 p, 2025-04-29, ändrad 2025-05-19 PM 02. **A-RB-101**: 163 p, rumsbeskrivning med ytskikt; a grep found no el content.

---

## 2. E-BSK (`/Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/EL/E-BSK.pdf`)

**Section structure (TOC p2):**
- p3: 6 Orientering/Omfattning. p4–5: Översikt omfattning, Optioner. p6: Svensk standard, Gränsdragning, Förberedande installationer.
- p7: Samordning, Miljö. p8: Materiel, Utrymmen, Medieförsörjning. p9: Ledningssystem, Platsutrustning.
- p10: 61 Kanalisation. p11: 61/1 kanaler, 61/2 stegar/rännor, 61/3 installationsrör.
- p12: 63 Elkraft. p13–14: Centralutrustningar, Gruppcentraler, Ledningsnät. p15: Jordfelsbrytare, Uttag.
- p16–19: 63.F Belysning (system, DALI, Rum och funktioner). p20: 63.FHD vägledande skyltning, 64 Tele, 66 Spänningsutjämning.
- p21: 8 Styr/övervakning. p22: B Förarbeten/rivning, BCV Tillfälliga installationer, Y/YGB.6 märkning.
- p23–24: YGB.63…YGC.634. p24–25: YHB kontroll. p26: YHC, YJ, YJC. p27: YJD/YJE/YJL/YKB. p28: YL garanti.
- Note: the codes are written "61/1" etc. (slash, not standard AMA dot notation).

**Calc-relevant items:**

*Omfattning och projektering*
- **p3**: "ca 9500m² … Ca 1000m² fördelat på restaurangdelen, Carspect samt Leveransverkstad tillhör andra hyresgäster och ingår ej".
- **p3**: "I entreprenaden ingår att projektera och utföra kompletta och funktionsprovade anläggningar".
- **p4**: "Synliga installationer som uttag och strömställare i försäljningsytor … byts ut i sin helhet. I övriga ytor byts endast installationer ut som bedöms vara i för dåligt skick".
- **p4**: "Samtliga armaturer i ytor som tillhör projektet på plan 1 och 2 samt Elrum och UC på källarplan ska bytas ut till LED".
- **p4**: "Projektering ska ske i Autocad med tilläggsprogram Magicad"; Febdok/ELVIS; "Innan anbudsgivning ska anbudsgivare ha utfört platsbesök".
- **p4–5**: disciplines "Kanalisation, Kraft, Belysning…, Nödbelysning & hänvisningsskyltar, RWC-larm, Skyddsutjämning".
- **p5 Optioner**: "kostnad för strömförsörjning av apparatskåp tillhörande VVS på entresolen i plåtverkstad samt kostnad för hänvisningsarmaturer redovisas separat som optioner".

*Gränsdragning och förberedande installationer*
- **p6**: "Håltagning upp till 30mm samt brandtätning … ingår i EE. Håltagning större än 30mm … ingår i BE"; "I EE ingår utsättning av håltagningar vilka överskrider 30mm".
- **p6–7 förberedande installationer** (strömförsörjning to):
  - dörröppnare, luftbehandlingsaggregat, avgasrullar, VPS-stationer, takportar
  - nätverksutrustning, brandlarm, inbrott/passage, SÖE-trafo, ridå-/fläktluftsvärmare, frånluftsfläktar
  - plus kanalisation for data, SÖE-givare and dörrmiljöer.
- **p7**: "Kabelkanaler, uttagsstavar m.m. ska vara i aluminium"; "PVC-, bly- och halogenfri materiel".

*Servis och kanalisation*
- **p8**: "Befintlig servis om 400A nyttjas. Inkommande servisledningar utgörs av 4//4x240mm². Nätägare: Telge Nät AB"; "Serviceverkstad där ny elnisch anordnas".
- **p10**: golvboxar "Inklusive erforderliga ingjutnings-…detaljer"; "Spårning ingår i BE"; "20% reservkapacitet"; försäljning "i första hand utföras som infällt".
- **p11**: vitlackerad kabelränna in försäljning; "Inom Livingroom, Volvo, begagnat och Nissan ska installationsrör förläggas i platta till golvboxar".

*Kraft (p12)*
- "I anbud ingår omläggning av befintliga grupper som måste förlängas och flyttas".
- VPS: "centralerna säkras 32A. Elcentral i VPS-stationer ingår i BE. I EE ingår att ansluta billyft och uttag … se detaljritning E-60-4-01".
- **Laddare**: "I entreprenaden ska strömförsörjning av 4st elbilsladdare 11kW ingå. Laddboxar är placerade inom leverans Volvo samt Begagna. Laddboxar tillhandahålls av verksamheten."
- **Tanka**: "I anläggningen finns en dator som styr närliggande Tanka station. Denna får ej under några omständigheter göras spänningslös utan samråd med B. Vid skifte av centraler ska matningen till Tanka stationen förläggas om till en tillfällig strömförsörjning".
- "Nya huvudledningar ska anslutas till lediga grupper i befintlig central. Om ombyggnation … krävs … ska detta ingå".
- "ny nisch för ny central A1J"; "Preliminärt enlinjeschema för central A1J … Bilaga 2"; EX "fastställs i detaljprojekteringsskedet"; "På plan 2 ska ett nytt pentry installeras".

*Centraler (p13–15)*
- **p13**: "ska det ingå **20 timmar för inventering** av samtliga befintliga gruppcentraler".
- **p13**: examples "A1F (Kundmottagning), A1J (Serviceverkstad), A1P (Passage plan 2)"; "**I anbud ska kostnad för respektive central redovisas separat**".
- **p13**: LB02/LB03/LB05 fed "från nya apparatskåp på entresolen … ersätts är A1S och A1T".
- **p13**: "**Central A1D och dess huvudledning bör säkras upp från 50A till 63A** pga den ökade belastningen i det nya Rekondutrymmet"; "30% reservutrymme"; MCB 10 kA, energiklass 3; MCCB above 63 A.
- **p14**: plus "10% reservgrupper"; huvudledningar AXQJ/FXQJ/EXQJ; grupp EQLQ; "låsbar säkerhetsbrytare"; spänningsfall 2 %/4 %.
- **p15**: JFB typ A 30 mA Hpi/A; uttag i verkstad IP44; "2-vägs 300ÖFG"; "Placering och antal kompletterande uttag enligt prickade ritningar".

*Belysning (p16–20)*
- **p16**: LED, Ra80, UGR19; verkstad infällt; spots in skena in försäljning; "byta ut befintliga armaturer till nya"; plan 2 sensorstyrt; "Befintliga strömställarlägen … täckas med doslock".
- **p16**: "Exakt antal, typ och placering av armaturer ska fastställas under detaljprojekteringsskedet"; fasadskyltar "anslutas till A1A … astronomiskt ur … H-0-A".
- **p17**: "ett övergripande Plejd-system"; "all programmering av belysningssystem ingå"; "förreglas över inbrottslarm … flertalet larmzoner"; nattlås; DALI 1,5 mm², 10 % reserv; Plejd DAL-01; Helvar 492.
- **p18–19 luxkrav**: verkstad 1000/500 lux, försäljning 500, Livingroom 250, lager 300, kontor 300, trapphus 150, pentry 200, mötesrum 300; "Elrum förses med nödbelysning i form av handstrålkastare".
- **p20**: "Hänvisningsskyltar … batteri 60 minuter … Omfattning enligt brandskyddsskisser".

*Tele, rivning och tillfälligt*
- **p20**: "I respektive RWC ska ett RWC-larm"; "RJ45-uttag intill respektive LB-aggregat"; "Ledningsnät … Kat6 … sling om 3m i IT-rum"; högtalaruttag DATA.R off at fire alarm; PE-skena "minst 5 st anslutningar i reserv" (p21).
- **p22 B**: "Installationer som ej ska återanvändas ska demonteras i sin helhet (**ingår i annan entreprenad**), i entreprenaden ska ingå att göra anläggningen spänningslös samt märka". Kanalisation not to be reused "demonteras i sin helhet".
- **p22 BCV**: "I EE ingår att under ombyggnation ombesörja en tillfällig anslutning till Tanka-station vid behov".

*Märkning, kontroll, dokumentation, garanti*
- **p22–24 märkning**: skyltlista, översiktsschema i inplastad ram per ny central, varningsskylt.
- **p24–25**: provning list; "**Utrymnings- och nödbelysning ska provas i skarpt läge i en timme**".
- **p26–27**: bygghandlingar, enlinjescheman, kabellistor, armaturförteckning; "Huvudledningsschema ska uppdateras. Gruppförteckningar ska vara på svenska och engelska".
- **p28**: "Tidsåtgången för genomgång beräknas till **4 timmar**"; "under den 5åriga garantitiden göra **4 servicebesök** … Vid fjärde servicebesöket ska fördelningscentral värmefotograferas".

**The 7 riktpris areas are not in the E-BSK.** They are only in the bid form, sheet "Riktpris", row 3: Plåtverkstad, Serviceverkstad, Försäljning Volvo, Försäljning Nissan, Försäljning Begagnat, Lager, Plan 2.

**Nödbelysning/hänvisning conflict:**
- p5 lists "Nödbelysning & hänvisningsskyltar" as EE scope, yet the same page puts "hänvisningsarmaturer" as an option.
- p20 sets scope "enligt brandskyddsskisser".
- Bilaga 1 p9 (N1/N2) says "omfattning enligt brandskyddsbeskrivning".
- 26 N-tags are drawn on the E-63F sheets.
- The BSB has no nödbelysning requirement at all (grep: none). It only covers utrymningsskyltar on p15.

**Date mismatches (AF p4 AFB.22):**
- AF cites "c. EL enl. HF, dat 2025-04-29", but E-HF, E-BSK and all E sheets are dated 2025-04-25.
- New finding, the reverse case: AF cites "b. Brandskyddsbeskrivning, dat 2025-04-25", but the BSB is dated 2025-04-29.
- AF also cites "A enl. HF, dat 2025-04-29". This matches, but A-HF was revised 2025-05-19 (PM 02).

---

## 3. Armaturförteckning (`/Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/EL/E-Bilaga 1.pdf`)

**No quantities are given anywhere** (columns are BET/FABRIKAT/BESTYCKNING/ANMÄRKNING). p2 explains the coding: L/N/K + nummer + montage (t, v, i, p, s, l, m, k, u, x) + piktogram.

| Kod | Fabrikat / typ | Data | Placering (ANMÄRKNING) | Sida |
|---|---|---|---|---|
| L1i | Hide a lite Sky OP 595×595, E7019645 | 42 W, 5050 lm, 4000 K, DALI | verkstäder, rekond, skadebesiktning | 3 |
| L2p/v/s | Hide a lite Liteline IP65 L1625, E7215252 | 59 W, 7800 lm | tvätt, däckcenter, verkstad, sluss; pendel 4500 ÖFG | 3 |
| L3k | Glamox S90-SPOT WH 3500, S90225653 | 32 W, 3490 lm, DALI | skena i försäljning **och restaurang** | 3 |
| L4k | Glamox S90-SPOT BL 3500 | 32 W | skena i försäljning | 4 |
| L5i | Fagerhult Pleiad G4 205, 73360-402 | 18 W, DALI | kontor, mötesrum | 4 |
| L6i | Cube DS LED 13.302-… | 14 W, 3000 K | Livingroom, "**Tillhandahålls av verksamheten**" | 4 |
| L7t/v | Glamox A20-S420, A20231360 | 21 W, DALI | trapphus, korridor, RWC, kapprum | 5 |
| L8v | Fagerhult Aqua, 19135-515 | 15 W, sensor | WC/RWC | 5 |
| L9t/s/p | Fagerhult Allfive L1145 | 26 W, DALI | lager, godsmottagning, däckhotell | 5 |
| L10t | Glamox D70-S195 G2, D70554419 | 10 W | pentry, mötesrum, kontor | 6 |
| L11t | Hide a lite Moon Slim, 7508330 | 18 W, sensor | omklädning | 6 |
| L12t | Fagerhult AllFive 33301-20007 | 30 W, sensor | förråd, datarum, städ | 6 |
| L13t | Fagerhult AllFive 33301-20003 | 30 W | UC, elrum | 7 |
| L14s | Hide a lite Actor Ceiling, E7016929 | 36 W, DALI | korridor plan 2 | 7 |
| L15p | Glamox C80-PR1122, C80547042 | 21,6 W | kontor, pendel 2100 ÖFG | 7 |
| L16t | Siteco Monsun EX zon 1/21 | 30 W | EX-utrymmen | 8 |
| L17v | Hide a lite Heatwall, E7506472 | 6,25 W | bastu 2500 ÖFG | 8 |
| KS1 / KS2 | Global trac kontaktskena DALI vit / svart | — | "Inklusive … anslutningsdon, skeninfästningar, ändstycken" | 8–9 |
| N1v/t, N2v | Kamic Profilux IP44 (läsavstånd 26 m / 40 m) | inbyggt batteri, självtest | "omfattning enligt brandskyddsbeskrivning" | 9 |

---

## 4. The 11 E sheets

**Coordinate system:**
- All sheets are AutoCAD 2025 / pdfplot17 vector plots, rotation 0, MediaBox = CropBox.
- `pdftotext -bbox` coordinates are in points, origin top-left, y pointing down. Box as % of page: `left = xMin/W`, `top = yMin/H`, `w = (xMax−xMin)/W`, `h = (yMax−yMin)/H`.
- Plan sheets: W×H = **5669 × 2384 pt** (2000 × 841 mm, title block says "A0+"), scale 1:100, so **1 m = 28.35 pt**.
- A1 sheets: **2384 × 1684 pt**.
- All plan sheets share one model coordinate frame: grid label "17" sits at (4782, 207) on every sheet, so floors overlay exactly.
- A tag box is about 12.9 × 9.05 pt (≈0.23 % × 0.38 % of the page). Pad boxes and zoom to a region.
- `pdftotext` prints harmless "Syntax Error … hex string" warnings (malformed metadata stream). Silence them with `2>/dev/null`.

Grid labels (1–17 top and bottom, letters on the left) are excluded from the counts below. Counts come from the text layer, so status is **Räknad**.

| Sheet | Title / plan | Size | Tag counts from text layer |
|---|---|---|---|
| E-60-4-01 | Uppställning VPS 1:10 | A1 | Legend: installationsrör, trådstege 50 mm, pos 1 "2 ST RÖR Ø20mm MYNNAR I CENTRAL…", pos 2 "…I SKÅP…". Elevation 900/600/… mm, verktygsskåp, skärm. 189 words |
| E-61-01-1100 | Kanalisation bottenplan 10. **Title block wrongly says "E-61-01-1110 / ÖVERPLAN PLAN 11"** | A0+ | D 19, GB2 13, GB3 4, GB1 1, US 5, TV 5, "AS 70" ×16, "TS 200" ×4 + vertikal ×4, "KS 200" ×2, "KS 400" ×1, "VERTIKAL KS 600" ×1, pos 10 ≈37–39, pos 3 ×17, pos 7 ×8, pos 8 ×6, pos 9 ×4, pos 11 ×8, pos 6 ×1. Heights "UK= 5100 ÖFG" ×9, "5000" ×6 |
| E-61-01-1110 | Kanalisation överplan 11 | A0+ | Sparse: D ≈3, pos 3 ×2, "TILL APPARATSKÅP" (entresol), "TOMRÖR 20MM FÖR NÄTVERKSKABEL", "HUVUDKANALISATION" |
| E-63-01-1090 | Kraft källarplan 09 | A0+ | No outlet tags. Huvudledningar at elrum: "EXQJ 4X10/10", "FXQJ 4x25/16 CU", "2//FXQJ 4X35/16 CU", A1A/A1B/A1BB, "ANSLUTS TILL A1" |
| **E-63-01-1100** | Kraft bottenplan 10 | A0+ | **EV 4** (+1 in legend), EL 30, GB 19, GB1 2, F ≈16, S 15, TV 6, DA 5, US 5, P 4, TM 3, KM 3, R 2, TL 2, EX 2 (+ room label "EX 153"), H 1. "VPS" ×9 + "VPS x2" ×6 (≈21 workshop places), "NY LYFT" ×6, "MANÖVERPANEL LYFT 5G2,5" ×5, "TILL FASADSKYLTSBELYSNING" ×3, "AUTOMATIKSKÅP FÖR GOLVVÄRME", "INREDNING NISSAN ENLIGT SENARE BESKED". Centrals A1C, A1D, A1E, A1F, A1H, A1J, A1U, A1AA, A1DD. Digits "1" ≈19 and "4" ≈17, mostly 2 per VPS station (circled item vs letter code ambiguous) |
| E-63-01-1110 | Kraft överplan 11 | A0+ | M 8, K 4, DM 2, T 2, S 2–3, KM 1, TV 1, F 1. "EL A1P", "EXQJ 4X10/10", AS01 + AS02 on ENTRESOL with "FXQJ 4x35/16 CU" |
| E-63-8-01 | Huvudledningsschema | A1 | 29 numbered cable legs (legend lists AKKJ/FKKJ/EKKJ/FXQJ/EXQJ). VPS-1…VPS-8 off A1J (SERVICEVERKSTAD). "INKOMMANDE SERVIS 4x240mm²". About 40 central labels (A1A…A1Y, AS01/AS02). New PEX legs, INFERRED: #16, 21, 23, 24 (FXQJ 4x35/16 ×2), 27 |
| E-63F-01-1090 | Belysning källarplan 09 | A0+ | L13t 5, L12t 2, L7t 2, L7v 2 |
| **E-63F-01-1100** | Belysning bottenplan 10 | A0+ | **L1i 825**, L3k 290, KS1 42, L6i 39, L9s 37, L2p 29, L7t 28, L5i 25, L2s 25, L15p 25, L10t 21, L2v 17, L9t 14, L8v 12, L9p 12, L12t 8, L4k 8, L7v 4, KS2 2, L16t 1. N1vN 9, N2vV 4, N2vN 4, N1vV 1, N1tN 1. MB 4. DALI sensor "N" ≈12, närvarosensor "1" ≈8 |
| E-63F-01-1110 | Belysning överplan 11 | A0+ | L11t 37, L10t 29, L9p 18, L14s 15, **L3k 8 (inside RESTAURANG, near (1785,1377))**, L7t 7, L8v 7, N1vN 7, L12t 4, L17v 2, L13t 2, L7v 2, MB 2 |
| E-64-01-1100 | Allmän tele bottenplan 10 | A0+ | RWC-larm: pos 1/2/3 ×2 each, so **2 RWC installations**. Legend: återställning 700, anrop 200, anrop med sladd 550, larmdon 2300, trafo ovan undertak |

**Totals across floors:** about 1 562 L fixtures:
- L1i 825, L2 71, L3k 298, L4k 8, L5i 25, L6i 39
- L7 45, L8 19, L9 81, L10 50, L11 37, L12 14, L13 7
- L14 15, L15 25, L16 1, L17 2
- plus 44 KS track runs and 26 N signs.

**Is 825 L1i real?**
- No duplicate labels within 5 pt. Nearest-neighbour median is 16.6 pt (0.58 m): continuous rows of 595 mm panels with one label per panel.
- Plausible, but verify visually. The environmental survey (p4) lists only 196 existing armaturer and 392 lysrör, a 1:8 mismatch.

**Legends ("FÖRKLARINGAR", x ≈ 5300–5600, y 60–1010):**
- E-63 kraft:
  - Symbols: ELCENTRAL, "VPS - TILLHANDAHÅLLS AV BILIA EE ANSLUTER", 2-/3-pol säkerhetsbrytare 16 A, 2-vägsuttag, kopplingsdosa, "EV ANSLUTNINGSPUNKT FÖR ELBILSLADDARE 11KW".
  - Numbered items: 1 = CEE 3-fas 16 A i VPS-inredning, 2 = saxlyft 800 ÖFG, 3 = arbetspulpet, 4 = "KRAFT 1x10A TILL BRANDLARMSCENTRAL".
  - APPARATLITTRA: 1, 4, DA, DM, EL, EX, F, GB, GB1, H, K, KM, M, P, R, S, T, TL, TM, TV, US.
- E-63F belysning: MB miljöbelysning, 1-pol strömställare, återfjädrande (kron)strömställare, DALI-närvarosensor E1300234 / E1300235, närvarosensor.
- E-61: KS, KR, TS, AS, GB1 (S500, 2×2-väg + 16 RJ45), GB2 (Robust 8902), GB3 (Robust 8808 + ingjutningsblock), US (Elit S65), positions 1–11.

**Showcase recommendation: `E-63F-01-1100.pdf`** (2 519 words, 825 L1i boxes).
- Zoom to Serviceverkstad, cluster bbox (1748,1166)–(2641,1929) = left 30.8 %, top 48.9 %, right 46.6 %, bottom 80.9 %, holding 168 L1i next to the VPS rows.
- Or Försäljning: 282 L3k + 40 KS1 at x < 1700.
- Second showcase: `E-63-01-1100.pdf` for EV, with exact boxes:
  - (482.4,1024.2,495.3,1033.2) → 8.51 %/42.96 %
  - (711.9,1134.7,724.8,1143.7)
  - (711.9,1256.3,724.8,1265.3)
  - (1457.9,1019.0…): (1457.9,2019.0,1470.8,2028.0)
- VPS row boxes: y = 1361 / 1531 / 1736 / 1918, x ≈ 1951–2336.

**Indicative L1i split by zone (INFERRED rectangle zones):**

| Zone | L1i | Other notable |
|---|---|---|
| x < 1700 (försäljning, tvätt, rekond) | 144 | L3k 282 |
| 1700–2650, y ≥ 1150 (Serviceverkstad) | 168 | |
| 1700–2650, y < 1150 (verkstad norr, däckcenter) | 139 | |
| x ≥ 2650, y < 1300 (Plåtverkstad + lack) | 315 | |
| x ≥ 2650, y ≥ 1300 (Lager, godsmottagning) | 59 | L9s 37 |

**Not highlightable:** `E-Bilaga 2.pdf` p2–9 (vector, text outlined) and `Definition av områden…pdf` (raster).

---

## 5. AF (`/Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/AF-del Bilia Södertälje (250519).pdf`, 2025-05-19, AF AMA 12)

**Form och ersättning**
- **p4 AFB.11/13/14**: "förhandlad upphandling"; "Totalentreprenad"; "ersättning … enligt självkostnadsprincipen med riktpris"; "Riktpriset ska likställas med … 'kontraktssumman'".
- **p4 50/50**: "under- eller överskridande att fördelas mellan Parterna 50/50".
- **p4 AFB.22**: "1. Kontrakt – ej framtaget".

**Anbud**
- **p5 AFB.23**: frågor "skriftligen … senast 10 arbetsdagar före angiven sista dag" (≈ 2025-06-05 to 06-09, INFERRED).
- **p5 AFB.25**: frågor by e-mail to the client's PM.
- **p5 AFB.31**: "båda flikarna ska fyllas i", plus utkast huvudtidplan, CV, utkast APD, PIP-tidplan.
- **p5 AFB.32**: "Anbud ska vara Beställaren tillhanda senast 2025-06-23". **AFB.33**: 60 dagar.

**Sidoentreprenörer och verksamhet**
- **p7 AFD.131**: "Entreprenören ska överta samordningsansvar utan ersättning". Side contracts include Larm & Passage, Fasadskyltar, Media försörjning (… avgasrullar), Verkstadslyftar, Högtalarsystem, **"Ny elservice"**, Ventilation, Rör, "Datanät: MotorIT".
- **p8 AFD.133**: "verksamhet kommer pågå i byggnaden under hela projektet". **AFD.161**: "Bygglov har ej ännu beviljats". **p9 AFD.1812**: "Kontrollansvarig är ännu inte utsedd".

**Arbetstider och platsbesök**
- **Working hours: not stated.** Only p11: "samråda med Beställaren om tidpunkter för bilnings- och håltagningsarbeten".
- **Site visit**: not in the AF. It is required by E-BSK p4.

**ÄTA, personal, tider**
- **p14 AFD.23**: "ÄTA arbeten ska hanteras som riktprisjusterande". **AFD.242**: bygghandlingar 10 arbetsdagars granskning; relation and DoU "senast 2 veckor före slutbesiktning".
- **p15 AFD.3**: "vitesbelopp om **500 000 kronor för varje enskilt tillfälle**" when a named key person is replaced. **p16 AFD.32**: key roles listed. **AFD.333**: byggmöten varannan vecka.
- **p18 AFD.42**: "Omgående efter signerat kontrakt". **AFD.45**: "Entreprenaden ska vara slutbesiktad och godkänd enligt avtal". **No date.**
- **p18 AFD.46**: ÄTA < 10 % gives no time extension.

**Vite, ekonomi, besiktning**
- **p19 AFD.511**: "vite motsvarande **0,5 % av riktkostnaden för varje påbörjad vecka**".
- **p20**: ROT-försäkring ≥ 10 MSEK; **AFD.613**: rese- och traktamente ersätts inte; **AFD.614**: "**Timpriser eller riktpriset ska inte indexregleras**".
- **p21 AFD.71/713**: PAB; slutbesiktning anmäls 12 veckor innan. **p22 AFD.714**: "garantibesiktning … fem år efter entreprenadens godkännande". **AFD.716**: efterbesiktning at the contractor's cost.

**Allmänna arbeten**
- **p23 AFG.12/1272**: bod shared with side contractors, no space in the building. **AFG.14**: el "i mån av befintlig effekt", consumption paid by the contractor.
- **p24 AFG.31**: "befintliga inbrottslarm och brandlarm fungerar under entreprenadtiden". **p25 AFG.315**: "förhindra avbrott i mediaförsörjning".

---

## 6. Bid form xlsx

**Sheet "Anbudsformulär"**
- Header and contact fields.
- C8 Riktpris `=Riktpris!C41` (cached **402.99**).
- Option rows A10–A16:
  - "Optioner i elhandling"
  - "Kylanläggning enl. Rör"
  - "El till kylanläggning enl. el"
  - "Fläktluftsvärmare försäljning enl. rör"
- Arvode % (UE, material, tillhandahållet), "Anställd Träarbetare/snickare kr/tim". **There is no electrician rate row.**
- Organisation rows (ombud, 4 key persons, BAS-P/U).
- Checkboxes at rows 26/48/49: PIP-tidplan, CV, APD.

**Sheet "Riktpris"**
- Columns F/H/J/L/N/P/R = the 7 areas.
- Rows: Bygg (Rivning … Övrigt bygg), **Installationer: only "El" (row 21)**, APO (Tjänstemän, Projektering, Övrigt), "Risker & möjligheter" C35 = 15, E-arvode B39 = 0.01.

**What EL fills:** one El row per area, plus option rows, plus Projektering. There are **no rows for centrals**, although E-BSK p13 requires per-central costs.

**Dummy-number trap:** every area cell holds 1–7 (F5 = 55, N13 = 55), so C41 = 402.99. Never display these. Metadata creator is the client's PM.

---

## 7. Proposed calc (hours only), 12 moment, 78 posts + 2 options ≈ 4 235 h

**Status rules:**
- **Bekräftad** = scope or quantity stated verbatim.
- **Räknad** = counted from the drawing text.
- **Antagen** = assumed.

**Norm sources:**
- **V** = Volt calc `/Users/ibrahimasfadai/Documents/estim-v2/workspace/private/pricebook/kalkyl.txt`, with per-unit values normalised in `…/pricebook/wikells-contractor-v1.json`:
  - Armatur 0.32–0.41 h (l.126, 267, 304, 178)
  - Downlight dali 0.93 (l.352)
  - Uttag 2-v kapslat 0.68 (l.167), utanpål. 0.81 (l.274), CEE 16 A 1.10 (l.168)
  - Central 9.56–10.28 h (l.171, 365)
  - Kabelstege 0.48–0.90 h/m (l.165, 128)
  - EQLQ ≈ 0.045 h/m (l.162), FQ i rör 0.14 h/m (l.127)
  - Vent-agg 4.92 (l.276), PE 3.93 (l.166), vipptryckknapp 0.53 (l.358), sensor 0.22 (l.221), injustering 7.5 (l.464)
- **A** = typical Swedish norm (assumed).

**1 Projektering & dokumentation (608 h)**
| Post | Mängd | h/enh | Tim | Status | Grund / källa |
|---|---|---|---|---|---|
| 1.1 Bygghandlingar kraft/belysn/kanal/tele pl 09–11 | 9 ritn | 32 | 288 | Antagen | A. E-BSK p3–4, p26 |
| 1.2 Enlinjescheman, montageritn., kabellistor (A1J, A1F, A1P, A1D) | 4 st | 16 | 64 | Räknad | E-BSK p13, p26 |
| 1.3 Febdok/ELVIS dimensionering | 1 | 40 | 40 | Antagen | E-BSK p4 |
| 1.4 Belysningsberäkning och armaturplacering | 1 | 60 | 60 | Antagen | E-BSK p16, p18–19 |
| 1.5 Inventering befintliga gruppcentraler | 20 tim | 1 | 20 | **Bekräftad** | E-BSK p13 "20 timmar" |
| 1.6 Projekteringsmöten 12×3 h + programmeringsunderlag Plejd/larmzoner 16 h | — | — | 52 | Antagen | AF p16 AFD.332; E-BSK p17 |
| 1.7 Relationshandlingar (huvudledningsschema, gruppförteckn. sv/eng) | 1 | 60 | 60 | Antagen | E-BSK p27; AF p14 |
| 1.8 DoU-instruktioner | 1 | 24 | 24 | Antagen | E-BSK p27 |

**2 Etablering, byggström, provisorier (176 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 2.1 Etablering/avetablering (delad bod) | 1 | 24 | 24 | Antagen | AF p23 AFG.12 |
| 2.2 Byggcentraler 4×6 h + omflyttning 8 etapper × 4 h | — | — | 56 | Antagen | AF p23 AFG.14; etappindelning 8 s |
| 2.3 **Tillfällig strömförsörjning Tanka vid centralskifte** | 1 | 16 | 16 | **Bekräftad** (scope) | E-BSK p12, p22 BCV |
| 2.4 Provisoriska matningar, pågående verksamhet | 8 etapper | 8 | 64 | Antagen | AF p8 AFD.133, p25 AFG.315 |
| 2.5 Hålla inbrotts-/brandlarm i drift | 1 | 16 | 16 | Antagen | AF p24 AFG.31 |

**3 Förarbeten, rivning, håltagning (229 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 3.1 Frånkoppling, spänningslöst, märkning kvarvarande | 7 områden | 8 | 56 | Antagen | E-BSK p22 |
| 3.2 Demontering befintliga armaturer (om EE) | 196 st | 0.25 | 49 | Antagen | Miljöinv. p4 "196 st"; E-BSK p16 vs p22 |
| 3.3 Demontering kanalisation/armaturskenor | 1 | 40 | 40 | Antagen | E-BSK p22 |
| 3.4 Farligt avfall: lysrör 392 st + elavfall | 1 | 16 | 16 | **Bekräftad** (mängd) | Miljöinv. p4; AF p26 |
| 3.5 Håltagning ≤ 30 mm inkl. brand-/ljudtätning | 120 st | 0.4 | 48 | Antagen | E-BSK p6, p10 |
| 3.6 Utsättning > 30 mm + underlag spårning platta | — | — | 20 | Antagen | E-BSK p6, p10 |

**4 Centraler & huvudledningar (195 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 4.1 Ny central A1J Serviceverkstad inkl. ny nisch | 1 | 40 | 40 | **Bekräftad** | E-BSK p12–13; Bilaga 2; E-63-8-01. V 10.28 h scaled ×4 |
| 4.2 Omläggning grupper till A1J | 40 grupper | 0.75 | 30 | Antagen | E-BSK p12 |
| 4.3 Ny A1F Kundmottagning + 25 grupper omlagda | 1 | — | 32.75 | **Bekräftad**/Antagen | E-BSK p13 |
| 4.4 Ny A1P Passage plan 2 + 20 grupper | 1 | — | 27 | **Bekräftad**/Antagen | E-BSK p13 |
| 4.5 A1D uppsäkring 50→63 A | 1 | 6 | 6 | **Bekräftad** | E-BSK p13 |
| 4.6 Huvudledningar FXQJ 4x25/16 ≈20 m (A1D) + EXQJ 4x10/10 ≈30 m (A1P) + 3 avslutningar i A1 | — | — | 18.6 | Räknad (typ) / Antagen (längd) | E-63-01-1090/1100/1110 text; lengths from shared coordinates |
| 4.7 Fasadskyltar: grupper i A1A, astro-ur, kontaktorer, H-0-A + 3 matningar | — | — | 19 | **Bekräftad** + Räknad | E-BSK p16; E-63-01-1100 ×3 |
| 4.8 PE-skenor (3×2 h) + märkning/gruppförteckn./översiktsschema (4×4 h) | — | — | 22 | Räknad | E-BSK p20–23, p27 |

**5 Kanalisation (488 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 5.1 KS/TS/KR (KS 200/400/600, TS 200) | 350 m | 0.6 | 210 | Antagen (tags Räknad, length not in text) | E-61-01-1100; V 0.48–0.90 |
| 5.2 Armaturskena AS 70 (16 runs) | 320 m | 0.2 | 64 | Antagen | E-61-01-1100 "AS 70" ×16 |
| 5.3 Vitlackerad kabelränna försäljning | 120 m | 0.5 | 60 | Antagen | E-BSK p11 |
| 5.4 Golvboxar GB1/GB2/GB3 inkl. ingjutning | 18 st | 2.5 | 45 | Räknad | E-61-01-1100 legend |
| 5.5 Rör Ø25 till golvboxar (pos 6/7/8) | 300 m | 0.12 | 36 | Antagen | E-61 pos 6–8 |
| 5.6 Tomrör 2×Ø20 data till VPS (pos 10) | 37 st | 0.8 | 29.6 | Räknad | E-61 pos 10 |
| 5.7 Dosor D/TV + uttagsstav US (29) + rör för annan entreprenad pos 3/9/11 (29) | 58 | — | 43.5 | Räknad | E-61 legend; V 3.34 (uttagsstav) |

**6 Belysning (1 026 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 6.1 L1i Sky OP infälld DALI | 825 | 0.45 | 371 | Räknad | E-63F-01-1100; V 0.41 + DALI |
| 6.2 L2p/s/v Liteline IP65 | 71 | 0.5 | 35.5 | Räknad | E-63F-01-1100 |
| 6.3 L3k/L4k spot i skena | 306 | 0.15 | 45.9 | Räknad | E-63F-01-1100/1110 |
| 6.4 KS1/KS2 kontaktskena (44 runs) | 260 m | 0.35 | 91 | Antagen (length) | E-63F; Bilaga 1 p8–9 |
| 6.5 L5i + L6i (L6i supplied by client) | 64 | 0.6 | 38.4 | Räknad | Bilaga 1 p4; V 0.93 |
| 6.6 L7/L8/L10/L11/L12/L13 | 172 | 0.4 | 68.8 | Räknad | E-63F ×3 sheets |
| 6.7 L9s/t/p Allfive | 81 | 0.45 | 36.45 | Räknad | E-63F-01-1100/1110 |
| 6.8 L14s + L15p (40 × 0.55) + L16t EX + L17v (3 × 1.3) | 43 | — | 25.9 | Räknad | Bilaga 1 p7–8 |
| 6.9 Armaturledningar EQLQ 3G1,5/5G1,5 DALI | 6 250 m | 0.05 | 312.5 | Antagen (≈4 m/armatur) | V 0.045 h/m |

**7 Belysningsstyrning (170 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 7.1 DALI-/närvarosensorer | 23 | 0.4 | 9.2 | Räknad (≈) | E-63F "N", "1"; V 0.22 |
| 7.2 Återfjädrande (kron)strömställare | 40 | 0.55 | 22 | Antagen | E-BSK p17; V 0.53 |
| 7.3 Plejd försäljning plan 1 inkl. DAL-01, zoner | 1 | 32 | 32 | **Bekräftad** | E-BSK p17 |
| 7.4 Förregling över inbrottslarm (zoner) + nattlås | 8 zoner | 3 | 24 | Antagen | E-BSK p17 |
| 7.5 Programmering och injustering | 1 | 80 | 80 | **Bekräftad** (scope) | E-BSK p17 "all programmering" |
| 7.6 Doslock plan 2 | 30 | 0.1 | 3 | Antagen | E-BSK p16 |

**8 Nöd/hänvisning (4 h in base)**
| Post | Mängd | Tim | Status | Källa |
|---|---|---|---|---|
| 8.1 Handstrålkastare elrum | 1 | 0.2 | **Bekräftad** | E-BSK p19 |
| 8.2 Provning skarpt läge 1 h | 1 | 4 | **Bekräftad** | E-BSK p25 |

**9 Kraft: uttag & anslutningar (476 h)**
| Post | Mängd | h/enh | Tim | Status | Källa |
|---|---|---|---|---|---|
| 9.1 **Elbilsladdare 11 kW, matning + brytare** | 4 | 8 | 32 | **Bekräftad** + Räknad (4 EV) | E-BSK p12; E-63-01-1100 |
| 9.2 VPS-centraler 32 A: matning/avslutning | 8 | 4 | 32 | Räknad | E-63-8-01 VPS-1…8 |
| 9.3 Verkstadsplatser: anslutning billyft + uttag | 20 | 2 | 40 | Räknad (≈) | E-63-01-1100 VPS ×9 + "VPS x2" ×6; E-BSK p12; E-60-4-01 |
| 9.4 Anslutningsledning 5G2,5 till manöverpanel lyft | 5 | 2 | 10 | Räknad | E-63-01-1100 |
| 9.5 Uttag elrulle 2900 ÖFG (EL) | 30 | 0.9 | 27 | Räknad | E-63-01-1100; V 0.68 |
| 9.6 Uttag i golvbox GB/GB1 | 21 | 0.4 | 8.4 | Räknad | E-63-01-1100 |
| 9.7 S/F/TV/US | 47 | 0.7 | 32.9 | Räknad | E-63-01-1100/1110 |
| 9.8 Pentry/kök M/K/KM/DM/TM/T/H | 24 | 0.8 | 19.2 | Räknad | E-63-01-1100/1110; A-46-4-1010 |
| 9.9 Dörr-/portautomatik DA + P (brandsäker kabel) | 9 | 2.5 | 22.5 | Räknad | E-BSK p6, p12; BSB p10 |
| 9.10 Ridåvärmare R, truckladdare TL, EX-uttag | 6 | 2 | 12 | Räknad | E-63-01-1100 |
| 9.11 CEE 3-fas 16 A i VPS-inredning | 16 | 1.1 | 17.6 | Räknad (2/station) | legend item 1; V 1.10 |
| 9.12 Säkerhetsbrytare (20 × 1) + förberedande matningar LB/avgasrullar/fläktar/SÖE/nätverk/brandlarm 1×10 A/passage (16 × 3) | — | — | 68 | Antagen | E-BSK p6–7, p13; V 4.92 |
| 9.13 Uttag miljöbelysning MB via relä | 6 | 0.8 | 4.8 | Räknad | E-63F; E-BSK p18 |
| 9.14 Gruppledningar kraft EQLQ | 3 000 m | 0.05 | 150 | Antagen | V 0.045 |

**10 Tele/RWC (14 h)**
- 10.1 RWC-larm komplett: 2 × 4 = 8 (Räknad, E-64-01-1100; E-BSK p20).
- 10.2 RJ45 vid LB02/03/05: 3 × 1 = 3 (Räknad, E-BSK p13/p20).
- 10.3 Högtalaruttag DATA.R styrning: 3 (**Bekräftad**, E-BSK p20).

**11 Kontroll, besiktning, DoU, garanti (228 h)**
- 11.1 Egenkontroll, isolationsmätning, funktionsprov 120 + samordnad provning 16 = 136 (Antagen; E-BSK p24–25; AF p13, p15).
- 11.2 Besiktningar PAB: 8 × 6 = 48 (Antagen; AF p21).
- 11.3 Nätägaranmälan Telge Nät: 4 (Antagen; E-BSK p8).
- 11.4 Driftgenomgång: 4 tim × 2 pers = 8 (**Bekräftad** 4 h; E-BSK p28).
- 11.5 Garantiservice: 4 besök × 8 = 32 (**Bekräftad**; E-BSK p28).

**12 Ledning, samordning, tillägg (620 h)**
- 12.1 Arbetsledning: 8 % of montage (moment 3–10 = 2 603 h) = 208 (Antagen).
- 12.2 Samordning sidoentreprenörer: 40 (Antagen; AF p7 "utan ersättning").
- 12.3 Byggmöten: 16 × 2 = 32 (AF p16).
- 12.4 Tillägg pågående verksamhet/etapper: 10 % of montage = 260 (Antagen; AF p8).
- 12.5 Höjdtillägg/lift in workshops (UK = 5000–5100 ÖFG): 80 (Antagen; E-61-01-1100).

**Optioner (separate)**
- **Opt A, VVS apparatskåp AS01/AS02 entresol**: 2//FXQJ 4x35/16 ≈ 2 × 80 m × 0.15 + 4 avslutningar × 3 + 2 grupper × 3 = **42 h** (E-BSK p5, p13; E-63-01-1090/1100/1110).
- **Opt B, hänvisningsarmaturer N1/N2**: 26 × 0.6 + 260 m × 0.05 = **≈29 h** (E-BSK p5; E-63F).
- Bid-form options for kyl/fläktluftsvärmare: not estimable, ask the client.

**Riktpris split:** distribute moment 6/9 by the zone counts above (plan 2 = all of sheet 1110). Distribute common moment (1, 2, 11, 12) pro rata to montage hours.

---

## 8. Questions, risks, missing documents, contradictions

**Frågor under anbudstid**
| # | Fråga | Varför | Poster | Källa |
|---|---|---|---|---|
| F1 | Är nödbelysning/hänvisning grundomfattning eller option? Utöver handstrålkastare? | BSK says both | 8.x, Opt B | E-BSK p5, p19–20; Bilaga 1 p9; BSB p15 |
| F2 | Who removes existing armaturer and kanalisation? | "byta ut" vs "annan entreprenad" | 3.2, 3.3 | E-BSK p16 vs p22 |
| F3 | Does EE pull Kat6, or MotorIT? | BSK Kat6 vs AF side contract | 5.7, 10.x | E-BSK p20; AF p7 |
| F4 | Who completes brand-/utrymningslarm and moves its central? | BSB demands it; not in E-BSK | 9.12 | BSB p16–17; AF p7 |
| F5 | Bid-form options kyl/fläktluftsvärmare: Rör documents are missing | cannot be estimated | Options | xlsx A12–A16 |
| F6 | How to report per-central and 2 options when the form has 1 El row/area and 1 option row? | format | 4.x, Opt A/B | E-BSK p5, p13; xlsx |
| F7 | "Ny elservice" side contract vs "Befintlig servis 400A"? Load data for +4 × 11 kW? | servis/capacity | 4.6, 9.1, 11.3 | AF p7; E-BSK p8, p12 |
| F8 | Completion date, working hours (kväll/helg), Tanka shutdown windows | vite + productivity | 2.x, 12.4 | AF p18 AFD.45, p19 |
| F9 | Restaurang and lackering in or out of scope? | 8 L3k drawn in RESTAURANG | 6.3, 6.1 | E-BSK p3; Bilaga 1 p3; E-63F-01-1110; BSB p5 |
| F10 | VPS: 8 centrals vs ~21 place markers. Who supplies the VPS central (BE or Bilia)? Detail E-60-6-01? | quantity/scope | 9.2, 9.3, 5.6 | E-BSK p12; E-63-8-01; E-63 legend; E-61 pos 10 |
| F11 | "INREDNING NISSAN ENLIGT SENARE BESKED" | open scope | 9.x | E-63-01-1100 |
| F12 | Correct sheet number for E-61-01-1100, and valid revision dates | doc control | — | title block; AF p4 |

**Risks (work, in hours)**
| Risk | Range | Handling |
|---|---|---|
| L1i 825 is not one label per fixture, or ceilings need new grid | 0 / +150 h | i kalkylen (verify) |
| Tanka temporary power needs several shifts, night work, UPS | +0 / +45 h | i kalkylen + fråga F8 |
| Inventory finds more centrals to replace (p13 lists only "Exempel") | +0 / +120 h | förbehåll |
| Existing A1 needs rebuilding for new huvudledningar (p12) | +0 / +40 h | förbehåll |
| Demontering falls to EE and existing fixtures ≫ 196 | +0 / +250 h | fråga F2 |
| Kat6 network falls to EE | +0 / +150 h | fråga F3 |
| Brand-/utrymningslarm falls to EE | +0 / +300 h | fråga F4 / förbehåll |
| VPS places 8 → 20+ | +0 / +72 h | fråga F10 |
| Occupied building, kväll/helg, staging (beyond 12.4) | +130 / +520 h | förbehåll |

**Contract risks (AF's own terms)**
- Vite 0,5 % of riktkostnaden per påbörjad vecka with no completion date (AF p19 AFD.511 + p18 AFD.45). Förbehåll: date in contract, vite cap, own delay only.
- 500 000 kr per key-person swap (AF p15). Förbehåll/cap.
- No indexation of timpriser or riktpris (AF p20 AFD.614). i kalkylen + förbehåll.
- 50/50 sharing of over-/underrun, ÄTA riktprisjusterande (AF p4, p14).
- Samordning without compensation (AF p7).
- ÄTA < 10 % gives no time extension (AF p18).
- Resor/traktamente not reimbursed (AF p20).
- Efterbesiktning at contractor's cost (AF p22).
- Bygglov not granted, KA not appointed (AF p8–9). Förbehåll.

**Missing / referenced-but-absent**
- "DETALJ E-60-6-01" (E-61-01-1100 pos 10).
- Kontrakt with timpriser/arvode (AF p4, p20).
- Rör/VS/vent handlingar (xlsx options; E-BSK p6 "övriga entreprenörers handlingar").
- SÖE handlingar (E-BSK p21).
- Riskutredning brandfarlig vara / EX zones (BSB p7–8; E-BSK p12).
- Readable enlinjeschema (Bilaga 2 has no text).
- A set is only SYSTEMHANDLING.

**Contradictions**
1. Nödbelysning/hänvisning: scope vs option (E-BSK p5/p20).
2. AF dates swapped: EL 04-29 vs actual 04-25; BSB 04-25 vs actual 04-29 (AF p4).
3. AF "Ny elservice" side contract vs E-BSK "Befintlig servis om 400A nyttjas" (p8).
4. Byta ut armaturer (p16) vs demontering i annan entreprenad (p22).
5. Restaurang excluded (E-BSK p3) vs L3k in restaurang (Bilaga 1 p3; E-63F-01-1110). BSB p5 says Bilia runs the restaurant.
6. E-61-01-1100 title block reads E-61-01-1110 / ÖVERPLAN PLAN 11.
7. Per-central pricing (E-BSK p13) and 2 options (p5) vs bid form with 1 El row/area and 1 option row.
8. Kat6 in EE (E-BSK p20) vs Datanät MotorIT (AF p7).
9. VPS central "ingår i BE" (E-BSK p12) vs "TILLHANDAHÅLLS AV BILIA" (E-63 legend).
10. Apparatskåp LB02/03/05 written as base text (p13) and drawn on the plans, but is an option (p5).
11. 196 existing fixtures (miljöinv. p4) vs ~1 560 new.

---

## 9. Pages to mask for the demo

**AF**
- p1: "Bilia AB", org.nr.
- p3: Bilia, "Morabergsvägen 12, 152 42 Södertälje", "Släpvagnen 1".
- p4: Bilia.
- p5: Plan57 PM name, e-mail, phone.
- p7: MotorIT.
- p15: PM name; client ombud name (Bilia AB).

**E-BSK (`…/EL/E-BSK.pdf`)**
- p1 cover: PrimaPlan address, phone, e-mail.
- p2–28: header "Bilia Södertälje" plus footer path "P:\Projekt\250227 Bilia Södertälje\…".
- Volvo/Nissan in body text on p10, 11, 12, 16, 18. Tanka p12, p22. Telge Nät p8. Carspect p3.
- p28: consultant's signature name.

**Other EL documents**
- E-HF p1: header and approver name.
- Bilaga 1 p1–9: "Bilia Södertälje" header plus PrimaPlan footer with address/phone/e-mail; p9 has the file path.
- Bilaga 2 p1 (text); p2–9 title blocks are outlined vectors, so check them visually.

**All 11 E sheets**
- A0+ title block (x 5300–5580, y 2018–2181): "BILIA SÖDERTÄLJE" ×2, "KV SLÄPVAGNEN", "Morabergsv. 12…", "PRIMAPLAN AB", "08-517 299 10", consultant's name.
- Also mask the empty BESTÄLLARE box (y 1933–2016), which possibly holds a vector logo. There are no images on any sheet.
- A1 sheets: E-60-4-01 (x 2040–2330, y 1320–1485) plus vertical path string (2330,882)–(2339,1503). E-63-8-01 (x 2085–2370, y 1365–1527).
- E-63-01-1090/1100/1110 legend: "VPS - TILLHANDAHÅLLS AV BILIA EE ANSLUTER" at (5346,120)–(5569,129).
- Room labels on E-61-01-1100, E-63-01-1100, E-63F-01-1100, E-64-01-1100:
  - VOLVO (828,1749)–(869,1760) and (1348,1878)–(1389,1889)
  - NISSAN (538,1473)–(582,1484)
  - "INREDNING NISSAN ENLIGT" (477,1299)–(627,1312)
  - HERTZ (1824,1350)–(1863,1361)
  - CARSPECT (2395,468)–(2459,479)

**BSB**
- p1: consultant firm.
- p2: Balder, three individuals with e-mails and phones.
- p2–22: header "Bilia Södertälje, Släpvagnen 1".
- p5: Bilia ×6, Volvo, Nissan, Balder, Carspect, Sverull, Tanka.
- Volvo/Nissan also on p8, 14, 15. p20: Morabergs.
- p23–24: brandskiss title blocks with name and phone.

**Other Övriga documents**
- Miljöinventering: p1 inventor name; p3 address, Balder, Plan57, e-mail; header on every page.
- Etappindelning: header on p1–8.
- Definition av områden: raster, check visually.

**A set and xlsx**
- A set: every page carries Bilia + Scharc + the architect's name + phone. Filenames "ENTRÉPORTAL VOLVO" and "VÅTRUMSUPPSTÄLLNINGAR VOLVO".
- xlsx: A1 "Anbudsformulär Bilia Södertälje", creator metadata = PM.
- All file names containing "Bilia" need renaming.
