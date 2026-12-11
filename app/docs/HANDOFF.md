# Handoff: state on Mon 7 Dec 2026

## 7 Dec: aligned with the reference design (Main.dc.html)
Decided with the co-founder: the look and structure follow the reference design, the functionality follows this app.
- **Removed:** the Frågor and Risker tabs with their data (questions, risks, terms), the PDF and Word exports (along with @react-pdf/renderer and docx), the demo script, and every explanatory subtitle or sentence. Only titles, numbers and short labels remain.
- **Navigation:** Översikt, Underlag, Kravkontroll, Moment, Mängdunderlag, Anbud, Inställningar. The sidebar has Aktiva projekt and Nytt projekt; Hem is gone.
- **Översikt, top to bottom:**
  1. A read card with pages and krav, plus the "saknas" and "går isär" rows.
  2. Timmar, next to Bemanning.
  3. Innan du lämnar anbud, next to Grundmängder.
  4. Vad ska göras.
  5. Ingår / Ingår inte.
- **Exportera** in the header opens `src/project/ExportDialog.tsx`, which copies the reference design exactly:
  - The Excel button downloads the real `xlsx-calc`.
  - Wikells, Hantverksdata and Bygglet go through Anslut → Skicka; this only changes state and toasts.
  - The logos are in `public/brand/export/`.
- Kolven keeps the client's form (`xlsx-form`) as its own button in Anbud.
- `validate` allows "Wikells Byggberäkningar" in the dialog and ignores the English word "prototype" in library code under dist/.

## Earlier: state on Sun 6 Dec 2026, evening

The demo is Mon 7 Dec, from a 13" laptop at 1440×900. Plan: `docs/PLAN.md`. Presenter script: `docs/demo-script.md`. Research: `docs/research/`.

A new session should start with: "Read docs/HANDOFF.md and docs/PLAN.md, then continue with the remaining work in priority order."

## Where things are

| What | Where | In git? |
|---|---|---|
| App, bundles, generated assets (`public/b/`, 6 721 files) | this repo, `Estim-se/estim-demo` (private), branch `main` | yes |
| Live deploy | https://estim-demo.vercel.app, team `nest-swe-ab`, project `estim-demo` | – |
| Custom domain | demo.estim.digital. **The CNAME isn't added yet**: `demo` → `cname.vercel-dns.com` at one.com | – |
| Password and cookie key | Vercel env `DEMO_PASSWORD` and `AUTH_SECRET` (production). Local copy of the password: `~/estim-demo-private/password.txt` | **no, never** |
| Deny-lists with real names, terms | `~/estim-demo-private/redact.{kolven,ekorren,fageln}.json`, `terms.json` (read through `ESTIM_PRIVATE`) | **no, never** |
| Drop folders the presenter drags in | `~/Desktop/estim-demo/` (3 folders, 81 MB; override with `ESTIM_DROP`) | no |
| Source tender sets, only needed to rerun the pipeline | `~/estim-os-data/projects/{bilia-sodertalje,baggen-7-22,brf-karolinagarden}/tender/` | no |
| Pipeline Python | estim-os `.venv` plus poppler and cwebp | – |

**Data rules:**
- Never open `test-sealed/`.
- Never read `estimate/` or `other/`.
- `originals/` is read-only.
- Real names stay in `~/estim-demo-private` only.

## Commands

```sh
bun install && bunx playwright install chromium
bun test src            # 46 tests
bunx tsc -b             # typecheck
bun run validate        # 0 errors expected (≈86 warnings)
bun run build
# e2e against a local build: the default preview port is 4173. E2E_OUT keeps e2e/out untouched.
bunx vite build --outDir /tmp/dist-e2e && bunx vite preview --outDir /tmp/dist-e2e --port 4180 --bypass-lock &
E2E_URL=http://localhost:4180 E2E_OUT=/tmp/e2e bunx playwright test e2e/storyboard.spec.ts
# e2e against live (gate): E2E_URL=https://estim-demo.vercel.app DEMO_PASSWORD="$(cat ~/estim-demo-private/password.txt)"
# backup video at presenter speed: add E2E_PACE=4000 (ms per beat). The video lands in <OUT>/video/storyboard.webm
vercel link --scope nest-swe-ab          # once per machine, pick the existing estim-demo project
vercel deploy --prod --scope nest-swe-ab --yes --archive=tgz   # --archive is needed (6.7k files)
```

**Push:** use a gh account with write access to Estim-se. On the old machine that was `ibbe-futureventures`, through a token URL, because a global `insteadOf` rewrote https to ssh.

## Done
- Live deploy works:
  - The gate shows the login page. A wrong password gets 401.
  - The right password gets a 303 and a 30-day cookie.
  - Pages, data and tiles return 200. Tiles take 0.1–0.3 s once warm.
- Fixed since the first deploy. All of it is committed, but **not deployed yet**:
  - The Källpanel appears only once something is selected, on every tab. The header shows "Visa källan" only when the panel is closed and something is selected.
  - Post hours read the same in the table and the panel (453,8 h).
  - `fmtT` shows 3 decimals below 0,1 h.
  - The empty-selector page error in Moment is gone.
  - `refsOf` handles `s:`.
  - The demo script says 4 344 h.
- Status: tests, typecheck and the e2e storyboard pass locally. The e2e has not been rerun since the last panel change.

## Remaining work, in priority order

1. **Anonymisation audit.** It was stopped partway, so nothing is confirmed yet. Check:
   - the text layers, `dist/` and the drop folders, including pdfinfo metadata and xlsx/docx docProps
   - raster title blocks and the Kolven DZI title-block tiles
   - the earlier suspects: 'Bilias' on BSB p5, 'Plan 57', person names on AF p5/p15, BSK p28, the miljö document, BSB p2, 'Sharc', 'Ekensberg', and a 'Sverull' sign on A-40-03-1020
   - the original 2025 dates on the AF pages that are shown
2. **Apply the design and copy review fixes** below.
3. **Estimator review (stopped before it reported) and the drawing check (also stopped).** The drawing check covers:
   - the 168 Serviceverkstad boxes
   - every `qFrom` count against the PDF text layer
   - the preset rectangles
   - "8 L3k in the restaurant"
   - the Ekorren room counts against the ARK plans: Separat WC 28 or 39?
4. **Update `docs/demo-script.md` to what the screen shows:**
   - Ekorren 9 267 h and 113 h/lgh (the script says 9 261 and 90).
   - Riktpris areas 701/1 228/887 h.
   - "A-ritningar · 80 filer" vs 81.
   - The Excel export downloads directly, with no preview step.
5. **Deploy, then verify:**
   - Run the e2e against live.
   - Record a paced backup video.
   - In the morning, warm the tile cache on the demo laptop.
   - Rehearse in Chrome at full screen and 100 % zoom.
6. Someone with one.com access adds the CNAME.

## Design review: findings to apply
The reviewer worked from the earlier screenshots. **Not doing:** renaming "Försäljning Volvo/Nissan". The user decided that car brands stay. Hero numbers keep weight 200 (prototype design).

| # | Fix | Where |
|---|---|---|
| 1 | The label "Står i underlaget" sits on two different numbers (1 543 and 299 h). Rename the top-right label to **"Bekräftat eller räknat"**. | `src/project/tabs/parts/ov-hours.tsx` |
| 2 | The Fågeln status pill says "Klar att skicka", but 0 of 9 questions are sent and 4 contradictions are open. The Ekorren pill says "Frågor skickade", but 0 are sent. Pick consistent statuses, or set the start state to match. Header.tsx:51 and ProjectList.tsx:59 compare against the status string. | `src/projects/{fageln,ekorren}/index.ts` |
| 3 | The risk range is hard-coded as "+130 till +1 777 h", while Risker shows +40. Generate it from the risks with `fmtRange`. | `src/projects/kolven/anbud.ts:62` |
| 4 | Post hours use `fmtH` (shows 454) where it should be `fmtH1` (453,8). | `src/viewers/DeepZoomView.tsx:309`, `tabs/parts/ma-rooms.tsx:28`, `tabs/parts/ma-sym.tsx:72` |
| 5 | The sidebar wordmark blinks forever and gets caught mid-blink as "—stim". Use a static copy in the sidebar and keep the animated one on Hem. | `public/brand/estim-wordmark.svg`, `src/ui/Brand` |
| 6 | Smaller hero values (28 px stats, "1 543", "≈ 24 veckor", moment totals) go from weight 200 to 300. The 96 px total stays at 200. | `ov-shared.tsx` (`Big`), `ov-hours.tsx`, `ov-moments.tsx` |
| 7 | "Stämmer uppgifterna?" arrives scrolled to the middle. Scroll the card top into view, or make it fit 900 px. | `src/screens/Reading.tsx` |
| 8 | The Anbud "Timmar" column header sits above the text fields (Företagsnamn and so on). Render it above the first field that has hours. | `src/project/tabs/Anbud.tsx` |
| 9 | The "Det timmarna bygger på" tiles on Översikt are truncated, and the sixth wraps alone. Use a 3-column grid with a 2-line clamp. | `ov-*.tsx` |
| 10 | Counts disagree: 400 vs 401 sidor (upload vs Översikt), 82 vs 80 poster (Underlag counts options A/B), Gav krav 20/Läst 11 vs 15. | upload, Underlag, `ov-read.tsx` |
| 11 | Chip rows are cut hard at the panel edge. Add a right fade: `mask-image: linear-gradient(90deg,#000 calc(100% - 32px),transparent)`. | SourceViewer / DeepZoomView chip rows |
| 12 | The 825 beat shows the drawing only ≈416 px wide. Open drawings in Bredda by default, or have the presenter click Helskärm. | Kallpanel / demo-script |
| 13 | The expanded 6.1 row repeats the panel card and has a lone duplicate "E-63F-01-1100" chip. | `tabs/parts/mo-row.tsx` |
| 14 | The upload card (≈600 px) and the reading card (≈700 px) have different widths, which jumps between beats. | `src/screens/Upload.tsx`, `Reading.tsx` |
| 15 | The Moment mini-bars use slate/grey, not the Översikt segment colours `--seg-B/R/A`. | `Moment.tsx` (MiniBar) |
| 16 | Ekorren 2.6 Balkong "0 rum = 0 h" and 2.7 Mediacentral "0 st = 0 h" look unfinished. Hide them or mark them "Ingår ej". | `src/projects/ekorren/posts.ts` |
| 17 | Toast: add a fade-out and clear it on route change (a Kolven filename can show over Ekorren). | `src/export/download.ts` |
| 18 | Show the trash icons on Aktiva projekt only on row hover. | `src/screens/ProjectList.tsx` |
| 19 | The icon has `aria-label="Anbud"`; it should be "estim". | `public/brand/estim-icon.svg` |
| 20 | Bemanning card: about 170 px of empty space above "Jämför bemanning". | `ov-hours.tsx` |
| 21 | Smaller items: hyphenation in the Ekorren Mängdunderlag table (`hyphens: manual`), overlapping L2 rings, link styles on Frågor rows. | – |

## Copy review: findings to apply
None of the hard rules are broken. Never edit the ref quotes (`q:`, `B()`, `M()`, `PB()`).

- **Decide:** the status chip says "Mängd saknas". The rule lists "Saknas", in `src/ui/level.ts:7`, `Moment.tsx:21` and `ov-shared.tsx:54`.
- The "Satt av dig" hint uses three wordings, and one says "Bekräftad". Use "Ändrad eller godkänd av dig" in `ov-shared.tsx:52` and `level.ts:11`.
- `fmtRange` writes a range that crosses zero as "−90–150 h", which reads as negative. When `lo<0<hi` return `−90 / +150 h` (`src/lib/format.ts`). Ekorren q9 `'−30–40 h'` → `'−30 / +40 h'`.
- Tab "Vad ska göras" → "Kalkyl" (`src/app/nav.ts:12`). The heading becomes "Kalkyl per **moment**" (`ov-moments.tsx:17`).
- Inställningar: "Underlaget: …" → "Från början: …" in two places (`Installningar.tsx:51,73`). The defaults are assumptions, not tender values.
- "Timmarna skiljer från kalkylen" → "skiljer sig från" (`an-checks.tsx:47`).
- Risker help → "Timmarna ligger utöver kalkylen. Klicka på en risk för att se var den står i underlaget." (`Risker.tsx:102`).
- Remove cost wording, since the app works in hours:
  - ContextCard:19 labels → `{ kalkyl: 'I kalkylen', fraga: 'Fråga till beställaren', info: 'Info, påverkar inte timmarna', ej: 'Ingår ej' }`
  - `kr-status.tsx:10` and `ov-read.tsx:12` → "påverkar inte timmarna"
- "isär mellan dokumenten" → "isär mellan handlingarna" (`ov-before.tsx:12`, `ov-read.tsx:134`, the Ekorren reading summary).
- `ov-read.tsx:78`: "Excel" → "Excel-fil/Excel-filer".
- Kolven posts:
  - " h st." → " h/st." in 6 places.
  - Note "plan 10 152, plan 11 94, plan 09 7" → "plan 10: 152, plan 11: 94, plan 09: 7".
  - Drop the rate from the tillägg names (ombyggnad, pågående verksamhet, höjd, arbetsledning), since the rate can be edited.
- `kolven/docs.ts`: "42 kontaktskenor" → **44** (post 6.4 = 42 KS1 + 2 KS2).
- Kolven content:
  - fm4: a sentence starts with "s. 22" → "Sidan 22".
  - t4: "ni ser" → "du ser".
- Ekorren posts:
  - `basis: 'Bedömt: '` → `'Tid bedömd: '` in 24 of 25 places (not 1.5).
  - 10.1: drop "Fem procent på timmarna i moment 1–8."
- Ekorren content:
  - r8: "med ungefär en lägenhet" → "med ca 90 h".
  - t4: "bärs av oss" → "ligger i ert pris".
  - r3: start with "Gäller om …".
- Fågeln:
  - impact `'0–8 h'` → `'+0–8 h'`
  - offert section title 'Anbudsgivare' → 'Avsändare'
  - The stolplista rows are `lvl 'B'`, but the double holders aren't stated. Consider 'A'.
- Thousands separators in bundle text should be no-break spaces (U+00A0): 9 500, 1 554, 1 000/500 lux, 2 475, 2 586, 5 100, 4 500, 1 777. Leave the quoted kronor alone.
- Terms:
  - Use "Utanför totalen" consistently.
  - "Så hanteras det" (not "Så gör vi").
  - "Organisationsnummer" (not "Org.nr").
  - Pick one spelling of "Allfive/AllFive".
