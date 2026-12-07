# Estim demo app: plan

> **7 Dec 2026:** the Frågor and Risker tabs, the PDF and Word exports and the demo script (`docs/demo-script.md`) have been removed. The UI follows the reference design `docs/prototype/Main.dc.html`; see HANDOFF.md.

## Context
**When and where.** Monday 7 Dec 2026, in front of a large electrical contractor and a potential investor. We share the screen from a 13" laptop at about 1440×900, with the browser full screen.

**What we build.** A deployed web app of showreel quality. It ports the co-founder's canvas prototype ("estim – Dashboard", `project/Main.dc.html`) and runs three real tender sets end to end. The engine isn't finished, so the data is prepared offline. The presenters say so out loud; the app itself never does.

| Order | In the app | Source | What it proves |
|---|---|---|---|
| 1 | **Bilhallen Kv. Kolven**: ombyggnad i drift, ~9 600 m² BTA, totalentreprenad with riktpris 50/50 | `estim-os-data/projects/bilia-sodertalje/tender/` (102 files) | It reads a whole E-handling plus the AF. The drawing viewer counts symbols (825 L1i). It finds contradictions in the documents. It turns AF risk into hours. It catches that the fuel-station computer must never lose power. |
| 2 | **Kv. Ekorren – stambyte**: 82 lgh, 4 etapper, the residents stay | `projects/baggen-7-22` | Hours per room type from Sektionsdata, room counts taken from the architect's plans, production weeks per etapp |
| 3 | **BRF Fågeln – laddboxar**: 14 st | `projects/brf-karolinagarden` | A small job done in two minutes, where it catches the mismatches between the product sheet and the RCD type |

### What the user has decided
**Hours and money**
- Hours only. Estim never produces a price.
- The Anbud tab works as in the prototype: Estim fills in the client's form, and the estimator types their own price. The fields follow each case's form.
- Quotes of the AF's own kronor terms are fine.
- No comparison with Volt's offers.

**What the app must never show**
- Nothing that suggests the run isn't real: no "prototyp", "exempel", "demo", "kommer snart", placeholders or dead buttons.
- The statuses Bekräftad/Räknad/Antagen/Saknas/Förslag stay. They are part of the product.
- **No contractor name anywhere**: no letterhead and no "För …". The sender fields (company, org.nr, contact person) and all rates are fields the estimator fills in, just like the price. Exports print what was typed, or leave the field blank.

**Anonymisation**
- Project and client names are replaced.
- On pages the script shows, client names and personal contact details are masked.
- Car brands (Volvo, Nissan, Hertz, Carspect) and Tanka stay. They are brands that carry meaning in the text, and the user said project names are enough.

**Language and terms**
- Swedish UI in the trade's own words, run through the `unslop` skill (pstack).
- Norm chips read "Sektionsdata El · <kod/typrum> · <h>". The ombyggnadstillägg sits on its own line. No "EBR"; use ATL/Sektionsdata.

**Design and deploy**
- Port the prototype's design. The Estim logos (`~/Downloads/estim-logo-animerad.svg` and `~/Downloads/anbud-ikon-intro.svg`) replace Volt's.
- Keep the drop-files flow and the reading animations.
- Private repo `Estim-se/estim-demo`.
- Vercel team `nest-swe-ab`, at demo.estim.digital (DNS at one.com), behind a simple password gate.
- Script order: Kolven, Ekorren, Fågeln.

### Research on disk
Each report is the final message of a subagent transcript. Extract it with `tail -1 <f> | jq -r '.message.content[]|select(.type=="text")|.text'`. They live under `~/.claude/projects/-Users-ibrahimasfadai-Documents-estim-v2-workspace/78f7efb7-018f-4b25-84bb-616283c9276b/subagents/`.

| Transcript | Contents |
|---|---|
| `agent-a770dc3588cbed727.jsonl` | Prototype design and interaction spec: tokens, layout, components, state, copy to remove |
| `agent-a1b6d4f918f520866.jsonl` | Ekorren/Fågeln port audit, tooling, brand SVGs |
| `agent-a67e5bc692bc757a0.jsonl` | Kolven blueprint: documents, E-BSK/AF quotes with page numbers, symbol counts and pt coordinates, mask list |
| `agent-a85b69b2d422b1bab.jsonl` | Architecture plan: map of isK branches to bundle fields, the `ProjectBundle` type, pipeline, how the work is split |
| `agent-afa8bc3288e27c2e7.jsonl` | Storyboard with presenter lines, final calc tables for all 3 projects, questions, risks, copy changes, rehearsal list |

Step 0 of execution copies all five into `docs/research/`. They are the source of truth for executors. This plan summarises them.

---

## Architecture
**Stack and folders**
- Repo `~/Documents/estim-v2/workspace/estim-demo`, pushed to `Estim-se/estim-demo` (private).
- Vite + React + TS on bun, react-router, zustand (persist), lucide-react (stroke 1.6).
- Outfit, self-hosted via `@fontsource-variable/outfit` plus a TTF for the PDF export.
- Nothing loads from a third-party origin, so the build works offline.

```
src/app (router, Shell, Sidebar, Header, reset, preload)   src/screens (Home, ProjectList, Upload, Reading)
src/project (tabs/*, Kallpanel/*)   src/viewers (PageView, DeepZoomView, SvgOverlay, Splitter, Thumbs)
src/lib (calc.ts, refs.ts, search.ts, format.ts)   src/state/store.ts   src/export/*   src/ui/*
src/types/bundle.ts (fixed contract)   src/styles/tokens.css   src/projects/{kolven,ekorren,fageln}/
public/b/<id>/{manifest.json,pages/,thumbs/,lines/,tiles/,sym/,tables/}   public/brand/   public/fonts/
pipeline/engine/*.py   pipeline/projects/<id>.yaml   scripts/validate.ts   e2e/storyboard.spec.ts   middleware.ts
```

**Routes and state**
- Routes: `/`, `/projekt`, `/nytt`, `/nytt/las`, `/p/:id/:tab`. The tab is one of `oversikt|moment|underlag|krav|mangder|fragor|risker|anbud|installningar`. Query `?sel=p:6.1|q:3|r:2&doc=&p=&panel=wide`.
- Everything else persists per project under `estim:v1:<id>`, so a reload brings you back to the same screen.

**Bundles**
- Hand-written project data is typed TS, lazy-loaded with one chunk per project. Generated assets go in `public/b/<id>/`.
- `src/types/bundle.ts` (`ProjectBundle`, `Post`, `Doc`, `Ref`…, drafted in the architecture report) is written first. That lets the UI and data agents work at the same time.
- **Refs are written as quotes**, e.g. `{d:'bsk', p:13, q:'20 timmar för inventering'}`. `refs.ts` resolves each quote to boxes using the word layer. A quote that doesn't resolve fails validation.
- `qFrom: {doc, codes}` takes a post's quantity from the symbol boxes, so the quantity chip always equals the number of boxes on the drawing.

**Porting `Main.dc.html`**
- *Data branches:* the prototype's 61 `isK` references become bundle fields.
- *Removed:* `KONSTR`, diff, vv, cmp, siteKrav.
- *Ported 1:1 into `lib/calc.ts`, with unit tests:*
  - quantity precedence override > formula > estimate > q0
  - level transitions
  - seriefaktor up to `serieMaxSec`
  - outside-total posts, section sums, `veck`
  - a small formula evaluator
  - review timestamps, the splitter (0.25–0.85), scroll restore
- *Tokens:* copied from the spec and tuned for screen sharing: base 15 px, body weight 400, muted `#4F4E5B`. Hero numbers stay at weight 200.
- *Tabs:* keep ov, kalk, doc, krav, m, set.
  - **fr** and a new **Risker** tab go into the project nav.
  - **anbud** becomes reachable, and its price rows turn into input fields.
  - Hide komp, site and mat. komp's content already sits in Översikt under "Innan du lämnar anbud".

**Viewers**
- `PageView`: A4 pages, as in the prototype.
- `DeepZoomView`: OpenSeadragon for the 11 E-sheets.
  - **Tiles:** each sheet goes through `pdftoppm -r 200` to 15 747×6 622 px, is masked, then cut with Pillow into DZI tiles of 512 px as webp q70. In total about 5 300 tiles, 40 MB, roughly 4 minutes.
  - **Overlay:** a single SVG in image coordinates.
  - **Legend panel:** the code list, with counts and swatches from Bilaga 1.
  - **Presets:** Serviceverkstad, Plåtverkstad, Försäljning, Lager.
  - **Two-way links:** a calc row lights up its boxes and flies to them; a box selects its post.
  - **Status:** text-layer boxes are **Räknad**. Ambiguous ones (VPS ×2, circled numbers) are **Förslag**, drawn dashed, with a "Godkänn antalet" button.
  - **Layouts:** "Bredda" inside the Källpanel, and "Helskärm".

**Password gate**
- `middleware.ts` (Vercel Routing Middleware) serves a styled Estim login page.
- `POST /login` checks `DEMO_PASSWORD` and sets an HttpOnly cookie `HMAC(AUTH_SECRET)` for 30 days.
- `/brand` and `/fonts` are excluded. No secret in the repo. I pick a password, set it in Vercel and tell you.

**Upload flow**
- *Dropping:* a folder can be dragged in (`webkitGetAsEntry`) or picked through the drop zone (`webkitdirectory`).
- *Matching:* the prototype's `ak()` normalises file names. A folder matches a project when ≥80 % of the names match.
- *Reading animation:* ~12 s with the prototype's weighting. Kolven folds its A-set into one row, "A · 80 handlingar".
- *Unknown folder:* the real file names appear, then "Underlaget är uppladdat och läses in. Projektet öppnas när kalkylen är klar.", then an "I kö" row in the list. No errors.
- *Hidden reset:* `Ctrl+Alt+Shift+0` or `?reset=1`. Afterwards Kolven is unread, Ekorren and Fågeln are read, and no reviews are set.
- *Preload:* the next images are fetched when the browser is idle.

**Exports**
- All built in the browser, because the typed prices only exist there.
- One `AnbudDocModel` feeds every format:
  - **PDF** with `@react-pdf/renderer`: anbud (Kolven, Ekorren) or offert (Fågeln)
  - **Excel** with `exceljs`: the calc, plus the client's own form for Kolven
  - **Word** with `docx`: the questions to the client
- Each library loads on demand.
- A unit test checks that the model contains no kronor except what the user typed and quoted AF terms.

## Data pipeline
- Runs once on the estim-os `.venv` plus poppler. The outputs are committed.
- The deny-list of real names is kept **outside the repo**, at `~/estim-demo-private/redact.<id>.json`, and read via `ESTIM_PRIVATE`.

| Script | Does |
|---|---|
| `render.py` | `pdftoppm -r 150` → redact → cwebp q78 at 1400 w, plus a thumbnail sprite. The A-set is rendered at 1240 w, so no page is ever blank. |
| `text.py` | `pdftotext -bbox-layout` → lines and words as % boxes, already redacted |
| `redact.py` | One rule engine, `{match, replace, docs?, pages?}`. On the text layer it swaps the string, paints over the word box and draws the replacement in. Raster and outlined pages get manual % boxes. The date shift uses the same engine. |
| `tiles.py` / `symbols.py` | DZI tiles; tag regex per sheet, leaving out the legend (x>5300) and grid labels → `sym/<doc>.json` |
| `tables.py` | xlsx → `{cols, rows}`, redacted. Kolven's dummy figures (402,99 etc.) are dropped. |
| `fageln.py` | Masks the prototype's docx page images (from `~/Downloads/estim Anbud – Dashboard-project/assets/`). Re-renders Witty/Polebox. |
| `ekorren.py` | Swaps the scans with tenants' handwritten names for HSARK p6/p8, re-measures the room-type boxes (only the labels you can see), and adds HSARK, the K-utlåtande and the anbudsformulär |
| `dropfolders.py` | Builds the three folders the presenter drags in, at `~/Desktop/estim-demo/`, with renamed files. PDFs are rebuilt from masked pages; xlsx/docx are saved again with the names replaced. |
| `contact.py` | Contact sheets of every masked region, plus every symbol box drawn over its image, for a human to check |

**Name replacements**
- Bilia → Kolven / Mälardalens Bil AB.
- Södertälje, Släpvagnen, Morabergsvägen, Telge Nät, Balder, Plan57, PrimaPlan, Scharc and MotorIT are replaced.
- Ekorren: Baggen, the street names, Teoge and MCK are replaced.
- All personal names, phone numbers, e-mail addresses, org.nr and `P:\`/SharePoint paths are replaced.
- Fågeln: Volt's identity and every kronor figure are masked.
- Files with "Bilia" or "VOLVO" in the name are renamed.
- A-42-4-1003 (it carries a price note) is listed but never shown.

**Date shift.** Deadlines move into the next few weeks; revision dates stay as they are.

| Project | Shift |
|---|---|
| Kolven | Anbud due **21 Dec 2026**. Questions close 10 working days earlier, which is **7 Dec, the day of the demo**. |
| Ekorren | Anbud due about 18 Dec. The whole tidplan moves +1 year: the table, the questions and the AF pages. |
| Fågeln | Answer due about 11 Dec. |

The original dates are painted over on every AF page the script shows.

**`scripts/validate.ts` checks:**
- sums
- every ref and quote resolves
- `qFrom` equals the number of boxes
- every post has a source or a stated Antagen basis
- forbidden words in src, bundles and `dist/` (prototyp, exempel, demo, kommer snart, `[…]` placeholders, Volt, Wikells, TODO, "För ")
- no kronor outside `quote:true`
- no deny-list names in bundles, `dist/`, drop folders or xlsx/docx
- every deny-list hit on a text layer is masked

## Datasets (full tables in the storyboard report, §2–5)
**Kolven: 80 posts in 12 moment, 4 343 h.** Bekräftad + Räknad = 1 543 h. Options A (42 h) and B (27 h) sit outside the total.

*Changes from the blueprint:*
- L1i 0,55 h = Sektionsdata 0,41 plus 0,14 recessed/DALI.
- Cable 5 700 m.
- 298 L3k (the restaurant is excluded, and that becomes a question).
- Projektering 524 h.
- 11 etappytor.
- Tillägg split into three lines: ombyggnad 10 %, pågående verksamhet 8 %, höjd 20 % on workshop posts.
- Arbetsledning 10 %.

*Anbud:*
- Riktpris split across the client's 7 areas, in hours.
- Hours per central (A1J 67, A1F 41, A1P 33, A1D 13), which E-BSK p13 requires.

*Contents:*
- 12 questions, with the deadline "idag, 7 dec".
- 12 risks with hour ranges and how each is handled.
- A "Villkor i AF" block: vite 0,5 %/week with no completion date, 500 000 kr per key-person swap, no indexation, 50/50, samordning without compensation.
- 6 missing documents and 11 contradictions.
- 24 "Poster utan ritning".

**Ekorren: rebuilt on Sektionsdata typrum.**

| Typrum | Code | Count | h |
|---|---|---|---|
| Kök | 4.002 | 83 | 15,85 |
| WC/Dusch | 4.010 | 87 | 17,52 |
| Sovrum | 4.013 | 169 | 6,09 |
| Vardagsrum | 4.015 | 82 | 9,52 |
| Hall | 4.019 | 82 | 4,96 |

- Typrum sum: 5 056 h (61,7 h/lgh).
- Ombyggnadstillägg +15 % and seriefaktor −8 % are separate rows, and you can change them live.
- The ×1,193 scaling is removed.
- Central 9,56 h (15.022).
- Post 9.8 = 4,0 h, Bekräftad (YKB.6).
- **Total about 9 260 h** (90 h/lgh in the flats).
  - There is no Volt calc for Baggen (`project.json: volt_estimate none`), so there is no answer key to contradict.
  - If the estimator review finds it high, the only levers are seriefaktor and the tillägg. Never scale the norms.

*Flags:*
- Delete the false "saknas" flags (A-ritningar, K-utlåtande, original drawings, offer). Rename the "offer" document correctly: it comes from a moving firm, not the electrical subcontractor.
- Keep "Brandskyddsbeskrivning saknas".
- Add a new conflict: Somatherm Haga (El SBP.183) vs Habo Fern 7 (Kök Bad).

*Bid form:* production weeks per etapp come out at 9/10/12/11, plus lokaler 4, worked out from crew size against each etapp's window. The summer holiday falls in etapp 2. The etappvite "jämkas ej" is quoted.

**Fågeln: 17 posts, 67,7 h, 4,8 h per laddpunkt.**

*Hooks:*
- RCD typ A vs B. This is a chain: the product sheet that came with the job is for the wrong model (XVL122CLM 22 kW), so the DC protection can't be verified.
- Witty Pro is missing from the Polebox list, and the 270 D has no product sheet.
- 154 kW ≈ 222 A against LLM 20 with an unknown main fuse.
- 56 modules may not fit in the existing central.
- The grant is quoted, not promised.

*Documents in the app:* Offertbeskrivning, Materiallista 198, Produktblad Witty Pro, Produktblad Polebox 270.

**Copy.** The storyboard report §6 has the full table. In short:
- Remove every prototype or placeholder string, the "estims schablon" wording, and every "Volt"/"konstruktör" reference.
- "70 poster" becomes the real counts.
- The list column shows "Timmar".
- Status per project: Kolven "Under kalkyl", Ekorren "Frågor skickade", Fågeln "Klar att skicka".
- New strings for the drawing viewer, risk register, checklist, export and login are spelled out in the report.

## Storyboard (~14:30; presenter lines in report §1, which become `docs/demo-script.md`)
| Time | Beat |
|---|---|
| 0:00 | Hem. "Tre riktiga förfrågningsunderlag, förberedd körning." Ekorren and Fågeln are already in the list. |
| 0:20 | Drag the folder "Bilhallen Kv. Kolven" in: 102 files → reading animation → "Stämmer uppgifterna?", with a source on every field. Don't click the date chip. |
| 1:10 | Översikt: 4 343 h, of which 1 543 h are in the documents or counted from drawings; 4 montörer ≈ 24 v |
| 1:40 | Post 6.1: 825 × 0,55 h, with its norm chip. Then "Visa på ritningen" opens E-63F-01-1100 in full. |
| 2:10 | Serviceverkstad preset (168 boxes) with the legend row from Bilaga 1, then 6.2 ↔ 6.1, then the Förslag chips |
| 2:50 | The Tanka risk, with E-BSK p12 highlighted, and post 2.4 |
| 3:25 | Contradiction: 8 L3k drawn in the restaurant, which is excluded (E-63F-01-1110) |
| 4:00 | Risker: hours, plus "Villkor i AF" with kronor quoted |
| 4:40 | Frågor: 12 questions, "sista dag idag", exported to Word |
| 5:10 | Poster utan ritning (24) |
| 5:35 | Anbud: the client's form; type in 7 area prices (numbers on a card); hours per central; options |
| 6:25 | Export to the client's own Excel form |
| 6:50 | Ekorren: rooms by typrum, change the seriefaktor live, the HSARK plan, the handdukstork conflict, 9.8 = 4 h, crew per etapp with holidays, the bid form's weeks |
| 11:00 | Fågeln: four documents, RCD chain, product sheet, 154 kW, offer PDF with the grant as a quote |
| 13:10 | Aktiva projekt: "Varje timme har en källa, och priset är ert." |

**Not shown:** Inställningar, hidden tabs, original 2025 dates, Bilaga 2 p2–9, the dummy form figures, Volt's offer page, the old scans.

**Honest Q&A line:** "Is this live?" → "It's a prepared run on three real tender sets. The engine that does this is in development."

---

## Execution
Commits go to `main` in the new repo, which nobody else uses. Deploys run from a local build through the Vercel CLI. Approving this plan approves the following: creating the private repo, pushing, deploying to Vercel `nest-swe-ab`, and running the multi-agent workflow in phase 1.

**Phase 0: me (foundation)**
- Copy the research into `docs/research/`.
- Scaffold the app and write `types/bundle.ts`, `tokens.css`, the `ui/*` primitives (Button, Chip, LevelChip, StatusGlyph, NormChip, Card), the store skeleton, routes with Shell stubs, a fixture bundle, `pipeline/engine/common.py` and the private deny-lists.
- First commit and push.

**Phase 1: Workflow, about 10 agents in parallel. Each owns its files outright.**

| Agent | Owns | Work |
|---|---|---|
| P | `pipeline/engine/*`, `public/b/*` | Pages and lines for all 3 projects first, then tiles, symbols, drop folders, contact sheets |
| DK | `src/projects/kolven/*`, `pipeline/projects/kolven.yaml` | Kolven bundle from the blueprint and storyboard tables |
| DE | `src/projects/ekorren/*` | Ekorren port plus the typrum rebuild, flags, weeks per etapp, anonymisation |
| DF | `src/projects/fageln/*` | Fågeln port plus the sharpened hooks |
| U1 | `app/*`, `screens/*`, `middleware.ts` | Shell, sidebar with Estim logos, Home, list, drop, reading, confirm, login page, reset, preload |
| U2 | `lib/calc.ts`, `state/store.ts`, tabs ov/kalk/set/risker | Calc port with tests, Översikt, Moment, Risker, poster utan ritning |
| U3 | `viewers/*`, `project/Kallpanel/*`, tab doc, search | PageView, DeepZoomView, Källpanel, splitter, `refs.ts` |
| U4 | tabs krav/m/fr/anbud, `export/*` | Kravkontroll, Mängdunderlag, Frågor, Anbud forms per case, PDF/Excel/Word |
| V | `scripts/validate.ts`, `e2e/*` | Validator, Playwright storyboard with screenshots and video |

**Phase 2: me plus review agents, looping until clean**
- Wire up the real bundles, then run the validator and Playwright.
- I read every screenshot.
- Four reviews run in parallel:
  1. a senior el-kalkylator persona on all three calcs, questions and risks
  2. a Swedish copy pass with `unslop` over UI strings and bundle text
  3. an anonymisation audit (contact sheets, validator, a grep of `dist/` and the drop folders)
  4. a design critique of the screenshots at 1440×900 against the prototype spec
- Also hand-check the 168 Serviceverkstad boxes and the HSARK room-type labels on the contact sheets.

**Phase 3: deploy and demo kit**
- Commands:
  - `gh repo create Estim-se/estim-demo --private --source . --push`
  - `vercel link --scope nest-swe-ab`
  - `vercel env add DEMO_PASSWORD` and `vercel env add AUTH_SECRET`
  - `vercel build --prod && vercel deploy --prebuilt --prod`
  - `vercel domains add demo.estim.digital`
- **You (or whoever holds one.com):** add a CNAME `demo` → `cname.vercel-dns.com`. Until it propagates, use the `*.vercel.app` URL, which is behind the same gate.
- Demo kit:
  - the offline fallback (`bun run build && bunx vite preview`)
  - a backup video from the Playwright run at 1440×900
  - drop folders on the Desktop
  - `docs/demo-script.md` with the storyboard, presenter lines, Q&A, the card of riktpris figures, and the rehearsal checklist (Chrome full screen at 100 % zoom, a clean profile, Focus mode, screen sleep off, test the folder drag, three timed runs)

**Cut order if anything slips:**
1. Word export
2. Accepting Förslag boxes (keep the status display)
3. Ekorren's Per rum view
4. Helskärm (keep Bredda)
5. Excel styling
6. Search

**Never cut:** drop → read → project, Översikt, Moment with the Källpanel and drawing viewer, Anbud with PDF, anonymisation, the gate, the validator.

## Verification
1. `bun test`: the calc port, quote resolution, and the AnbudDocModel kronor guard.
2. `bun run validate` reports zero errors across all 3 bundles, `dist/` and the drop folders.
3. `bunx playwright test e2e/storyboard.spec.ts` at 1440×900, DPR 2. It runs login → reset → folder drop → every storyboard beat → the PDF/Excel/Word downloads, and fails on any console error or 4xx. The screenshots go to `e2e/out/`, which I review.
4. Run the same spec against the deployed URL, and against the offline preview with wifi off.
5. Do one manual run in Chrome on the 13" screen, dragging the folder from Finder.

## Open items for you
- Someone with one.com access adds the CNAME tonight.
- Ekorren goes from 5 760 h in the prototype to about 9 260 h on the typrum basis. The estimator review checks it. Say so if you'd rather start leaner, for example seriefaktor −15 %.
- Reminder from earlier: the public repo `Estim-se/estim-product` has a `.env` committed at its root.
