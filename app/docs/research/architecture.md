I've read the three reports, the prototype's `calcFor`/`anb`/`tx`/branch sites, the Kolven EL folder and the Ekorren tender folder. I did not write any files.

# Estim demo: implementation plan

## 0. Corrections and decisions to confirm
1. **Fågeln's sources are Volt's own offer.** The docx p2 holds a cost summary in kronor and `Offert nr 198` is Volt's priced offer. As they stand they break the "no kronor" and "no Volt" rules. My recommendation: keep docx p1 as "Beskrivning av arbetet". On docx p2, mask the cost table but keep the grant text. Keep Offert 198 as "Materiallista" with the price columns and Volt's identity masked; it carries the RCD typ A/B hook. Drop `cmpNote`, `diffStr`, `vv` and `KONSTR` everywhere.
2. **Ekorren's schedule is in the past.** Byggstart is v10 2026, and etapper run 2026–27. Shift the whole schedule by +1 year in the `tid` table, in Q10 and on the AF pages where it appears. Anbud and question deadlines move to 14 and 18 Dec 2026.
3. **Real names stay out of the repo.** The deny-list and the regex rules that contain real names live outside it, at `~/estim-demo-private/redact.{kolven,ekorren,fageln}.json`. The pipeline reads that folder through `ESTIM_PRIVATE`. Otherwise the private repo would itself hold the names it is meant to hide.
4. **Volvo and Nissan.** I suggest keeping them: they are car brands, not the client. Södertälje, Släpvagnen, Morabergsvägen, Telge Nät, Tanka, Balder, Plan57, PrimaPlan, Scharc, every person, phone, e-mail, org.nr and `P:\` path get replaced. **You need to decide this.**
5. **Signature and logo on the offer document.** This is the contractor's document, so it needs a contractor identity. The prototype has "För Volt Vision". I propose one file, `src/config/account.ts`, holding a neutral fictitious firm plus estimator name, title, phone and org.nr. **You need to decide this.**

## 1. Stack and repo (`Estim-se/estim-demo`)
I confirm Vite + React 18 + TS, bun, react-router, lucide-react (`strokeWidth 1.6`) and Outfit. Three corrections:
- **Outfit self-hosted.** Use `@fontsource-variable/outfit`, plus a TTF in `public/fonts` for PDF export. No Google Fonts call, so the offline build works.
- **Hybrid bundles instead of plain JSON.** The hand-written project data is typed TS in `src/projects/<id>/`, lazy-loaded with `import()` so each project is its own chunk. The heavy generated assets go in `public/b/<id>/`. TS catches schema errors when it compiles.
- **The gate lives entirely in `middleware.ts`.** GET with no valid cookie returns an inline, styled login page. POST `/login` compares against `DEMO_PASSWORD` and sets an HttpOnly cookie, `estim_auth = HMAC-SHA256(AUTH_SECRET, "v1")`, for 30 days. The matcher excludes only `/brand/*` and `/fonts/*`. No secret is in the repo, and there is no API function.

```
src/ app/ (router, Shell, Sidebar, Header, reset, preload)  screens/ (Home, ProjectList, Upload, Reading)
     project/ (tabs/*, Kallpanel/*)  viewers/ (PageView, DeepZoomView, SvgOverlay, Splitter, Thumbs)
     lib/ (calc.ts, refs.ts, search.ts, format.ts)  state/ (store.ts zustand+persist)  export/  ui/ (primitives)
     types/bundle.ts  styles/tokens.css  projects/{kolven,ekorren,fageln}/  config/account.ts
public/ b/<id>/{manifest.json, pages/, thumbs/, lines/, tiles/, sym/}  brand/  fonts/
pipeline/ engine/*.py  projects/<id>.yaml      scripts/validate.ts   e2e/storyboard.spec.ts
```

**Routes:**
- `/`, `/projekt`, `/nytt`, `/nytt/las`
- `/p/:id/:tab`, where the tab is one of `oversikt|moment|underlag|krav|mangder|fragor|anbud|installningar`
- Query params: `?sel=p:6.1|q:3|r:2|s:6|a:12`, `&doc=&p=`, `&panel=1|wide`, `&kv=room`

Everything else is persisted per project under `estim:v1:<id>`: overrides, settings, moment reviews, page reviews, kmark, sent questions, typed prices and the projects list. A reload therefore lands on the same screen.

## 2. Port strategy

**Component tree:**
- `Shell` contains:
  - `Sidebar`: estim wordmark `<img>`, which collapses to the icon; nav; "Senaste projekt"; PNAV
  - `Header`: H1, Utkast, Sök, panel toggle
  - `<Outlet>`
- Under the outlet:
  - `Home`: greeting with the intro icon, re-keyed on each visit; `DropZone`; "Fortsätt"
  - `ProjectList`
  - `Upload`: `DropZone` plus `FileRows`
  - `Reading`: `ReadingCard`, then `ConfirmForm`
  - `ProjectShell`: `<main>{Tab}</main>` plus `Kallpanel`
- `Kallpanel` contains `ContextCard` (Post/Section/Q/R/Flag/Object), `Splitter`, and `SourceViewer`, which switches between `PageView`, `DeepZoomView` and `TableView`.
- Global: `SearchModal`, `Toast`, `ConfirmDialog`.

**Tabs:**

| Tab | Demo |
|---|---|
| ov, kalk, doc, krav, m, set | keep |
| fr | keep, **and add it to PNAV** (it is the strongest material for a contractor) |
| anbud | keep and make it reachable (the prototype's `PR=false` blocks it). The price rows from `anbGen` become estimator input fields. |
| komp | hide. Its content already appears in Översikt's "Innan du lämnar anbud". |
| site | hide ("Foto och röst kommer") |
| mat | hide |

**Dataset branches.** The prototype has 61 `isK` references and 47 ternaries. Each one moves into a field of the bundle:

| Prototype (line) | Bundle field |
|---|---|
| KD/KRT 1699, regex krav 1592–1620, kHasNotRead 3073 | `krav[]` (precomputed by the pipeline), `copy.kravTitle`, `krav.notRead` |
| SEC/SCOPE 1745 | `sections[{k,name,scope}]` |
| F/FD 1777, serie cutoff 1798, SCH 1587 | `posts[].formula`, `posts[].estimate`, `calc.serieMaxSec`, `settings[]` |
| ingOf 2004, konTxt 2011 | `posts[].ingar`, `posts[].extNote` |
| page status 1868/1871, stText 1942 | `docs[].pages[].status` |
| aptRefs, aGrid/aColDefs/aFilt/cellsOf 2629–2643, mRec, typeView, mTiles, MDEF, mRows, mLead, mNote | `objects` (a generic table: columns, rows, filters, refs) and `quantities[]` |
| initFor 2078 | `defaults{settings, open, doc}` |
| KAR/BAG/FILL/pickSet 2114–2128, STEPS/NUS/pr2/PS/filesSummary | `files[]`, `fill`, `reading` |
| OUTON 2318, tidOn 2336, UL/UL1/aptP 2273 | `calc.outsideTotal`, `crew`, `kpi{label,count}` |
| MISSDOC 2612, forut 2698, SCOPE_IN/UT 2700 | `flags[]`, `overview{scopeIn,scopeOut}` (assumptions are derived) |
| setGroups 2748, brandOf 2771, sSuggest 2812 | `settings[]`, `products[]`, `search.suggest` |
| anb 2823, anbChecks 2855, tx 2877 | `anbud: AnbudSpec`, `copy` |
| KONSTR, diff, vv, cmp, siteKrav | **deleted** |

**Interfaces fixed in phase 0**, in `src/types/bundle.ts`:
```ts
type Lvl='B'|'R'|'A'|'SM'|'SP'|'EXT';            // runtime adds 'I','SC'
type Ref={d:string;p:number;q?:string;r?:Rect[];sym?:{codes:string[]};rows?:string};
type Rect=[x:number,y:number,w:number,h:number]; // % of page
interface Post{nr:string;sec:string;name:string;q:number|null;unit:string;lvl:Lvl;t:number;
  norm?:{code:string;h:number};basis?:string;ingar?:string;note?:string;extNote?:string;
  formula?:{expr:string;label:string};estimate?:{q:number;lo:number;hi:number;basis:string};
  qFrom?:{doc:string;codes:string[]};refs:Ref[];qtyRefs?:Ref[];product?:string}
interface Doc{id:string;name:string;file:string;group:string;kind:'pdf'|'xlsx'|'docx';
  view:'page'|'deepzoom'|'table';ar:number;pages:{img:string;status:PageStatus;summary:string}[];
  dzi?:string;sym?:string;table?:string}
interface ProjectBundle{id:string;meta:Meta;files:FileEntry[];docs:Doc[];sections:Section[];
  posts:Post[];settings:SettingGroup[];questions:Q[];risks:Risk[];flags:Flag[];krav:Krav[];
  objects?:ObjectTable;quantities:QtyRow[];products:Product[];reading:ReadingSpec;fill:Fill;
  anbud:AnbudSpec;calc:{outsideTotal:boolean;serieMaxSec:number};crew?:{mont:number};
  kpi:{label:string;count:number};copy:Record<string,string>;search:{suggest:string[]}}
```

**Refs are written as quotes.** A ref looks like `{d:'bsk',p:13,q:'20 timmar för inventering'}`. At build time `refs.ts` resolves the quote to `r` boxes from the word layer, so nobody measures rectangles by hand, and a quote that doesn't resolve fails validation. `qFrom` takes a post's quantity from the symbol boxes, so the quantity chip always equals the number of boxes drawn.

**Logic to port faithfully** (`lib/calc.ts`, with unit tests against the prototype's numbers once the kronor are stripped out):
- **Quantity precedence:** override, then formula, then estimate, then `q0`.
- **Level transitions:** SM becomes I or SC; A plus an override becomes I; an edited factor (`ft`) also becomes I.
- **Hours:** the series factor applies to sections up to `serieMaxSec`. EXT contributes 0 h.
- **Out-of-total:** when `outsideTotal` is set, SC, SP and EXT posts sit outside the headline total.
- **Aggregates:** section sums, level counts, `veck = round(hIn/(mont·40))` and `kpOpenN`.
- **Formula `expr`:** a 40-line evaluator handling `+ − × ÷` and `round` over counts and settings.
- **Other state:** the review timestamps, the `saveBack`/`goBack` scroll restore, the splitter (0.25–0.85, Arrow keys, double-click reset), and the search hits with their link status.

**Tokens.** Copy `tokens.css` verbatim from the spec, with these changes for screen share:
- base 15px, body weight 400 (instead of 300), muted `#4F4E5B` (instead of `#5F5E6B`)
- hero numbers stay at weight 200
- the canvas is designed for a 900px height

## 3. Viewers
**(a) A4 `PageView`.** This is the prototype's page viewer as it stands: webp pages, % boxes with hanging tags, focus autoscroll after 60 ms, zoom ×1.25 within 0.6–4, pulse, and thumbnail sprites.

**(b) `DeepZoomView`, used for the 11 E sheets: OpenSeadragon plus a single SVG overlay.**
- **Tiles:** render each sheet whole with `pdftoppm -r 200`, giving 15 747 × 6 622 px (104 Mpx, about 312 MB RGB, fits in memory). Apply the masks, then slice with Pillow into DZI tiles of 512 px with overlap 1, encoded as webp q70.
- **Strips:** `-x -y -W -H` strip rendering is only needed if the hero sheet goes to 300 dpi.
- **Readability:** a 13 pt tag becomes 36 device px. With `maxZoomPixelRatio 2` on a DPR-2 screen, the tags are readable.

| | per A0+ sheet | total (9 A0+, 2 A1) |
|---|---|---|
| tiles | ≈540 | ≈5 300 |
| bytes | 3–8 MB | ≈40 MB |
| render + slice | 30–60 s | ≈4 min with 4 in parallel |

**Overlay and interaction:**
- One `<svg>` in image coordinates, re-transformed on `update-viewport`. Labels render only above a zoom threshold; at whole-floor zoom the boxes are coloured rectangles.
- Clicks are caught by a MouseTracker on the SVG and hit-tested by `data-i`.
- The legend panel lists codes, counts and swatches. Clicking a code highlights its boxes and runs `fitBounds` over them.
- The link works both ways. A calc row sets `sel`, which highlights its boxes and flies to them. A box selects its post.
- Status: boxes from the text layer are **Räknad**. Ambiguous ones (VPS ×2, the circled 1 and 4) are **Förslag**, drawn dashed in sand.
- Placement: the viewer sits in the Källpanel. "Bredda" widens it, and a "Helskärm" portal opens the same instance at 100vw.

**Rejected:** a CSS transform over 3 fixed images, because browsers can't decode a 16k image reliably. Raw vector SVG is far too heavy.

## 4. Data pipeline
It runs once, on the venv plus poppler, and its outputs are committed.

| Step | Output |
|---|---|
| `render.py`: `pdftoppm -r 150`, then redact, then cwebp q78 at 1400w; thumbs into 90×128 sprites | `pages/<doc>-<p>.webp`, `thumbs/<doc>.webp` |
| `text.py`: `pdftotext -bbox-layout`, lines and words as % boxes, redaction applied | `lines/<doc>.json`, plus words for masking |
| `redact.py`: one rule engine `{match, replace, docs?, pages?}` from the private JSON. Text layer: replace the string and paint over the word's box, then draw the replacement in Helvetica sized to the box height. Raster and outlined pages: manual `%` boxes. Date shifts use the same engine. | applied in place |
| `tiles.py` (above) | `tiles/<doc>.dzi` + `_files/` |
| `symbols.py`: tag regex per sheet; leave out the legend (x>5300) and grid labels | `sym/<doc>.json {legend, boxes:[[x,y,w,h,ci,st]]}`, counts in the manifest |
| `tables.py`: openpyxl to `{cols, rows}`, redacted; Kolven's dummy numbers dropped | `tables/<id>.json` |
| `fageln.py`: reuse the prototype's docx page blobs (keeps the krav boxes aligned), apply manual masks; re-render Witty and Polebox | pages |
| `ekorren.py`: swap the plan 5/vind scans for the clean HSARK pages 6 and 8; re-measure flat boxes from the text layer; add HSARK, K-utlåtande and Anbudsformulär | boxes |
| `dropfolders.py`: rebuild each folder under `~/Desktop/estim-demo/` with renamed files. PDFs are rebuilt from the masked page images (Pillow PDF), so page counts match. xlsx and docx are re-saved with the text replaced. | 3 folders + zips |
| `contact.py`: contact sheet of every masked region, for visual review | `out/review/*.png` |

**Pipeline status:** `manifest.json` per project. A-set pages are rendered too, at 1240w, so no Kolven page is ever empty. That is about 400 Kolven pages.

**`scripts/validate.ts` (bun) checks that:**
- section and total sums match
- every `Ref` resolves to an existing page, and every `q` quote is found
- `qFrom` equals the box count
- every post has refs or `qtyRefs`, or carries a `basis` when it is A
- no forbidden words appear in app strings, authored data or `dist/`: prototyp, exempel, demo, kommer snart, `[A-ZÅÄÖ…]` brackets, Volt, Wikells, TODO
- no `\d…\s?(kr|kronor|SEK)` appears outside fields marked `quote:true`
- no deny-list terms appear in bundles, lines, `dist/`, drop-folder names or the xlsx/docx contents
- every deny match in a text layer has a mask box

## 5. Exports
All three are built client-side, because the typed prices only exist in the browser. Each library is lazy-loaded when its button is pressed.
- **Model:** one pure `AnbudDocModel` is built from the bundle, the state and the typed prices.
- **PDF:** `@react-pdf/renderer`, using Outfit TTF.
- **Excel:** `exceljs`. Sheets: Kalkyl (Nr, Post, Mängd, Enhet, Tid/enh, Timmar, Säkerhet, Källa, Norm), Moment, Frågor och risker.
- **Word:** `docx`. It is cheap because it reuses the same model.
- **Rules:** an empty price field renders as an empty form field. A unit test asserts that the model contains no kronor apart from the typed values and the quoted AF terms.

## 6. Upload flow
- **Drop:** `webkitGetAsEntry` recurses through folders. The hidden input uses `webkitdirectory`. Zips match on their name.
- **Matching:** names are normalised with the prototype's `ak()`. A drop matches a bundle when at least 80 % of its `files[].name` are present. A match plays the reading animation:
  - about 11–13 s at the prototype's weightings
  - Kolven shows one row per EL/AF/Övriga file and folds the A set into "A · 80 handlingar" with a page counter
  - it ends on the confirm form, then the project (deduplicated by id)
- **Unknown drop:** the real file names are listed and a short read plays. It ends with "Underlaget är uppladdat och läses in. Projektet öppnas när kalkylen är klar." The list gets an "I kö" row with a ring glyph; it opens a calm status card and can be deleted. There are no errors.
- **Reset:** Ctrl+Alt+Shift+0, or `?reset=1`. Either clears `estim:v1:*` and goes to `/`.
- **Preload:** on Home, at idle, fetch Kolven's `preload[]` (reading screen plus the first overview images and the hero sheet's low DZI levels). When a project opens, fetch the pages behind its top refs.
- **List:** at start it holds Ekorren and Fågeln, already read; Kolven appears once dropped. "Beräknat" shows hours. An optional "Inlämnade" group adds 4 rows styled as plain, non-interactive table rows: no hover and no chevron, so nothing looks clickable.

## 7. Execution split

| Phase | Agent | Owns (exclusively) | Size | Depends on |
|---|---|---|---|---|
| 0 (≈1.5 h) | Lead | scaffold, `types/bundle.ts`, `tokens.css`, `ui/*` primitives, `state/store.ts` skeleton, routes, `projects/_fixture`, `pipeline/engine/common.py` | 1.2k LOC | — |
| 1 | P (pipeline) | `pipeline/engine/*`, `public/b/*/` generated | 1.2k py, about 1 h runtime | 0 |
| 1 | DK (Kolven data) | `src/projects/kolven/*`, `pipeline/projects/kolven.yaml`, private redact | 1.5k | P pages and lines first, then sym |
| 1 | DE (Ekorren data) | `src/projects/ekorren/*`, yaml. Remove ×1.193; Sektionsdata `norm` chips; fix the 4 false "saknas"; 9.8 = 4 h | 1.2k | P |
| 1 | DF (Fågeln data) | `src/projects/fageln/*`, yaml | 0.5k | P |
| 1 | U1 | `app/*`, `screens/*`, `middleware.ts` | 1.3k | 0 |
| 1 | U2 | `lib/calc.ts`, `state/store.ts` (handed over), tabs ov/kalk/set | 1.5k | 0 |
| 1 | U3 | `viewers/*`, `project/Kallpanel/*`, tab doc, `SearchModal`, `lib/refs.ts`, `lib/search.ts` | 1.6k | 0, fixture |
| 1 | U4 | tabs krav/m/fr/anbud, `export/*` | 1.8k | 0 |
| 1 | V | `scripts/validate.ts`, `e2e/*`, deploy notes | 0.5k | 0 |
| 2 (≈2 h) | Lead | wire the bundles, a Swedish copy pass, storyboard fixes | — | all |
| 3 (≈1 h) | Lead + V | deploy, DNS, recording | — | 2 |

**Cut order if time runs short:**
1. Inlämnade rows
2. Word export
3. Accepting Förslag boxes (keep the status display)
4. Ekorren Per rum view
5. Kök Bad 41 p
6. Helskärm (keep Bredda)
7. Excel styling
8. Search, cut last

**Never cut:** drop → read → project; Översikt; Moment + Källpanel with the drawing viewer; Anbud plus PDF; anonymisation; the gate; the validator.

## 8. Verification and deploy
**Playwright** (`e2e/storyboard.spec.ts`), at 1440×900 with DPR 2:
- Run order: run the validator first, then log in, reset, and drop with `setInputFiles` on the `webkitdirectory` input.
- Storyboard: Kolven reading → form → Översikt → Moment 6.1 → drawing zoom on L1i → Underlag → Krav → Frågor → Anbud with a typed price and the PDF/Excel download asserted → Ekorren → Fågeln.
- It saves `e2e/out/NN-*.png`, fails on any console error or 4xx, and uses `recordVideo` to produce the backup recording.

**Deploy:**
```
gh repo create Estim-se/estim-demo --private --source . --push
vercel link --scope nest-swe-ab --project estim-demo --yes
vercel env add DEMO_PASSWORD production; vercel env add AUTH_SECRET production
vercel build --prod && vercel deploy --prebuilt --prod
vercel domains add demo.estim.digital --scope nest-swe-ab
```
- **Today:** someone has to add the one.com CNAME `demo` → `cname.vercel-dns.com`.
- **Vercel Deployment Protection:** keep it off for production.
- **Local fallback:** `bun run build && bunx vite preview --port 4173`. Middleware doesn't run there, so there is no gate. Fonts, OSD and all assets are same-origin.

## Risks
- **Kolven hours rest on assumptions.** 825 L1i (against 196 existing fixtures) and many A-status lengths. Show them honestly as Räknad or Antagen. Expect the room for the 12.4 tillägg to be questioned.
- **Masking misses on raster pages** (Definition av områden, Bilaga 2 p2–9, the Fågeln docx). Mitigation: the contact-sheet review plus a human look.
- **File-count limits on Vercel.** About 6.5k files and 150 MB. Tiles are set to 512 px to stay well inside them.
- **Middleware on every tile.** If latency shows, take `/b/*/tiles/` out of the matcher; that content is anonymised.
- **Re-measuring Ekorren on the HSARK pages changes "63 av 82 antagna".** That is the intended correction, but every Ekorren copy line must be checked again.
- **The pipeline is the critical path.** The data agents need pages and lines within 2 h. P delivers pages and lines for all three projects first, then tiles and symbols.

### Critical Files for Implementation
- /Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-demo/src/types/bundle.ts (new: the fixed contract)
- /Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-demo/src/lib/calc.ts (new: port of `calcFor`, prototype lines 1693–1760)
- /Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-demo/src/viewers/DeepZoomView.tsx (new)
- /Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-demo/pipeline/engine/redact.py (new)
- /private/tmp/claude-501/s/897359175604/scratchpad/claude-0/a/00000000-0000-0000-0000-000000000000/scratchpad/artifact-files/34025e96-73d4-4a22-9c6e-410fcbeb7b2b/project/Main.dc.html (source; branch lines listed in §2)
