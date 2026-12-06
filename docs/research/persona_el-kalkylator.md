# Estim demo review by a senior el-kalkylator: what I need to see, what to fix in one day, and what would make me walk out

Persona: senior el-kalkylator (electrical estimator), more than 20 years pricing stambyten (full riser and bathroom renewals), central and riser upgrades, and balcony work for BRF (housing cooperatives) and allmännyttan (public housing).

I took the three briefings as given. I also opened, read-only, a few files in `/Users/ibrahimasfadai/estim-os-data/projects/` so my examples use real numbers. I did not open test-sealed, change any file, or run any pipeline. My only scratch file is `/private/tmp/claude-501/s/897359175604/scratchpad/opalen_af.txt`, a text dump of the Opalen AF. Anything I infer is marked INFERRED.

---

## 0. Before A–E: which 3 projects I would want to see

The brief mentions "~240 flats", and that matches **HSB Brf Opalen** (`projects/hsb-opalen`). For the large stambyte I would rather see Opalen than Baggen:

| | Baggen (already in the prototype) | **Opalen (recommended)** |
|---|---|---|
| Size | 82 lgh (flats), 578 files, 564 of them scans | **240 lgh**, 5 buildings, 168 files, built 1972 |
| Volt answer key | **None** (project.json: "No Volt calculation, offer or filled-in bid form"). The 7.7 Mkr is a figure from a meeting, and the prototype's norms are scaled to hit it (×1.193 / ×1.285) | **Offert 261 = 19 100 000 kr exkl. moms.** That is 79 583 kr/lgh, with a per-lgh price structure and an á-prislista (unit-price list) |
| E-drawings | None (only scanned A-ritningar and 1979 originals) | **30 vector A1 sheets** (E61-1-101…503, E63-1-101…503) with a text layer and a legend ("FÖRKLARINGAR") |
| TB/AF | Partly reviewed in the prototype | TB 10 pages (AMA EL 22, ABT 06). AF has clean clauses with kronor amounts (see §A4) |

Real Opalen data an estimator would recognise:

- **TB s.3:** "Lägenheterna är matade med 1-fas och matade i serie och ska bytas till separata TN-S system (5-ledarsystem)". The scope also includes new mätarblock (meter blocks) for IMD (individual metering) and contact with the network owner.
- **TB s.4:** "Entreprenören ska redovisa en komplett á-prislista" with 9 named items, plus an "Option: Kostnad ska redovisas separat" for lighting in common areas (trapphus, källarkorridor, tvättstuga, förråd, cykelrum…).
- **Volt Offert 261:**

  | Group | Line | Qty × á-pris | Sum |
  |---|---|---|---|
  | Base | Centraler | 240 × 5 000 | 1 200 000 |
  | Base | Stigare (risers) | 240 × 6 500 | 1 560 000 |
  | Base | Projektering (design) | 240 × 1 500 | 360 000 |
  | Options | Elinstallationer i lägenheter | 240 × 39 000 | 9 360 000 |
  | Options | Golvvärme (floor heating) | **260** × 5 500 | 1 430 000 |
  | Options | Downlights | 260 × 3 000 | 780 000 |
  | Options | Servis-/tvättstuge-/fastighetscentraler | 5 × 170 000 | 850 000 |
  | Options | IMD | 240 × 2 500 | 600 000 |
  | Options | Belysning allmänt (common-area lighting) | 800 × 3 700 | 2 960 000 |

  - Base is 3.12 Mkr; options are 15.98 Mkr; total 19.1 Mkr. The arithmetic checks out.
  - Á-prislista in the offer: Vägguttag 2 500, Strömställare 1 000, Belysningspunkt 3 000, Dimmer 2 000, Ny gruppledning 4 000, Spisomkoppling 1 000, Kabelreparation 5 000, Byte alt. badrum 4 000, DCL 300.

My recommended set of three:

1. **Opalen**: large stambyte, about 240 lgh, occupied flats.
2. **Brf Karolinagården**: 14 laddboxar (EV chargers). It is already in the prototype; just show it from the start.
3. One of:
   - **Kv Venus**: balcony replacement, 704 lgh, option logic, Volt offer with article quantities (Offert 243, 22 000 000).
   - **LSS Vallentuna Berga**: new build. Volt's full Sektionsdata/Wikells kalkyl is available (1 218 700 kr; offer 322 for 1 220 000 kr was accepted), with real typrum (room-type) hours.

   Pick Venus if you want to show scenario/option logic and a contractor-risk finding. Pick LSS if you want to show that your norms match Sektionsdata line by line.

If the founders cannot build Opalen in a day: keep Baggen as the deep walkthrough. But label its hours "Estims förslag (ej Sektionsdata)", hide or relabel the 7.7 Mkr comparison, and fix the "saknas" (missing) flags (see C).

---

## A. What I need to see in 20–30 minutes, ranked

**1. Each post (line item) of the kalkyl, built up in a way I can follow.** This is what earns trust.
- For any line I click, I want the whole chain on one screen: mängd (quantity) × tid/enhet (hours per unit) = timmar → × timpris (hourly rate). Then material bruttopris (list price) − rabatt (discount) = netto, + materialpåslag (markup) → á-pris (unit price) → summa.
- There should be **two source chips**:
  - one for the **quantity**: TB page and line, drawing and box, or the Excel row;
  - one for the **norm**: an ATL/Sektionsdata code such as "4.010 WC/Dusch, 17,52 h", "Volts erfarenhet", or "Estims förslag ±30 %".
- Today the prototype shows "82 lgh × 7,16 h = 587,1 h" with only a quantity source, and the kronor are switched off (PR=false).
- Why it matters: I lose money on norms and on missed posts, not on counting.

**2. Hours per lgh (per flat) as the headline number, broken down per typrum (room type), with a reference beside it.**
- Example from LSS (Volt's real Sektionsdata calc, new build, "2 rum och kök"):

  | Typrum | h |
  |---|---|
  | Kök (mindre) | 15,85 |
  | WC/Dusch | 17,52 |
  | Sovrum | 6,09 |
  | Vardagsrum | 9,52 |
  | Balkong | 3,69 |
  | Hall | 4,96 |
  | Mediacentral, 0,6 per lgh | 17,21 per unit |
  | **Total** | **67,95 h/lgh** |

  Material is 35 837 kr/lgh; brutto is 92 323 kr/lgh.
- For a stambyte in occupied flats I expect **new-build typrum + rivning (demolition) + ombyggnadstillägg (renovation allowance, roughly 15–30 %) + kvarboende-logistik (working around residents) − seriefaktor (series effect)**. Each as its own line, each editable.
- Baggen's prototype shows 70,2 h/lgh overall and 54,6 h/lgh for sections 1–4. Show me that next to Sektionsdata's 57,6–68 h, Volt's earlier jobs, and a range.

**3. The posts that are not on any drawing ("poster utan ritning").** These are where bids are won or lost. Each needs kronor and a reason:
- etablering/APD-plan (site setup)
- byggström and byggbelysning (temporary power and lighting)
- provisorisk matning kvarboende (temporary feeds for residents)
- projektering (design)
- relationshandlingar (as-built drawings)
- DoU (drift- och underhållsinstruktioner, O&M manuals)
- egenkontroll (self-inspection) and provning (testing)
- slutbesiktning and garantibesiktning (final and warranty inspections)
- föranmälan and färdiganmälan to the network owner (Telge Nät, Ellevio)
- IMD and mätarbyte (meter change)
- håltagning and brandtätning (penetrations and fire sealing)
- rivning and farligt avfall (demolition and hazardous waste: lysrör, PCB)
- arbetsledning (supervision)
- resor and parkering (travel, parking)
- service vehicle
- ställtid (start-up time per flat)

Volt adds these itself. On Venus they are 2 443 200 kr per option: 4/32/24 h per lgh, projektering 120 000, fäst- och kopplingsmaterial (fixings) 300 kr/lgh, relationsritningar 3 000 kr/lgh. Show them as a checklist with a status for each.

**4. AF risks turned into kronor.** Opalen gives concrete material:
- **AFD.511:** "Förseningsklausulerna kommer att bygga på deltidsmoment… för varje stam… Vite per påbörjad vecka är 35000 SEK ex moms." That means one week of delay on three stammar (risers) = 105 000 kr. The number of stammar is INFERRED and should be counted from the drawings.
- **AFD.614:** "Kontraktssumman skall vara fast utan indexreglering". This is copper and price risk over a long stambyte. Turn it into kronor: share of material × expected price rise × time to purchase.
- **AFD.23:** an ÄTA (change work) not reported in writing by the next site meeting "anses… ingå i kontraktssumman". This is a process risk to handle in the project, not in the price.
- **AFD.611:** ÄTA paid "enligt avtalad timprislista samt procentpåslag… i anbudet angivet påslag". **So the offer must state a timpris and a materialpåslag.** The tool has to prompt for this.
- **AFD.471:** 5-year warranty.
- **AFD.132:** working hours 07–17.
- **AFD.133:** kvarboende (residents stay in place).

Each risk needs a handling decision: **i priset** (in the price, how many kronor), **reservation/förbehåll** (stated in the offer), or **fråga** (ask the client by the deadline: AFB.25 is 2026-03-31).

**5. Á-prislista, options and ÄTA terms in the client's own structure.** For Opalen that means the 9 rows from TB s.4, the separate common-area lighting option, and timpris plus påslag for ÄTA. Each á-pris should be built up so it is clear that a single ÄTA item carries ställtid. That is why Volt's "Vägguttag 2 500 kr" is not wrong even though the item hours are about 0,7–0,9 h (INFERRED estimator judgement).

**6. Reconciliation against Volt's offer: the cost engineer's view.**
- Compare per section, then split the gap into: scope (missing or extra posts), quantity, norm hours, rate, material price, påslag/margin.
- One waterfall per project.
- Karolinagården as an example: estim 273 221 vs Volt 231 120 exkl. moms, +42 101 kr. The prototype's own explanation (the cable schablon, i.e. standard estimate) covers only about 9,4 k of that, so show where the other roughly 32,7 k comes from.

**7. A live test.** I type my own timpris (for example 620 kr/h, which is Volt's rate on Venus) and my rabatt, and the total moves. I change one quantity and the dependent posts follow. I click a number and land on the right page and box. This is the one live moment that is honest.

**8. Missing documents and questions, with dates.** Show AFB.25 "Sista dag för frågor 2026-03-31", AFB.32 "Anbudet… senast 2026-04-24", AFB.33 validity 90 days. Each question needs a "why" and the posts it affects. The Frågor och risker tab must be reachable from the menu.

---

## B. One day of work: 5 must-haves and 5 nice-to-haves

### Must-have 1: Turn the prices on, honestly, and show a cost summary ("sammanställning")
- Set `PR` to follow `st.priced`, or force it to true.
- Show a banner on every kronor view: **"Exempelprislista, inte Volts priser. Timpris och rabatt är era."**
- Kalkyl columns: Nr | Post | Mängd | Enh | Tim/enh | Timmar | Mtrl netto/enh | Mtrl summa | Á-pris | Summa | **Normkälla** (ATL / Sektionsdata code / Volt / Estim förslag) | **Mängdkälla** (chip) | Status.
- Summary block, from top to bottom:

  ```
  Arbete            X h × [timpris] kr/h          = …
  Material netto    brutto … − rabatt [..]%       = …
  Materialpåslag    [..] %                        = …
  UE / offerter     (e.g. Ellevio servis, konstruktör)  = … or "Saknar pris"
  Etablering, byggström, provisorier              = … (posts, not flat %)
  Projektering + relationshandlingar + DoU        = …
  Riskpeng (from risk register)                   = …
  Omkostnader / TG (täckningsbidrag) [..] %       = …
  ———————————————————————————————
  Anbudssumma exkl. moms                          = …
  per lgh / per laddpunkt                         = …
  Andel på Estims förslag (ej er norm/pris)       = ..% of total
  ```

What it looks like per case:

**Opalen.**
- Header: "240 lgh · 5 huskroppar · kvarboende · ABT 06 · fast pris utan index".
- Show the sections in Volt's own split, base vs options: Centraler / Stigare / Projektering / Lgh-installation / Golvvärme / Downlights / Fastighets- och tvättstugecentraler / IMD / Belysning allmänt (Option).
- Reference line: "Volt offert 261: 19 100 000 kr = 79 583 kr/lgh". Estim's per-lgh figure goes beside it.

**Karolinagården.**
- Header: "14 laddpunkter · 8 befintliga stolpar · direkt mot BRF (inkl. moms till kund)".
- Material: Witty Pro 11 kW × 14, Polebox 270 D × 6, Polebox 270 S × 2, RCBO typ A × 14, lastbalansering (LLM), 5G10 50 m.
- Labour: demontering motorvärmaruttag 14, montage, inkoppling, driftsättning/app, egenkontroll, documentation.
- Show **"per laddpunkt"**: Volt 16 509 kr exkl. moms (231 120 / 14) against estim 19 516 kr.
- Show **"Klimatklivet-bidrag 50 % = 144 450 kr; BRF:s nettokostnad 144 450 kr inkl. moms"**, and label the bidrag as the customer's own application.

**Venus (balcony).**
- Header: "704 lgh = Kometvägen 440 + Meteorvägen 264 · Option 1 / 2a / 2b / 3a / 3b".
- Each option gets its own summary block with the flats it applies to: **"Option 1: 264 lgh (Meteorvägen)"**.
- Per-lgh hours on top (Volt: 4 / 32 / 24 h per lgh at 620 kr/h).

**LSS (new build).**
- Use Sektionsdata's structure: Kapitel 1 Lägenheter m.m. 553 940 / 2 Allmänna lokaler 71 766 / 3 Kontorslokaler 111 505 / 7 Vårdlokaler 86 517 / 10 Ledningar, rör 101 095 / 18 Kraftförsörjning 293 873. Total 1 218 700.

### Must-have 2: A norm card per post, and an hours-per-lgh breakdown
In the source panel, add a "Tid" box under "Antalet":

```
Tid per enhet: 0,95 h  (Estims förslag, spann 0,7–1,3)
Jämförelse: Sektionsdata 13.112 Uttag 2-vägs Srl 0,65 h (nybygg) · +ombyggnadstillägg 25 % · Volt Venus n/a
Ingår: dosa, kabel FQ 3G1,5 ca 6 m, rör, montage, inkoppling. Ingår ej: håltagning (8.3)
```

On Översikt, replace the generic hours bar with a **per-lgh stack**: Rivning | Central + matning | Kök | Bad/WC | Sovrum | Vardagsrum | Hall | Brandvarnare | Ställtid/kvarboende. Each segment shows h/lgh and the source (typrum code or "förslag").

Real reference figures from Sektionsdata in LSS:
- Uttag 2-vägs Srl 0,65 h (another line 0,92 h)
- Downlight 0,93 h
- Kabelstege 0,48 h/m
- FQ 3G1,5 i flexrör 0,14 h/m
- Central 1×3p + 13×1p 9,56 h

What it looks like per case:
- **Opalen:** h/lgh plus a typplan multiplier (E63 sheets are type floors per building). Example (INFERRED layout): "E63-1-102 Hus 11 entréplan → typ 1 RK / 2 RK / 3 RK × antal".
- **Karolinagården:** h per laddpunkt (about 3–5 h including holder, termination and configuration; INFERRED norm), plus lastbalansering setup and driftsättning as separate posts.
- **Venus:** h/lgh per option.

### Must-have 3: Risk register in kronor ("riskpeng")
Columns: Risk | AF/TB ref (chip) | Formel | Exponering kr | Sannolikhet | Väntat kr | Hantering (I pris / Förbehåll / Fråga) | Post.

Example rows:
- **Opalen:**
  - AFD.511 vite (delay penalty) 35 000 kr per påbörjad vecka per stam. Exposure for 2 weeks × 3 stammar = 210 000; expected ≈ 40 000 → I pris.
  - AFD.614 fast pris utan index. Material ≈ X Mkr × 5 % = … → I pris or Förbehåll for copper.
  - AFD.471 5 years warranty → 2 servicebesök (Volt included these) → post.
  - AFD.23 ÄTA rule → process, 0 kr, note it.
- **Baggen:** etappvite (stage penalty) 3 500 kr per lgh and week, "jämkas ej" (cannot be adjusted). Example: 82 lgh × 1 week = 287 000 kr exposure. Today the prototype has "Ingen post i kalkylen" (no line in the calc) for this, which I would never sign.
- **Karolinagården:**
  - Missing servis/huvudsäkring data: 14 × 11 kW = 154 kW ≈ 222 A at 400 V if all charge at once, so lastbalansering is mandatory. Make it a question plus a reservation: "Uppgradering av huvudsäkring/servis ingår ej".
  - Holder compatibility (Witty Pro not on Polebox's list) → ask for a product approval or price an alternative.
- Replace the flat "oförutsett 5 %" with the sum of the risk register, and show it.

### Must-have 4: Á-prislista, options, ÄTA terms, and a reachable Anbud tab
- Add `fr` (Frågor och risker) to PNAV.
- Make the Anbud tab reachable.
- Add a section **"Á-prislista enligt TB s.4"** with 9 rows: Nr | Beskrivning | Tid | Material | Á-pris | Volt ref. Example: "1 Eluttag, 2-vägs jordat utanpåliggande · 0,8 h + ställtid 0,5 h · mtrl … · á-pris … · Volt 2 500".
- Add **"ÄTA: timpris … kr/h, materialpåslag … % (AFD.611)"**.
- Add **"Option allmänna utrymmen belysning: … kr"**, separate from the base price, because the TB asks for it separately.
- Venus: Options 1, 2a, 2b, 3a, 3b, each with flat count and price.
- Karolinagården: no á-prislista needed; instead list **"Ingår ej"** items: grävning (digging), servisuppgradering (service upgrade), betalabonnemang (payment subscription), bidragsansökan (grant application).
- The offer's placeholders ([DATUM], [NAMN]…) must be filled or visibly marked as fields to fill.

### Must-have 5: Reconciliation view (Avstämning) against Volt's offer
- Unhide `cmpView`. Present it as "Er kalkyl/offert" against "Estim". Do not pre-fill from a meeting; use the real offer.
- Per section: Volt kr | Estim kr | Diff | Cause (Omfattning / Mängd / Tid / Pris / Påslag).
- Plus a waterfall chart.

What it looks like per case:

**Venus Opt1.** Show that Volt priced Option 1 on 704 lgh even though the header says "Option 1 (Meteorvägen)" (264 lgh):
- Volt's own per-lgh items: 4 h × 620 = 2 480; FM 300; relationsritning 3 000; kapsling 117; personskyddsautomat (RCBO) typ A 663; 20 m EQLQ × 45,50 = 910; IP44 uttag 273; RQ 39 + 39. Sum 7 821 kr/lgh.
- On 264 lgh: 7 821 × 264 + 120 000 = **2 184 744 kr instead of 5 625 984 kr**. INFERRED; confirm with Volt which flats Option 1 covers.
- Also: "Relationsritningar 3 000 kr/lgh = 2 112 000 kr per option". To an estimator that is a hidden risk or margin buffer, not as-built drawings. Show it as such.
- Also: 2 828 DCL lamputtag against 4 × 704 = 2 816.
- Present this tactfully as "Risker i er egen kalkyl", not "ni har fel".

**Opalen.**
- Golvvärme and downlights at 260 against 240 lgh → "260 våtrum? Källa?" (INFERRED: some flats have two wet rooms; verify in the typrumsbeskrivning).
- The scope Volt put under "Optioner" (15.98 of 19.1 Mkr) is not an option in the TB, which only names common-area lighting as an option. That is a structural mismatch to point out.

**Karolinagården.** Split the +42 101 kr into cable schablon about +9 400 kr plus the rest per post.

### Nice-to-haves
1. **Drawing overlay with counts:** see §D, using the Opalen E63 sheets.
2. **Bemanning (crew) against the stage plan, with a vite check.** Example: "8 montörer → 18 veckor" against the client's stage plan. Show "risk att missa deltidsmoment: stam 4", with kronor from the risk register. Show this for Opalen as well as Baggen.
3. **Export buttons that actually produce something:**
   - Excel kalkyl, four tabs: Sammanställning / Poster / Á-pris / Risker.
   - Question letter "Frågor under anbudstid" as PDF or Word.
   - "Materiallista för prisförfrågan till grossist" (material list for a wholesaler quote).
   - Even static files are fine. Put Sektionsdata/Bidcon import and export on the roadmap slide.
4. **KFU / frågesvar (addenda and Q&A answers):** show that an answer changes posts with a diff. Example: "Svar: 6 lokaler, inte 9 → post 5.1: 9 → 6 st, −X h, −Y kr". Static is fine.
5. **"Granskat och signerat" layer:** per section, who changed what, old → new value, and a final "Kalkylator godkänner" with name and date before the offer. Shows that the estimator owns the final price.

---

## C. What would make me distrust the tool on the spot, and terminology

### Red flags in numbers and logic
- **A total that lands right on our own number.**
  - Baggen's norms scaled ×1.193 / ×1.285 toward 7.7 Mkr.
  - Pre-filled "vv 7 700 000 / 5 000 h / 3 500 000".
  - If someone from Volt sees a 7.7 Mkr match on a job where Volt has no kalkyl, the tool is dead. Show the gap honestly instead.
- **A flat "oförutsett 5 %" next to H-level risks that have "Ingen post i kalkylen".** For example etappvite 3 500 kr/lgh/vecka.
- **A flat 30 % rabatt on everything.** Discounts come from a rabattbrev (discount letter) per product group: luminaires, cable, apparatus and centraler all differ. Show the rabatt per group, or call it an example.
- **Etablering and projektering as flat percentages** instead of posts. For example, projektering on Opalen = 240 × 1 500 = 360 000 at Volt.
- **Wrong "saknas i underlaget" (missing from the tender).** On Baggen these all exist in the full FFU:
  - A-ritningar: "241209 HSARK…Kök Bad.pdf"
  - "K-Utlåtande håltagningar i bjälklag.pdf"
  - "Typrumsbeskrivning Hyresgästval"
  - "Anbudsformulär Baggen 250918.pdf"

  An estimator who knows the documents catches this in the first minute. Either load the full FFU or write "saknas i uppladdat urval (8 av 578 filer)".
- **Quantities that do not reconcile, without a note.** "83 kök / 87 badrum / 82 lgh" needs a one-line explanation, as does Opalen "260 vs 240".
- **Moms (VAT) mixed up.**
  - UE to GE/TE (subcontractor to main contractor) means **omvänd betalningsskyldighet** (reverse-charge VAT in construction). Volt's Opalen offer states this.
  - A direct offer to a BRF is shown incl. moms (Karolinagården 288 900 incl. = 231 120 exkl.).
  - Show which regime applies.
- **"Bekräftad" (confirmed) set by the AI.** Only I confirm.
- **Kronor with no source and no "förslag" label.**
- **Status always "Utkast" and placeholders like [PRIS]** in a document called ANBUD.
- **Inconsistent counts:** "70 poster" in one place, 69 in another; NAVI says 21 while the real count is 23. Small, but they suggest the numbers are not checked.
- **Missing basics. I check for each of these:**
  - ÄTA timpris and påslag
  - indexering (yes/no; Opalen: none)
  - vite
  - garanti (5 years)
  - etablering
  - byggström
  - provisorier
  - projektering
  - relationshandlingar
  - DoU
  - egenkontroll and provning
  - besiktning
  - nätägaranmälan
  - IMD
  - håltagning and brandtätning
  - avfall and farligt avfall (lysrör, PCB; asbest inventory in 1970s buildings)
  - arbetsmiljö (work environment: BAS-U coordination, lift or ställning, buller/damm in occupied flats)
  - arbetsledning
  - resor and parkering
  - ställtid per lgh
  - service visits (Volt includes 2: before the 2-year and 5-year inspections)
- **Saying "EBR" for building wiring.** EBR (Energiföretagen) is for grid work. Say **ATL / ackordstidlista** (piece-rate time list) and **Sektionsdata El (Wikells): kapitel, byggdel, typrum**.

### Terminology the UI must use correctly (Swedish, with English gloss)
- FFU (förfrågningsunderlag, tender documents); KFU (kompletterande förfrågningsunderlag, addendum); frågor och svar under anbudstid (Q&A during the bid period)
- AF (administrativa föreskrifter), AFB/AFC/AFD codes. Never key on the clause number alone; it varies by AMA AF edition.
- TB (teknisk beskrivning) / rambeskrivning (framework description, used in totalentreprenad); AMA EL 22; SS 436 40 00 (Elinstallationsreglerna); SS 437 01 02
- Entreprenadform (contract form): totalentreprenad (TE, design-and-build) / utförandeentreprenad (build-only) / generalentreprenad (GE); UE (underentreprenör, subcontractor); ABT 06 / AB 04 / ABT-U 07
- Anbud (formal bid in a tender) vs **offert** (quote to a private customer). Karolinagården is an offert.
- Anbudsformulär (bid form); huvudanbud / sidoanbud (main bid / alternative bid); option; reservation / förbehåll (qualification); giltighetstid (validity)
- Mängdförteckning (bill of quantities); post (line item); mängd (quantity); enhet (unit); á-pris (unit price); á-prislista (unit-price list); ÄTA (ändrings-, tilläggs- och avgående arbeten, variations); löpande räkning (cost-plus)
- Tid/enhet (hours per unit); ställtid (start-up time); ombyggnadstillägg (renovation allowance); seriefaktor (series effect); typrum (room type); typlägenhet (flat type); typplan (type floor)
- Bruttopris (list price); rabattbrev (discount letter); nettopris; materialpåslag (markup); omkostnader (overheads); **TB/TG (täckningsbidrag/täckningsgrad, contribution margin)**; riskpeng (risk allowance)
- Etablering (site setup); APD-plan (site layout plan); byggström (temporary construction power); provisorisk matning (temporary feed); kvarboende (residents staying in place); evakuering (rehousing)
- Servis (service connection); serviscentral / fastighetscentral (main distribution board); huvudledning / stigarledning (riser); lägenhetscentral (flat distribution board); gruppledning (final circuit); omtrådning (re-wiring in existing conduit); kanalisation (conduit and trunking); TN-C → TN-S (4- to 5-conductor system)
- JFB (jordfelsbrytare, RCD) typ A / typ B; personskyddsautomat (RCBO); 30 mA; DCL (lamp connector); Perilex (cooker socket)
- IMD (individuell mätning och debitering, individual metering); MID-godkänd mätare (MID-approved meter); M-Bus
- Håltagning (penetrations); brandtätning (fire sealing); infästning / fäst- och kopplingsmaterial (fixings and terminations)
- Projektering (design); relationshandlingar (as-built documents); DoU (drift- och underhållsinstruktioner, O&M manuals); egenkontroll (self-inspection); slutbesiktning / garantibesiktning (final / warranty inspection); garantitid (warranty period)
- Vite (liquidated damages); förseningsvite / etappvite / deltidsmoment (delay / stage penalties / interim milestones); fast pris utan indexreglering (fixed price, no indexation)
- EV jobs: laddbox / laddpunkt (charger / charging point); lastbalansering (load balancing); effektvakt (power monitor); motorvärmaruttag (engine-heater outlet); Klimatklivet (Naturvårdsverket grant)
- Omvänd betalningsskyldighet (reverse-charge VAT in construction)
- Minor point: "Moment" is acceptable for the sections, but Sektionsdata says **kapitel** and **byggdel**. Consider "Avsnitt" or "Kapitel" for sections and keep "post" for lines.

---

## D. CAD/drawing viewer: yes, but only a PDF sheet with an overlay

**Is it needed for this demo?** Yes, as a PDF sheet viewer showing what was counted. The first thing I will say is "visa var de 507 sovrumsuttagen sitter" (show me where the 507 bedroom outlets are). Stiimo, Trimble and Drawer all show counts on the drawing. Brickanta does not, and that is your opening.

The prototype already has page images with boxes. Baggen only has scanned A-ritningar, though, so there are no E-symbols to show. Opalen is the right project to show it on.

### Minimum version that would convince me
Build it on Opalen E63-1-102 (A1, vector, with a text layer). I counted the type tags in the text layer:

| Tag | Count |
|---|---|
| L3i | 24 |
| L1t | 8 |
| L5v | 8 |
| TM | 8 |
| BEL | 10 |
| GV | 9 |
| HT | 9 |
| P | 8 |
| K | 8 |
| FL | 8 |
| DM | 8 |
| L (luminaire-type tags) per E63 sheet | 36–46 |

The legend "FÖRKLARINGAR" is also readable as text: "INFÄLLT UTTAG 2-VÄGS", "SPISUTTAG… PERILEX 16A 5G2,5", "1-VÄGSUTTAG MED KLAFFLOCK IP44 TVÄTTMASKIN 1400mm ÖG", "STRÖMBRYTARE MONTERAS 1000mm ÖG", "KABEL EXQ, EQQ ELLER FQ 3-LEDARE 1,5mm²".

What to build:
1. Pre-rendered PNGs of 1–3 sheets.
2. Coloured boxes per symbol type, from `pdftotext -bbox` text tags, with a count chip per type, e.g. "L3i: 24".
3. The legend crop shown beside the sheet.
4. Click a chip → the kalkyl post. Click a post → the sheet with its boxes.
5. A **typplan multiplier**: "Detta typplan × N plan = …".
6. Status "Förslag" (proposal) on every machine count, plus a "Granska" queue that lists the uncertain items first.

Show three honest gaps, as Stiimo does with its "oklar beteckning" (unclear designation) bucket:
- **E63-1-302** has only 90 characters of text (INFERRED: raster or flattened). Show it as "kunde inte läsas automatiskt, granska manuellt".
- **The E61 sheets'** text layer is font-encoded and unreadable. These need image reading; mark them "ej räknade".
- **Tag mismatch:** the drawings use L1t / L3i / L5v, while Bilaga 2 Armaturförteckning lists D1t, D2t, D3i, D4t, D5v, D6t/D6v. INFERRED, needs checking. This becomes a question to the client: "Vilken armaturtyp avser L3i?" That is a strong demo moment.

For **Karolinagården** there are no drawings. Show the product sheet (Witty Pro, Polebox 270) with the box on "22 kW XVL122CLM" against the ordered 11 kW, and the holder list. That is the "drawing" for that job.

For **Venus**, show the A-ritningar balcony sheets with balcony counts per facade. Venus has no E-drawings.

### Overkill for now
- DWG/IFC viewing or editing
- layers
- measuring tools and scale calibration
- live symbol detection
- revision overlay

**Cable lengths:** in a stambyte, lengths come from per-lgh schablon (våningshöjd × plan + horisontell dragning + 10 % spill) rather than from drawings. Show that formula as a post. It is more honest than pretending to measure.

---

## E. Three questions I would ask, and what the founders must have ready

**1. "Var kommer tiderna och priserna ifrån, och kan jag köra med mina egna?"** (Where do the hours and prices come from, and can I use my own?)

Be ready to say:
- Today, hours are Estim's proposals with a range, checked against reference figures. The engine was calibrated on Volt's LSS Sektionsdata kalkyl (131 rows).
- Prices are a sample list.
- Next step: import Volt's timpris, rabattbrev, ATL/Sektionsdata codes and past offers, and export to Sektionsdata/Excel.
- A post without a norm or price shows "Saknar pris". It is never hidden in the total.
- Have the "andel av totalen på Estims förslag" (share of the total resting on Estim's proposals) figure ready.

**2. "Hur ofta har ni fel, och vad missar ni?"** (How often are you wrong, and what do you miss?)

Be ready with real figures on the projects that have an answer key:
- Venus options against Volt Offert 243.
- Opalen total against 19.1 Mkr.
- Karolinagården against 231 120.
- How many material errors out of 20 audited posts.
- How many key posts were missed.

Also show one post where Estim is wrong and explain why. Do not claim a single accuracy percentage.

**3. "Vad händer när KFU eller frågesvar kommer, när jag ändrar en mängd, eller när kunden byter anbudsformulär? Gör jag om allt?"** (What happens when addenda or Q&A answers arrive, when I change a quantity, or when the client changes the bid form? Do I redo everything?)

Be ready to say:
- My edits are kept; they are never overwritten.
- A new version shows a diff per post in hours and kronor.
- The client's anbudsformulär and á-prislista structure is followed.
- Who signs: "verktyget föreslår, kalkylatorn godkänner" (the tool proposes, the estimator approves).

**Backup questions to prepare for:**
- "Hur skiljer ni er från Stiimo/Sektionsdata och Brickanta?" Answer: the whole chain from FFU and AF to a priced kalkyl with risk in kronor and reconciliation against our own offer. Stiimo starts from drawings; Brickanta stops at qualitative risk.
- "Var lagras våra underlag, och hur hanterar ni GDPR?" Tenant names on Baggen's drawings are flagged.
- "Vad kostar det?" For reference: Stiimo 590–7 990 kr/user/month, Sektionsdata from 799 kr/month, Brickanta about €890/user/month.

---

## Files I referenced (read-only)
- `/Users/ibrahimasfadai/estim-os-data/projects/hsb-opalen/estimate/Offert.pdf`
- `/Users/ibrahimasfadai/estim-os-data/projects/hsb-opalen/tender/00001. HSB/AF_ABT06-Opalen.pdf`: AFB.25, AFB.32, AFB.33, AFD.23, AFD.132, AFD.133, AFD.471, AFD.511, AFD.611, AFD.614
- `/Users/ibrahimasfadai/estim-os-data/projects/hsb-opalen/tender/FFU_Opalen_2025-12-19/2025-12-19/E/PDF/`: `Teknisk Beskrivning El- & Telesystem.pdf` (s.3–4), `Bilaga 2 Armaturförteckning.pdf`, `E63-1-*.pdf`, `E61-1-*.pdf`
- `/Users/ibrahimasfadai/estim-os-data/projects/lss-vallentuna-berga/estimate/Kalkyl Wikells.pdf` and `Offert 322.pdf`
- `/Users/ibrahimasfadai/estim-os-data/projects/kv-venus/estimate/Offert Kv. Venus.pdf`
- `/Users/ibrahimasfadai/estim-os-data/projects/*/project.json` (all 27 projects listed)
- Scratch: `/private/tmp/claude-501/s/897359175604/scratchpad/opalen_af.txt` (text dump of the Opalen AF)