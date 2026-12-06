# Competitive research for the Estim demo (Mon 2026-12-07)

All research was web-only, plus a read-only look at the local engine repo, so the advice on drawing evidence matches what the engine already outputs. No files were changed. Anything not stated by a source is marked INFERRED.

## 0. Main conclusions

1. **Brickanta does not compete with Estim on the kalkyl.** It reads tender documents and scores risk for general contractors and developers. It has a bid/no-bid recommendation, requirements, contract risk, project chat and procurement packages, all with links to the source. Its site and changelog never mention quantities, hours, prices, á-priser, a takeoff viewer or estimating integrations such as Sektionsdata or Bidcon.
   - Sources: https://www.brickanta.com/product, https://www.brickanta.com/integrations
2. **The closest Swedish rival for EL is Stiimo, not Brickanta.** Stiimo was formerly called Ritningstolken.
   - It counts symbols and measures cable on PDF E-drawings and marks every quantity on the drawing.
   - It links each row to products and to wholesaler prices from IN's Kalkyl EL price file.
   - It sets hours from ATL (the electricians' piece-rate time list) based on product and installation method.
   - It exports to Wikells and Bidcon, and has AI agents called "Kalkylatorn" and "Projektledaren".
   - Wikells announced a partnership with Ritningstolken around March 2026 (month INFERRED from upload paths), described as "ett sammanhållet flöde från elritning till kalkyl".
   - Sources: https://www.stiimo.com/, https://www.stiimo.com/pages/om-stiimo, https://wikells.se/programnyheter
3. **Correction on EBR.** EBR belongs to Energiföretagen and covers power-distribution grid work (Lokalnätskatalog KLG1:21), not building wiring. For a housing-cooperative stambyte, the hour norms are ATL/the piece-rate time list (SEF and Installatörsföretagen) and Sektionsdata El. Using "EBR" in front of an el-kalkylator will sound wrong.
   - Sources: https://www.energiforetagen.se/globalassets/energiforetagen/det-erbjuder-vi/ebr/ebr-meddelanden/ebr-meddelande-nr8-2021.pdf, https://www.sef.se/4ae890/siteassets/rad-och-stod/ackord/ackordstidlista-2019.pdf
   - Sektionsdata added an "explanation of times according to the ATL list" around January 2026 (INFERRED date): https://wikells.se/programnyheter
4. **Nobody covers the whole chain.** No tool found does all of: tender reading → AF risk in kronor → quantities → hours → offer → reconciliation against the contractor's own estimate. Brickanta has the first part, Stiimo and Sektionsdata the middle, and nobody has reconciliation. That gap is Estim's positioning.

---

## 1. Brickanta (https://www.brickanta.com/)

### Company, funding and team
- **Founded and backed:** Stockholm, founded 2025, Y Combinator Fall 2025, primary partner Pete Koomen. https://www.ycombinator.com/companies/brickanta
- **Founders:** Lucas Otterling (CEO, ex-professional footballer) and Linus Bein Fahlander (CTO).
  - YC: https://www.ycombinator.com/companies/brickanta
  - Realtid (Oct 1, 2025) gives their background as Mavenoid and Depict AI: https://www.realtid.se/fastigheter/svenskt-ai-bolag-vill-forhindra-byggfel-som-kostar-miljarder/
- **Funding:** $8M seed led by Northzone. Others include Lovable and Tandem Health founders, angels linked to OpenAI, Google and Meta, plus YC and SSE Business Lab. https://tech.eu/2026/01/27/brickanta-closes-8m-round-to-expand-AI-use-in-construction-planning/
  - Sports-figure backers named on the site: Mario Götze, Cody Gakpo. https://www.brickanta.com/resources/about
- **Headcount:** the homepage says about 30 people (https://www.brickanta.com/); YC lists 20 (https://www.ycombinator.com/companies/brickanta).
- **Traction claim:** "Hundreds of users across eleven countries on four continents". No revenue figures. https://tech.eu/2026/01/27/brickanta-closes-8m-round-to-expand-AI-use-in-construction-planning/
- **Early pricing:** Realtid reported a monthly license of about 1,000 SEK in 2025. https://www.realtid.se/fastigheter/svenskt-ai-bolag-vill-forhindra-byggfel-som-kostar-miljarder/
- **Security:** ISO/IEC 27001:2022, an EU AI Act status page, and GDPR. https://www.brickanta.com/, https://trust.brickanta.com/
- **Positioning has moved.**
  - YC launch post: "the construction estimator's best friend", "cursor for construction estimation & project management", "trained on Swedish Eurocodes". https://www.ycombinator.com/companies/brickanta
  - Now: "agentic OS for society builders", aimed at general contractors and developers. https://www.brickanta.com/resources/about

### Features found, and what is missing

| Area | Brickanta status | Source |
|---|---|---|
| Tender assessment and bid/no-bid | Yes. Legal, commercial and technical risk combined into one recommendation (e.g. "Worth bidding on, with three reservations"), each finding sourced | https://www.brickanta.com/product |
| Combined clause risk | Yes. Clauses are read together, e.g. a short deadline plus a heavy penalty plus a narrow change-order window. Recognises when LOU applies and "never suggests asking the client to renegotiate" | https://www.brickanta.com/resources/blog/the-all-new-brickanta-is-here |
| Q&A over documents | Yes. "Ask Your Project Anything", project chat with links to the source page | https://www.brickanta.com/ |
| Traceability | "Every finding links to the exact sentence it came from." Each finding can be saved, edited, dismissed or set aside. Shows which documents and rules were used and which outdated material was excluded | https://www.brickanta.com/resources/blog/the-all-new-brickanta-is-here |
| Says when evidence is missing | "When the evidence isn't there, Brickanta says so instead of guessing." | https://www.brickanta.com/product |
| Requirement tracking | Yes, from the first tender document to the last revision, aimed mainly at developers | https://www.brickanta.com/product |
| Trade scoping (Nov 27, 2026) | Suggests a file group with only your trade's documents (electrical subcontractor is the example). You review, add or remove, confirm. The full package stays available for cross-references | https://www.brickanta.com/resources/built-this-week/nov-27 |
| Revision handling (Nov 13) | An agent reviews new or changed files and proposes updates in a review queue | https://www.brickanta.com/resources/built-this-week |
| Drawing checks | Drawings checked against each other and against the specifications (Spentab case). A new drawing is linked to a work package and draft questions are produced. No viewer or takeoff described | https://www.brickanta.com/customers/spentab, https://www.brickanta.com/product |
| Change claims | Shows what was agreed, what changed, and the documents behind both | https://www.brickanta.com/product |
| Procurement packages and subcontract drafts | Yes. Category-specific RFP packages "in minutes instead of days" | https://www.brickanta.com/product, https://tech.eu/2026/01/27/brickanta-closes-8m-round-to-expand-AI-use-in-construction-planning/ |
| Standards library via MCP (Dec 4) | Query standards from Copilot or Claude. Swedish partner customers first | https://www.brickanta.com/resources/built-this-week |
| MCP connectors (Nov 20) | Per-action permissions: Always allow / Needs approval / Never allow | https://www.brickanta.com/resources/built-this-week |
| Quantity takeoff, symbol counting | **None found** | https://www.brickanta.com/product |
| Kalkyl: hours, prices, á-priser, offer | **None found.** Only "suppliers and prices from your past projects" for procurement | https://www.brickanta.com/product |
| Bid comparison or reconciliation | **None found** | — |
| Integrations | SharePoint, OneDrive, Dropbox (read-only) and Autodesk Forma (Dec 2). **No Sektionsdata, Wikells, Bidcon, EBR, Excel, IFC or DWG** | https://www.brickanta.com/integrations, https://www.brickanta.com/resources/blog/brickanta-launches-integration-with-autodesk-forma |
| Pricing | Quickstart about €890 per user per month (unlimited agents, implementation expert). Enterprise is custom | https://www.brickanta.com/pricing |
| Delivery model | "Forward Deployed Engineering" in 5 steps: on site → map process → connect → live pilot on one project → expand | https://www.brickanta.com/ |

### Customers
- **H2** (housing developer and builder in Ulricehamn, about 170 employees): 18 active projects, 4,000+ files per project. Quote: "essentially double our capacity per employee." https://www.brickanta.com/customers/h2
- **Spentab** (sports grounds, 2–3 tender inquiries per week): bid/no-bid reports and drawing checks. Quote: "at least one or two risks they would otherwise miss." https://www.brickanta.com/customers/spentab, https://www.brickanta.com/
- **Rover** (infrastructure, 800+ employees): tender requirements, control plans, reviews of finished projects. https://www.brickanta.com/customers/rover
- **Sakofall** (developer). https://www.brickanta.com/customers
- **Partnership with Klang** (Nov 26). https://www.brickanta.com/resources/blog
- **No electrical-installer customer is named anywhere.**

### UI and flow
- No screenshots or UI walkthroughs are public. The homepage has "Play Video" placeholders only (https://www.brickanta.com/). YC links two YouTube launch videos that I could not see (https://www.ycombinator.com/companies/brickanta). Huntscreens has only the alt text "Brickanta product screenshot" (https://huntscreens.com/products/brickanta).
- The flow pieced together from the text (INFERRED):
  1. Connect a folder; workflows start automatically.
  2. The project type is detected (e.g. a turnkey contract for a public client in central Stockholm).
  3. Brickanta proposes the documents for your trade.
  4. A findings list follows, each finding with a sentence-level source and save/edit/dismiss actions.
  5. Bid/no-bid report, then project chat.
  6. Ongoing review queue of file updates.
  - Source: https://www.brickanta.com/resources/blog/the-all-new-brickanta-is-here

### What is most impressive
1. It starts work before anyone opens the project, as soon as files arrive. A strong demo moment. (blog link above)
2. Combined clause risk with LOU awareness. That is lawyer-level framing.
3. Sentence-level citations, plus explicit "excluded outdated or cancelled documents" and "evidence missing" states.
4. Credible enterprise packaging: ISO 27001, AI Act page, Forma integration, $8M, named customers with CEO quotes.
5. The trade-scoping feature is aimed straight at subcontractors and uses electrical as its example.

### Where Brickanta is weak for EL contractors
- It never produces numbers: no mängdförteckning, no hours, no material, no á-pris, no offer total. An el-kalkylator still has to do the whole kalkyl in Sektionsdata, Bidcon or Excel. https://www.brickanta.com/product
- Its risk output is qualitative ("three reservations"). Nothing shows AF risk priced in kronor.
- It has no E-drawing takeoff or symbol counting, and no legend (teckenförklaring) reasoning.
- It has no integrations with Swedish estimating tools (Wikells, Bidcon) or with ATL/Kalkyl EL. https://www.brickanta.com/integrations
- It does not compare against the contractor's own historical calculations, and has no reconciliation.
- Price: €890 per user per month (https://www.brickanta.com/pricing) is high for a 10–50-person electrical firm, compared with Stiimo Start at 590 kr (https://www.stiimo.com/priser).
- Its buyer is the general contractor or developer. Electricians are a sub-segment reached only through trade scoping.

---

## 2. Comparable tools

**Stiimo (formerly Ritningstolken). Swedish, EL-specific. The most direct threat.**
- **What it does:** tagline "Mängda snabbt. Bygg med kontroll."
  - Counts luminaires, outlets, switches, emergency lighting and appliances on PDF E-drawings.
  - Measures cable, conduit and cable trays in metres "utifrån ritningens skala".
  - "Digitala slippen" groups quantities by category and lets you jump between the list and the drawing.
  - Each quantity is marked on the drawing; you review everything, not samples.
  - Unclear designations and items without an E-number stay visible rather than disappearing.
  - Sources: https://www.stiimo.com/mangdning-av-elritningar, https://www.stiimo.com/
- **Kalkyl:** a product register, wholesaler comparison per line from IN Kalkyl EL plus your discount letter, and "Mantimmar" set from ATL by product and installation method.
  - An AI agent example flags 220 wall outlets that lack a designation and asks before changing anything.
  - Agents: Tiimo, Kalkylatorn, Projektledaren (missing documents, changes), Handledaren.
  - Sources: https://www.stiimo.com/, https://www.stiimo.com/pages/stiimo-och-installatorsforetagen
- **Pricing** (per user per month, annual billing):
  - Start 590 kr, 10 drawing credits per month
  - Plus 2,990 kr, 60 per month
  - Pro 7,990 kr, 180 per month
  - An A1 sheet uses 1 credit, A0 uses 2. IN members get 20% off.
  - Source: https://www.stiimo.com/priser
- **Founders:** Joel Åhlén (ex-Caverion project manager), Fredrik Rikelius (CEO), Magnus Lind, Kim Holm (CTO). Enköping roots. https://www.stiimo.com/pages/om-stiimo
- **Gaps:** nothing found on AF or contract risk, requirement checks against the teknisk beskrivning, questions to the client, or reconciliation. It is drawing-first, not tender-first.

**Wikells Sektionsdata El. The incumbent kalkyl tool, and what most estimators use day to day.**
- **What it does:** web-based. Article search by E-number, hundreds of building parts (byggdelar) and room types (typrum), wholesaler price lists and discount letters, an á-pris split into material, time and UE plus a complete á-pris, offers and printouts.
- **Integrations:** imports from Bluebeam and Geometra; exports to NEXT, Vitec, MS Project and others. No AI or tender reading. https://wikells.se/el
- **Pricing:** from 799 kr per month. https://www.wikells.se/
- **Recent changes:** chat help and ATL time explanation (around Jan 2026, INFERRED date), the Ritningstolken/Stiimo partnership (around Mar 2026, INFERRED date), hours per installation method in 2026.10. https://wikells.se/programnyheter
- **For Estim:** export to Sektionsdata, or speak its vocabulary (byggdel, typrum, ATL time), instead of replacing it.

**Bidcon (Elecosoft).**
- Estimating with IFC-model estimates and 2D takeoff through its Bluebeam interface. https://elecosoft.com/us/products/bidcon/
- IN's "Kalkyl via modell" guide: Bidcon and Sektionsdata accept text and Excel imports, and PDFs from CAD go into Bluebeam for takeoff. https://www.in.se/globalassets/dokument/installationsteknik/publik/digitalisering-och-bim/kalkyl-via-modell-ovriga-dokument/kalkyl-via-modell-kalkylatorns-arbetssatt-o-produktion-2019-03-26.pdf

**ATL / piece-rate time list and IN Kalkyl EL.**
- The industry time norm, with distribution time added as a percentage on top of list times. https://www.sef.se/4ae890/siteassets/rad-och-stod/ackord/ackordstidlista-2019.pdf
- The IN price file covers six wholesalers. It costs 4,850 kr per year from 2027 (2,425 kr for members). https://www.stiimo.com/pages/stiimo-och-installatorsforetagen
- A Swedish el-kalkylator job ad names "Wikells or Maxikod" as the expected tools. https://ledigajobb.se/jobb/c9ec3e/el-kalkylator-till-stabilt-bolag-med-stark-tillväxt

**Bluebeam Revu and Bluebeam Max.**
- VisualSearch: select one symbol, find matches across sheets, tune rotation and similarity, apply as a count. https://novedge.com/blogs/design-news/bluebeam-tip-streamline-symbol-based-counts-with-visualsearch
- Max ($590 per user per year): Smart Review (missing tags and sheets), Smart Overlay (revisions), and an MCP connection to Claude. It is "optimized for US-based vertical commercial construction". https://www.bluebeam.com/bluebeam-max
- It is the de facto PDF takeoff layer in front of Sektionsdata and Bidcon in Sweden. https://wikells.se/el

**Trimble Accubid (with AI takeoff).**
- AI detects electrical symbols, scale and sheet names. It has also added conduit length measurement and natural-language queries. https://aecmag.com/ai/trimble-adds-ai-driven-takeoff-and-estimating-tools-for-mep-contractors/
- The Accubid Anywhere AI Smart Assistant compares estimate versions and historical pricing. https://www.engineering.com/?p=149219
- Review UI: detections are highlighted in green on the plan, grouped by category, with a confidence score per count, and reviewers start with the lowest confidence.
  - "Nothing gets into a bid without a qualified person putting eyes on it."
  - Claimed metrics: about 460k objects per month, 60% time saved, estimate comparison cut from 60 to 10 minutes.
  - Source: https://www.trimble.com/en/blog/construction/article/actual-results-mep-estimators-ai-assisted-takeoff
- Available in North America and the UK only. https://www.engineering.com/?p=149313

**Drawer AI (US/Canada, electrical).**
- Reads the legend, counts devices, generates conduit routing and homeruns, sizes wire, and outputs footage per circuit.
- Delivers a marked-up PDF with tag links that show how each device was identified, plus Excel.
- Claims 300+ electrical contractors and up to 90% less takeoff time.
- Source: https://drawer.ai/

**Togal.AI.**
- AI Plan Search: draw a box around a fixture and every instance across the set is found. Device counts by class, revision comparison.
- $299 per user per month.
- No chat over plans or specifications.
- Source: https://www.togal.ai/

**Kreo.**
- Auto Count, Auto Measure 3.0 ("94% outline accuracy"), the Caddie agent, and AI Scope Builder.
- Viewer handles PDF, CAD and images; IFC export.
- $100–250 per user per month.
- Source: https://www.kreo.net/

**Beam AI.**
- Done-for-you takeoff in 24–72 hours with human QA, delivered as Excel or PDF. https://www.ibeam.ai/

**STACK.**
- AI auto-names sheets and flags revisions, auto-counts symbols, flags risk, gaps and pricing drift; unlimited viewer seats. https://www.stackct.com/

**PlanSwift.**
- Count tools, Auto Count (up to 10 pages), electrical assemblies starter pack, live Excel link. https://www.planswift.com/planswift-features/, https://www.planswift.com/pdf/Electrical%20Starter%20Pack.pdf

**McCormick and ConEst.**
- Traditional US electrical estimating.
- McCormick claims 55,000+ items and 25,000+ assemblies.
- ConEst splits into IntelliBid (estimating) and SureCount (takeoff).
- No generative AI takeoff found.
- Source: https://www.mccormicksys.com/?p=87667

**Tendium.**
- Swedish AI for public bidding: tender watch and bid writing with "Louie AI". Generic, not a kalkyl tool. https://www.capterra.com/p/252598/Tendium/

---

## 3. Feature matrix

Y = yes, P = partial, N = not found.

| Feature | Brickanta | Stiimo | Sektionsdata El | Bluebeam Revu/Max | Trimble Accubid (+AI) | Drawer AI |
|---|---|---|---|---|---|---|
| Reads tender text (AF/TB) | Y | P (project documents, missing documents) | N | P (Max with Claude via MCP) | N | N |
| Q&A chat over documents | Y | P (agent on the takeoff) | N (help chat only) | P (MCP) | P (over estimate data) | N |
| Requirement extraction and checks | Y | N | N | P (Smart Review: tags, sheets) | N | N |
| Contract/AF risk | Y (qualitative) | N | N | N | N | N |
| Risk priced in kronor | N | N | N | N | N | N |
| Bid/no-bid | Y | N | N | N | N | N |
| Questions to the client | P (drafts questions for contractors) | P (agent asks the user) | N | N | N | N |
| Revision and change detection | Y | P | N | Y (Smart Overlay) | P | N |
| PDF drawing viewer | N | Y | N (imports takeoffs) | Y | Y | P (marked-up PDF output) |
| Symbol counting on E-drawings | N | Y | N | Y (VisualSearch) | Y (with confidence) | Y (reads legend) |
| Cable and conduit lengths | N | Y (from scale) | N | Y (manual) | Y | Y (routing) |
| DWG/IFC | P (Forma file sync) | N (PDF) | N (MagiCAD for VS/Luft) | P | P | N |
| Hour norms (ATL/NECA) | N | Y (ATL) | Y (ATL) | N | Y (labor units) | P |
| Material prices, wholesaler discounts | N | Y (IN Kalkyl EL, discount letter) | Y | N | Y | N |
| Á-prices and offer document | N | P (offer price) | Y | N | Y | N |
| Source traceability | Y (sentence, page, version) | Y (mark on the drawing) | N | Y (markups) | Y (highlights) | Y (tag links) |
| Bid reconciliation (A vs B) | N | N | N | N | P (version comparison) | N |
| Swedish market fit | Y | Y | Y | P | N (NA/UK) | N |
| Price | about €890/user/mo | 590–7,990 kr/user/mo | from 799 kr/mo | $590/yr (Max) | — | contact sales |

Sources: see sections 1 and 2.

---

## 4. Is a CAD/drawing viewer table stakes?

**Opinion: yes for credibility with an el-kalkylator, but only as a PDF sheet viewer. True DWG or IFC is not needed.**

**Why it is expected:**
- Every EL takeoff tool shows quantities on the drawing: Stiimo marks each quantity on the sheet, Trimble shows green highlights with confidence, Drawer delivers a marked-up PDF, and Bluebeam is the standard.
  - Sources: https://www.stiimo.com/mangdning-av-elritningar, https://www.trimble.com/en/blog/construction/article/actual-results-mep-estimators-ai-assisted-takeoff, https://drawer.ai/
- A senior estimator will ask "show me where the 220 outlets are" within the first minutes. INFERRED.
- Brickanta has no such viewer, so this is a visible way to stand apart.

**Why DWG/IFC is not worth it:**
- Swedish practice runs PDFs from CAD into Bluebeam, then into Bidcon or Sektionsdata. https://www.in.se/globalassets/dokument/installationsteknik/publik/digitalisering-och-bim/kalkyl-via-modell-ovriga-dokument/kalkyl-via-modell-kalkylatorns-arbetssatt-o-produktion-2019-03-26.pdf
- Number of units "Finns ej i IFC" for EL objects. https://vpp.sbuf.se/Public/Documents/ProjectDocuments/c576445e-8a7f-40f8-a3ee-cac208d1a6e3/WebPublishings/5%20Virtuella%20installationer-information%20till%20kalkyl-El%20tele.pdf
- Renovation (stambyte) and charging-station tenders usually have only PDF drawings, or none. INFERRED.

**The data already supports it:** the engine's drawing evidence carries document ID, page, bounding box and legend reference (`/Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-os/contracts/estimate.schema.json`, lines 44–71). Overlays can be drawn directly from it.

**Minimum version that would impress tomorrow:**
1. Pre-rendered PNGs of 1–3 E-sheets per demo project. Make them clickable from the kalkyl row.
2. Coloured boxes on the sheet per symbol type, with a count chip per type (e.g. "Uttag 2-v: 148").
3. The legend excerpt shown beside the sheet, so the symbol-to-legend link is visible.
4. Low-confidence items listed first, as Trimble does, with an "Unclear / no E-number" bucket, as Stiimo does.
5. Two-way navigation: click a box to go to the row, click a row to go to the sheet.
6. One honest gap shown, e.g. "sheet E-12 not in package → added to missing documents".

Do not attempt live symbol detection or a DWG/IFC viewer before tomorrow.

---

## 5. Recommendations for tomorrow's demo (10)

1. **Lead with "from tender to priced kalkyl with a source on every number".** Present it as the one thing Brickanta (risk only) and Stiimo (drawings only) each do half of. Show the chain end to end on one project in under 3 minutes.
2. **Turn AF risk into kronor.** For example: vite X kr/day × likely delay = Y kr; a short ÄTA notification window; insurance or guarantee requirements → a risk allowance. This is the direct counter to Brickanta's qualitative "three reservations" (https://www.brickanta.com/product). Borrow their combined-clause framing (https://www.brickanta.com/resources/blog/the-all-new-brickanta-is-here).
3. **Use correct norm language.** Say ATL/piece-rate times and Sektionsdata El building parts and room types; drop "EBR", which is grid work (section 0, point 3). Show hours split as ATL time + distribution % + allowances for design, as-built drawings, fixings, site setup and risk. Show per-flat norms for the stambyte case.
4. **Show á-priser and A-pris options** in the client's own anbudsformulär structure, plus a pre-priced ÄTA list from the á-prices. No competitor does this from the tender text. Sektionsdata only computes á-prices once data has been entered (https://wikells.se/el).
5. **Reconciliation view (the cost engineer's view, and where Estim is unique):** Estim's kalkyl against Volt's actual offer, with the gap split into scope gaps (missing or extra items with sources) and price gaps (hours per unit, material, overhead). Nobody else has this. Accubid only compares estimate versions (https://www.engineering.com/?p=149219).
6. **Questions during the bid period (frågor under anbudstid):** auto-drafted questions, each tied to a conflict between the TB and a drawing or to a missing document, with page references. Note it as LOU-aware (no renegotiation questions), echoing Brickanta (blog link above).
7. **Missing-document and trade-scope panel:** list what the AF says is included against what was received (e.g. a missing armaturförteckning). This matches Brickanta's Nov 27 trade-scoping and Stiimo's "missing documents" agent.
8. **Borrow Brickanta's trust patterns:**
   - Sentence-level quote in the side panel.
   - "Evidence missing" shown as a first-class state.
   - "Excluded superseded document" shown.
   - Accept, edit or dismiss on every finding.
   - Sources: https://www.brickanta.com/product, https://www.brickanta.com/resources/blog/the-all-new-brickanta-is-here
9. **Borrow Trimble and Stiimo review patterns:** a confidence badge per quantity, a "review low-confidence first" queue, and an "unclear designation" bucket. The message: the estimator stays in control. Sources: https://www.trimble.com/en/blog/construction/article/actual-results-mep-estimators-ai-assisted-takeoff, https://www.stiimo.com/mangdning-av-elritningar
10. **Talk about fitting into existing tools, not replacing them:** "Export to Sektionsdata/Bidcon/Excel" on the roadmap slide. Stiimo already exports to Wikells and Bidcon and is partnered with IN (https://www.stiimo.com/). Expect "how are you different from Stiimo?" and answer: tender plus AF plus kalkyl plus reconciliation, not just drawings.
11. **Pick demo cases that show the range:**
    - A large new build with heavy drawings: shows the viewer and counts.
    - A housing-cooperative stambyte: per-flat norms, occupied-building allowances, AF risk.
    - A charging-station job: often few or no drawings, mostly AF/TB; shows tender reading and á-pris options.
    - Each case should end with a kalkyl total, a risk total in kronor, questions to the client, and the gap to Volt's offer.
12. **Pricing anchor for Q&A:** Brickanta is about €890 per user per month, Stiimo 590–7,990 kr, Sektionsdata from 799 kr. Value per tender won is a stronger story than per-seat pricing.