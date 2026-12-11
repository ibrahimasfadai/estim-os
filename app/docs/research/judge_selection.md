# Demo selection report for Mon 2026-12-07: three demo projects for Estim

Everything was read-only. I did not open `test-sealed/` and I ran no pipeline and no paid model. I spot-checked these facts myself:
- **Opalen offer lines** (`pdftotext` lines 624–646): 1 200 000 + 1 560 000 + 360 000 above a heading "Optioner", then 9 360 000 + 1 430 000 + 780 000 + 850 000 + 600 000 + 2 960 000. Anbudsbelopp 19 100 000.
- **Bilia E-63F-01-1100 text layer:** 825 "L1i", 290 "L3k", 39 "L6i", 37 "L9s".
- **Bilia E-BSK p12:** "strömförsörjning av 4st elbilsladdare 11kW" and the line about the Tanka station.
- **Karolinagården:** `counts.tender = 0`. It has only `estimate/Offert nr 198.pdf`, `estimate/BRF Karolinagården.docx`, `other/Witty Pro.pdf` and `other/Produktblad Polebox270.pdf`.
- **Not covered by any scout:** `upplands-herrgarden-stambyte`. Its project.json says "Not usable: the main FFU is missing; only a 1-page KFU note and 9 scanned drawings of another property." Excluded.

Base path is `/Users/ibrahimasfadai/estim-os-data/projects/<slug>/` unless stated otherwise. INFERRED marks my own judgement.

---

## 1. Scored comparison of the strongest candidates

**How the scores work.** Each column is scored 0–5, then weighted:
- Hooks: how strong and expert-relevant the story is (×2)
- Key: whether Volt's real offer exists and how detailed it is (×2)
- Engine: real engine output exists (×1)
- Viewer: drawing quality for a source/drawing viewer (×1)
- Safe: privacy and confidentiality, where 5 means safe (×1)
- Build: effort to have it ready tomorrow, where 5 means cheap (×1)

The maximum is 40.

| Candidate | Type / size / client | Hooks | Key | Engine | Viewer | Safe | Build | **Total** | Notes |
|---|---|---|---|---|---|---|---|---|---|
| **kv-venus** | Balcony outlets, 704 flats, HSB BRF; Volt is UE to JWD; ABT 06 TE; offer 22.0 MSEK | 4 | 5 | 5 | 2 | 3 | 4 | **32** | Only case with v2 engine output (venus_dev_2, venus_holistic2). Offer 243 has hours per flat, articles and unit prices. No E drawings, no AF. |
| **hsb-opalen** | Stambyte, 240 flats, HSB BRF; UE to JWD; ABT 06 TE; offer 19.1 MSEK | 5 | 3 | 1 | 4 | 3 | 2 | **26** | Vector E63/E61 sheets with text, armaturförteckning, AF and letter with takpris. Key is per-flat prices only. No run, and a run is blocked by the owner's "no new tender" rule (50–100 USD). |
| **valhalla 2 & 5** (public zip) | Stambyte, 81 flats, HFAB allmännytta; GE utförande **AB 04**; about 40 MSEK estimate | 5 | 1 | 1 | 5 | 5 | 2 | **25** | About 88 A1 vector E sheets with text. "Armaturernas antal är ej specificerade". Public, so not confidential. Using it spends unseen data. |
| **brf-karolinagarden** | 14 EV chargers, small BRF, direct offer; 288 900 incl. VAT | 3 | 4 | 1 | 1 | 3 | 5 | **24** | No tender at all. The UI dataset `kar` already exists. The key has articles but no unit prices. |
| **lss-vallentuna-berga** | New-build LSS home, 6 flats; Volt is UE to Skanska Direkt; 1.22 MSEK | 3 | 5 | 1 | 1 | 3 | 3 | **24** | Real Wikells calculation (about 780 h) plus the accepted offer. It is the price-book source, so leakage: never present it as a blind run. Tender is a 2-page e-mail. |
| **bilia-sodertalje** | Commercial car-dealership rebuild while operating, about 9 500 m²; Bilia AB; cost-plus with riktpris (target cost) | 5 | 0–1 | 1 | 5 | 3 | 2 | **23** | Best vector E set in the data. Has 4 × 11 kW chargers, 7-area riktpris, a must-never-lose-power system and EX areas. No answer key. |
| **baggen-7-22** | Stambyte, 82 flats + förskola; Teoge (the UI says MCK Fastighets AB); GE, ABT 06 | 4 | 2 | 3 | 1 | 2 | 5 | **23** | UI dataset `bag` exists. Only a v1 run (13.7 M against Volt's ≈ 7.7 M, +78 %). Drawings are raster only, with handwritten tenant names. |
| **harholmen-8** | Stambyte, 126 flats, Stockholmshem (LOU) | 4 | 1 | 1 | 4 | 3 | 2 | **20** | Vector huvudledningsscheman. The AF carries Volt markup that must be stripped. Contradiction: 84 vs 126 flats. |
| **luthagen-49-2** | Stambyte + vårdcentral, 52 flats, private landlord | 4 | 1 | 1 | 2 | 4 | 2 | **19** | The only real tender text for a substantial EV scope: "24st elbilsladdare… 11kW… lastbalansering" (rambeskrivning el p11). |
| **ostermalms-torg** | New-build pavilions, Stockholms stad | 3.5 | 0 | 1 | 3 | 4 | 2 | **19** | Symbols have no text layer. AF and armaturförteckning are missing. |
| **baron rogers** (public zip) | 199 flats, Poseidon, ABT 06 with index; 180 MSEK | 3 | 1 | 1 | 3 | 4 | 2 | **18** | Live tender to 2027-01-18. The LGH boxes on the riser schemas count 64 + 68 + 67 = 199. |

**Two pairs overlap almost completely, so a trio should take only one of each:**
- Venus and Opalen are both HSB BRF jobs via JWD, both ABT 06 with Volt as UE, both repetitive per-flat work.
- Valhalla and Opalen are both stambyten.

---

## 2. Recommended trio: **Kv Venus + Bilia Södertälje + Brf Karolinagården**

**Why Venus and not Opalen in the "large" slot (the key call):**
1. **Venus is the only case whose numbers a machine actually produced.**
   - `private/runs/venus_dev_2/estimate.json`: base 6 182 673 SEK, 137 posts, 377 rows.
   - `private/runs/venus_holistic2/estimate.json`: 15 risks, 15 questions, 45 requirement checks, 89/89 quotes verified.
   - With Opalen, every Estim number would be written by hand. The only anchor is Volt's own 19.1 MSEK, so the numbers would inevitably be tuned toward the answer. Chat 1 calls that "not acceptable": "values tuned so a total lands near a known estimate".
2. **Venus's key matches both personas.**
   - Offer 243 has 4 / 32 / 24 h per flat, 620 kr/h, projektering 120 000, FM 300 kr per flat, and relationsritningar 704 × 3 000 = 2 112 000 in every option. These are exactly the allowances the el-kalkylator persona names: design, as-built drawings, fixings.
   - Chat 2 already worked out a cost-engineer waterfall: 2 917 → 5 626 kSEK.
3. **Lower build effort.** The output exists and only needs conversion. Opalen needs a 168-file dataset written from scratch overnight.
4. **Venus is still a renovation in occupied BRF flats.** The persona lists "balcony work" explicitly. It is also the largest job in the data, at 22.0 MSEK and 704 flats.

**The price of this choice:** no classic stambyte on screen. See the swap rule in section 3, Alt C.

### Pitches ("what this case proves")

**Kv Venus (large, BRF balcony renovation, 704 flats).**
1. Estim reads a real ABT 06 rambeskrivning and builds a kalkyl with options and A-pris. The engine produced it, and every post carries a verified quote.
2. Estim finds what the TB contradicts and what is missing: 6 kA vs 10 kA, the option 3 board, halogen-free vs FQ/EQLQ, the missing AF-del.
3. The cost engineer can split the gap to Volt's real offer into scope and price, and Estim flags risks in the contractor's own offer.

**Bilia Södertälje (commercial rebuild in an operating business, about 9 500 m²).**
1. Estim handles a full commercial E-handling set: E-BSK, armaturförteckning, 11 vector E sheets and the A set. Every quantity links to a highlighted symbol on the drawing (drawing viewer).
2. It prices contract form, not just materials: cost-plus with riktpris and 50/50 sharing, 0.5 % of riktkostnaden per week, 500 000 kr per key-person swap, no indexation.
3. It structures the bid the way the client's form demands: 7 areas, cost per central, options. It also catches the scope ambiguities.

**Brf Karolinagården (laddstolpar, 14 chargers, about 0.29 MSEK).**
1. The same product covers the small, frequent job: a site visit plus product sheets give an offer in minutes.
2. Estim catches real errors in a real Volt offer: RCD typ A vs typ B, a product sheet for the wrong 22 kW variant, an untested cable-reuse assumption.
3. Grant handling: Naturvårdsverket, 50 % of the incl.-VAT cost for a BRF.

### Diversity matrix

| Axis | Kv Venus | Bilia Södertälje | Brf Karolinagården |
|---|---|---|---|
| Project type | Balcony renovation, occupied flats | Commercial rebuild, business stays open | EV charging infrastructure |
| Size | 22.0 MSEK offer (Opt1 5.63 / Opt2 21.56 / Opt3 16.37 MSEK) | No price in the documents; INFERRED mid-range, so do not quote a figure | 231 120 excl. VAT (288 900 incl.) |
| Client | HSB BRF (Volt is UE to JWD) | Listed company Bilia AB via PM Plan57 | Small BRF, direct |
| Contract form | ABT 06 totalentreprenad, as UE | Totalentreprenad "ABT06 i samverkan", självkostnad med riktpris 50/50 | No AB form; direct offer, 2-year warranty on work |
| Document set | Text-only rambeskrivning (13 p) + 37 A sheets; **no AF** | Full E-handling: E-BSK 28 p, E-HF, armaturförteckning 9 p, 11 vector E sheets, AF 26 p, bid-form xlsx | **No tender**: offer + 2 product sheets |
| Estimating method | Per-flat hours + allowances + options/A-pris | Item take-off from drawings, cost per central, hours items (e.g. 20 h inventering) | Per-unit kit (charger + RCD + holder) |
| Answer key | Yes, detailed | None | Yes, articles (no unit prices) |
| Engine output | Yes (v2 + holistic) | No | No (`kar` is hand-authored from offer 198) |
| Drawing viewer | A facades p7–p20 | **Best**: E-63F-01-1100, E-63-01-1100 | Product sheet only |

**Missing from the trio:** a public/allmännytta client and an AB 04 utförandeentreprenad. Both exist only in Valhalla.

### Hooks per project

**Kv Venus.** TB = `kv-venus/tender/EL-TB_EL Uttag Balkonger_2026-02-16.pdf`; offer = `kv-venus/estimate/Offert Kv. Venus.pdf`.
1. **Short-circuit rating contradiction:** "Minibrytare (dvärgbrytare) 6kA" (TB p7) against "minst typ 10kA" (TB p10). The engine found it too (dev_2 contradiction C2).
2. **Option 3 contradiction:** TB p4 says the existing diazed board is kept. TB p7 "Enligt option 3" lists a full new board: "Huvudbrytare 3-fas 25A, JFB 3-fas 16A, 3-fas 16A spis, 6 st 1-fas 10A". Engine contradiction C1.
3. **Halogen-free vs prescribed cable:** TB p5 says "All materiel skall vara fri från halogener, PVC…", yet the TB prescribes FQ (p4) and EQLQ. Volt's offer uses EQLQ/FQ with no avvikelserapport (deviation report). The PVC point is INFERRED expert judgement.
4. **Missing documents and unclear scope:**
   - Gränsdragningslista "i AF-del" (TB p6) and "Se separat AF-del" (TB p12), but no AF is supplied.
   - "Omfattningen av ombyggnationen är inte helt klargjord" (TB p3).
   - Furniture moved "utan extra tid".
5. **Risks in Volt's own offer (cost engineer):**
   - No price for the base scope (TB p4).
   - Relationsritningar 2 112 000 repeated in every option (37.5 % of Opt1).
   - Lamputtag 2 828 ≠ 704 × 4 = 2 816.
   - Opt3 prices one 4-pole 25 A RCD per flat, while the TB splits 3a / 3b.
   - The 22.0 M headline is unexplained: Opt1 + Opt3 = 21 996 100, or about Opt2 × 1.02.
6. **Street split:** the TB gives 704 flats without a split. The holistic run derived 440 Kometvägen / 264 Meteorvägen (`runs/venus_holistic2`). This is the take-off-from-A-drawings story.

**Bilia Södertälje.** Files under `bilia-sodertalje/tender/`.
1. **Drawing viewer showpiece:** `EL/E-63F-01-1100.pdf`. The text layer has 825 "L1i", 290 "L3k", 39 "L6i" and 37 "L9s" labels, all highlightable. INFERRED: labels may repeat, so verify before stating a count, and show counts as "Förslag".
2. **Cross-check between drawing and text:** `EL/E-63-01-1100.pdf` legend "EV ANSLUTNINGSPUNKT FÖR ELBILSLADDARE". INFERRED: 4 EV points across the 3 floors (EV labels on E-63-01-1090/1100/1110). This matches E-BSK p12, "strömförsörjning av 4st elbilsladdare 11kW". Client question: about 44 kW of extra load on "Befintlig servis om 400A" (E-BSK p8).
3. **Must never lose power:** E-BSK p12, "dator som styr närliggande Tanka station. Denna får ej under några omständigheter göras spänningslös… tillfällig strömförsörjning". This becomes a concrete temporary-power post. AF p8 adds "verksamhet kommer pågå i byggnaden under hela projektet".
4. **Contract risk in kronor:**
   - Självkostnad med riktpris, 50/50 sharing (AF p4).
   - "vite motsvarande 0,5 % av riktkostnaden för varje påbörjad vecka" (AF p19). This is 0.5 % of the whole riktkostnad, yet AFD.45 (p18) gives no completion date.
   - 500 000 kr per replaced key person (AF p15).
   - "Timpriser eller riktpriset ska inte indexregleras" (AF p20).
5. **Bid structure and contradictions:**
   - Bid-form sheet "Riktpris" splits El across 7 areas.
   - E-BSK p13: "kostnad för respektive central redovisas separat".
   - E-BSK p5 puts nödbelysning/hänvisning in EE scope and also asks for hänvisningsarmaturer as an option.
   - Bid-form option "El till kylanläggning", but no Rör/VS documents exist.
   - AF p4 cites "EL enl. HF, dat 2025-04-29", while E-HF and E-BSK are dated 2025-04-25.
6. **Allowances stated in the documents:**
   - "20 timmar för inventering av samtliga befintliga gruppcentraler" (E-BSK p13).
   - A1D upsized from 50 A to 63 A (p13).
   - Design in MagiCAD, Febdok/ELVIS calculations, site visit required (p4).

**Brf Karolinagården.** Files under `brf-karolinagarden/`.
1. **RCD type contradiction:** offer line 2163672 "PERSONSKYDDSBR C16A 30MA **A**" (`estimate/Offert nr 198.pdf`) against "jordfelsbrytare (**typ B**)" in `estimate/BRF Karolinagården.docx`. INFERRED: Witty Pro's built-in 6 mA DC detection may make typ A legitimate, but the documents disagree.
2. **Wrong product sheet:** `other/Witty Pro.pdf` is XVL122CLM "1x22kW, 6,5m fast kabel". The offer item is 2701146 "11kW T2S".
3. **Holder compatibility:** `other/Produktblad Polebox270.pdf` lists "Hager Witty one", not Witty Pro. INFERRED: a fit question.
4. **Thin cable allowance:** only 50 m ACEFLEX 5G10 for 14 chargers. "vid behov ny kabeldragning" is not priced. Existing cables are unsurveyed: insulation test, cross-section.
5. **Missing basis:** no servis or main-fuse size, no load calculation behind the single LLM. Grant "Upp till 144 450 kr ink moms (50 %)", whose current status needs checking.
6. **Quantities and benchmark (INFERRED):**
   - Quantities are internally consistent: 2 × 270 S + 6 × 270 D gives 14 positions on 8 poles.
   - About 16 500 kr per charger excl. VAT.
   - About 68 h of labour at 620 kr/h, about 4.9 h per charger.

---

## 3. Alternative trios

**Alt A, maximise engine-real data and minimise build: Kv Venus + Baggen 7 & 22 + Brf Karolinagården**
- **Pros:**
  - All three already have data: Venus v2 and holistic output, the `bag` UI dataset plus `runs/baggen_r1` (v1), and the `kar` UI dataset. Least work tonight.
  - Baggen brings the stambyte, a förskola in operation, staged evacuation, 8 future charging points in the garage (rambeskrivning el p11), and priced AF terms from v1: 68 616 SEK per week vite, and 3 500 × 82 = 287 000 SEK per week.
- **Cons:**
  - Two residential renovations; no commercial or new-build case.
  - Weak viewer: Venus has A facades only; Baggen's 85 E sheets are raster.
  - Privacy: handwritten tenant names on "Baggen Plan 5.pdf" and "Plan 10 Vind.pdf".
  - A removal firm's priced offer sits in the tender folder.
  - The Baggen v1 total is +78 % against Volt's ≈ 7.7 M, so do not show it.
  - The UI pre-fills Volt's 7.7 M / 5 000 h / 3.5 M, which chat 1 flagged as a leak and as "proves nothing".

**Alt B, maximise visual wow and keep it non-confidential: Valhalla 2 & 5 + Bilia Södertälje + Hsb-Opalen**
- **Pros:**
  - All three have vector E drawings with text layers:
    - Valhalla `12.5.1`: 49 A1 sheets; text hits for DT07 149 and DT03 73 (INFERRED: text hits, not verified symbol counts).
    - Bilia: 825 L1i labels.
    - Opalen E63-1-103 and E63-1-101.
  - Valhalla is public. Its armaturförteckning says "Armaturernas antal är ej specificerade", so the take-off must come from the drawings, which is the core value.
  - Valhalla is the only AB 04 utförandeentreprenad, with harsh penalties: 1 000 kr per day per flat and 0.5 % per week (AF AFC.511 p44).
  - Opalen adds a real key, the takpris letter and the L/D code mismatch.
- **Cons:**
  - No laddstolpar slot. Only Bilia's 4 chargers and Valhalla's miljöprogram hook remain.
  - Two stambyten.
  - Zero engine output; all three hand-authored.
  - The heaviest build.
  - Using Valhalla spends one of the 6 unseen public tenders.

**Alt C, the user's original idea done best: Hsb-Opalen + Bilia Södertälje + Brf Karolinagården.** Use this if the founders decide every case can be a labelled, hand-authored UI mock-up.
- **Pros:**
  - Maximum diversity, plus a classic stambyte, the persona's core.
  - 168 files of intake.
  - AF hooks: takpris sharing ("kostnader mellan anbuds-, och takpriset delas lika… över takpriset faller helt på entreprenören", Brev_Anbudsinbjudan p1), "Vite per påbörjad vecka är 35000 SEK" per stam (AF p18), fixed price without index (AF p3).
  - E63 L1t/L3i labels against D1t/D3i in Bilaga 2 Armaturförteckning p2–3.
  - Base vs options in Volt's offer.
- **Cons:**
  - Nothing engine-made.
  - Opalen's numbers can only be hand-made against a known answer.
- **Swap rule:** choose Venus (the recommended trio) if the founders want at least one engine-produced case. Choose Opalen (Alt C) if they accept a clearly labelled mock-up throughout.
- **Caveat on the Opalen key:** the "Optioner" heading sits above 15.98 MSEK of the 19.1 MSEK, but section 13 "Optioner och tillägg" lists only lighting in common areas. Whether centrals and IMD are base or option is ambiguous. Present it as a question, not as "the real base is 3.1 M".

---

## 4. The EV-charging slot, honestly

- **There is no real EV tender in the data:**
  - Karolinagården has `counts.tender = 0`.
  - Jordbro has only supplier sheets (Zaptec Pro MID; Rexel/Wattif "59 kr per aktiv CP och månad").
  - None of the 6 public tenders has a priced EV scope; there are only mentions (Valhalla 13.5 Miljöprogram p7, Mimer Styrdokument 5 p16/p18, Elsa labelling).
- **Real EV clauses inside other tenders:**
  - Luthagen 49:2 rambeskrivning el p11 (24 × 11 kW, IMD, lastbalansering; p6 servis sized for EV).
  - Bilia E-BSK p12 (4 × 11 kW; "Laddboxar tillhandahålls av verksamheten").
  - Baggen p11 (8 future charging points).
  - Villa Kolartorp offer 82 (Zaptec Go + load balancing, no tender).
  - LSS offer 322 ("2 st laddboxar", apparently unpriced in the Wikells calculation, INFERRED).
- **The most credible presentation:** show Karolinagården as the **small-quote mode**, not as a tender.
  - INFERRED: BRF charger jobs usually arrive as a site visit or a short request, not an FFU.
  - Input: a short brief labelled **"rekonstruerad förfrågan"** (14 motorvärmarplatser on existing poles → 11 kW, lastbalansering, bidrag), plus the 2 real product sheets, plus Platsbesök notes.
  - Output: take-off (14 chargers, 14 RCDs, 2 S + 6 D holders, 1 LLM, cable allowance), the hooks in section 2, client questions, then **Volt offer 198 as "faktiskt utfall"**.
  - Never feed `BRF Karolinagården.docx` in as input: it is Volt's own text and would leak the key.
  - Say plainly that the `kar` dataset was hand-built from offer 198.
- **Decision to reverse:** chat 1 told them to delete the small-quote branches as out of scope. Keeping `kar` means reversing that, and they should say it is a second segment.
- **Better substitute if they want real tender text:** Luthagen 49:2's garage section as a mini-case, a real client clause with no key. Use Karolinagården's 16.5 k per charger excl. VAT only as a labelled benchmark. A further fallback is to drop a separate EV case and show Bilia's 4 chargers (drawing ↔ text cross-check plus the 400 A servis question). That loses the size diversity of about 0.3 MSEK.

---

## 5. Demo risks for the recommended trio

- **Consent and confidentiality:**
  - Venus offer 243 and Karolinagården offer 198 are Volt's confidential prices, with Volt staff names and JWD's VAT number. Offer 198 also shows the BRF contact's name.
  - The Bilia tender is a private procurement. Business contacts appear in AF p7.
  - Get Volt's OK (chat 1 rule 5: consent before showing private folders outside the contractor). Consider showing deltas or bands rather than absolute Volt figures if the audience is not Volt.
- **Bilia traps:**
  - The bid-form xlsx is a blank template with dummy numbers: "Riktpris" C8 = 402.99, computed from cells containing 1..7. Never show it as prices.
  - `tender/A/A-42-4-1003 ENTRÉPORTAL VOLVO.pdf` carries "Ca 357 500 SEK".
  - `E-Bilaga 2` (enlinjeschema) is raster, so do not use it in the viewer.
- **Venus engine numbers:**
  - dev_2 hours are about 2.5× Volt's (7 006 vs 2 816).
  - O5/O6 are broken (185 rows flagged `empty_count`).
  - Questions are mechanical, so prefer holistic2's 15 questions and 15 risks. Holistic2 has quotes but no page refs.
  - Do not present the +10 % against Opt1 as accuracy; the errors offset.
  - Per-balcony A-pris is about 10× too high from a small-material scoping bug. Hand-check venus_apris_1 (it was still running at 13:42, near its 24 USD cap).
- **Rate mismatch:** the engine uses 661.2 kr/h, the UI 800, Volt 620. Pick one, and let the estimator type it live (chat 1's "most convincing honest moment").
- **No paid runs:**
  - Bilia drawing highlights can be made with local text-layer extraction, with no model involved. Label them "Förslag".
  - Do not run the engine on Bilia or Opalen tonight: owner rule, cost, and the risk of an invalid run.

---

## 6. Open questions for the founders

1. **Who is in the audience?** Volt only, other contractors, investors? This decides whether Volt's prices and client names (HSB Brf Venus, Bilia AB, Brf Karolinagården) can appear unmasked.
2. **Must at least one case be engine-produced, or is a fully labelled mock-up acceptable?** This decides Venus (recommended) against Opalen (Alt C).
3. **Do you reverse chat 1's "drop the small-quote mode" decision** and present Karolinagården as a second segment, with a "rekonstruerad förfrågan" label?
4. **Do you have Volt's consent** (and, if shown externally, the clients') to display these documents?
5. **Which Venus output goes on screen** (dev_2, holistic2, or apris_1 if it validates), and **which hourly rate** (620 / 661.2 / 800)?
6. **How many build hours are there tonight?** Bilia needs a new dataset from scratch. If capacity is under about 6 h (INFERRED), fall back to Alt A.
7. **Should Bilia show prices at all**, given there is no key? Or only the brief (missing documents, AF risk in kronor), drawing-linked quantities and a marked sample price list?
8. **Does Baggen (`bag`) stay in the UI** as a fourth tile? If yes, tenant names must stay flagged and the pre-filled Volt figures must go.
9. **Is a public, non-confidential case (Valhalla) worth spending one unseen public tender on**, for later sharing outside Volt?
10. **Should Opalen and Valhalla appear as "brief-only" tiles** (missing documents, deadlines, AF risks) on the home screen to show breadth without full kalkyls? This is optional and low effort (INFERRED).