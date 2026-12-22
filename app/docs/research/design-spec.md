# estim – Dashboard: design and interaction spec for the React port

**Source.** The `mcp__claude-artifacts` tools could not be loaded in this session: ToolSearch returned "No matching deferred tools found". I worked from a local copy of the same file instead. Its size matches exactly (3,088 lines, 616,599 bytes):
`/private/tmp/claude-501/s/897359175604/scratchpad/claude-0/a/00000000-0000-0000-0000-000000000000/scratchpad/artifact-files/34025e96-73d4-4a22-9c6e-410fcbeb7b2b/project/Main.dc.html`

I read every line except the two data lines, 1429 and 1627. I looked at the 1429 data through `data.json`. `format.md` is not on disk, so the markup notes below come from the markup itself.

**Assets for the port.** An older export at `/Users/ibrahimasfadai/Downloads/estim Anbud – Dashboard-project/` (its `Main.dc.html` is an older version, 2,251 lines) has an `assets/` folder. **All 104 `/_blob/<id>` files the current version uses are there, named `<id>.jpg` or `.png`.** That covers the Volt Vision logo (`a9332899182ed82301e66e5ab9f27039.png`), every page image, the thumbnail sprites and the product photos.

**Markup conventions (inferred from the file):**
- Everything sits inside `<x-dc>`. Head styles go in `<helmet>`.
- `<sc-if value="{{x}}">` shows or hides a block. `<sc-for list="{{arr}}" as="i">` repeats one. The `hint-placeholder-*` attributes are only editor previews.
- `{{binding}}` fills text, whole `style` strings and handlers (`onClick="{{fn}}"`).
- The logic is one `class Component extends DCLogic` in `<script type="text/x-dc" data-props='{"$preview":{"width":1440,"height":1200}}'>` (line 1385). `renderVals()` (1693–3083) rebuilds every value on each state change. In React this is "derive everything in render from state".

---

## 1. Design tokens

### Fonts
- **Outfit** from Google Fonts, weights 200, 300, 400, 500, 600 (line 12).
- Root (line 94): `font-family:Outfit,system-ui,sans-serif; font-size:14px; font-weight:300; color:#17162B; background:#FFF; -webkit-font-smoothing:antialiased`. The base weight is 300 (light).
- Overlay tags on page images use `font:500 10.5px/1 Inter,system-ui` (line 1921). Inter is never loaded, so this falls back to system-ui.
- `.num` and `.mono` (lines 17, 64) turn on tabular numbers (`'tnum' 1`). `.num` also sets `white-space:nowrap`.

### Colours

**Base surfaces and text**

| Role | Value |
|---|---|
| Page background, card background | `#FFFFFF` |
| Soft surface (`.soft`, `.hov:hover`, inner tiles, selected row) | `#F6F5F2` |
| Chip / secondary button / input-pill background | `#F3F2EF` |
| Button hover (`.btn:hover`, `.hovp:hover`) | `#EBEAE6` |
| Card border, sidebar right border, dividers | `#EBEAE6` |
| Calculation section header, review strip | `#FBFAF8` |
| Thin dividers | `#F0EFEC`, `#E4E3DF` (input border, bar track), `#DAD8D3` (rings) |
| Ink (main text, link) | `#17162B` |
| Primary button | `#1F1C3B`, hover `#2E2A52` |
| Muted text (labels, meta) | `#5F5E6B` |
| Arrows and chevrons ("→", "›") | `#6E6D79` |
| Faint rings and neutral dots | `#B4B4B4`, `#D4D4D8` |
| Row dividers | `rgba(0,0,0,.05)` |
| Header dividers | `rgba(0,0,0,.06)` |
| Overview row tops | `rgba(23,22,43,.07)` |

Translucent inks such as `rgba(23,22,43,.6/.45/.38/.28/.12/.10/.045)` are used for neutral bars and selected-row tints.

**Confidence levels (`LV`, lines 1725–1734).** Each entry is `[label, bg, fg, dot, hint, border]`:

| Key | Label | bg | fg | dot | border |
|---|---|---|---|---|---|
| B | Bekräftad | #EEF3EF | #4D7560 | #5E8A70 | #DDE7E0 |
| R | Räknad | #F3F6F0 | #5E7352 | #B4CBBC | #E1E8DC |
| A | Antagen | #F7F3EC | #86704F | #D6BFA0 | #EBDFCC |
| SM / SC | Saknar mängd | #F8F0ED | #A35F50 | #D39484 | #EED9D3 |
| SP | Saknar pris | same as SM | | | |
| I | Satt av dig | #EEEEF3 | #4A4870 | #4A4870 | #DCDCE6 |
| EXT | Offert från konstruktör | same as A | | | |

**Important:** `pill(bg,fg,bd)` (line 1735) **ignores its arguments**. Every "badge" renders as plain text plus a glyph: `display:inline-flex;gap:7px;height:22px;font-size:12.5px;font-weight:400;color:#5F5E6B`. Level badges have no coloured background.

**Glyph markers (`dotC`, lines 1736–1741).** These are pure CSS shapes, not icons:
- **Bekräftad:** a check mark. A 9×5 box with `border-left` and `border-bottom` `1.6px solid #5E8A70`, `rotate(-45deg) translateY(-2px)`.
- **Räknad:** the same check in `#A5B7AA`.
- **Antagen:** a half-filled circle, 9×9, `box-shadow:inset 0 0 0 1.5px #B89A70; background:linear-gradient(90deg,#B89A70 50%,transparent 50%)`.
- **Saknar / missing:** a 9×9 "×" built from two gradients, `linear-gradient(±45deg, transparent 41%, #B9705F 41% 59%, transparent 59%)`.
- **Neutral:** a 7×7 hollow ring, `inset 0 0 0 1.5px #B4B4B4`. The "Utkast" pill uses this.

**Hours segment colours.** `CC` at lines 2329 and 2338 is used in the hours hero, the "Vad ska göras" bars and the legend at line 489:
- B `#5E8A70`
- R `#B4CBBC`
- I `#4A4870`
- A `#E4D8C6`
- S `#D39484`

**Other status palettes (these differ slightly between places, so copy them as they are):**
- **Page status `SC`** (1874): link #5E8A70, info #D9DCE1, check #D6BFA0, rev #C2D3C7, scan #D39484, krav #B4CBBC.
- **Coverage `LB`** (2355): link #5E8A70, krav #B4CBBC, info #E4E3DF, check #D6BFA0, scan #D39484, rev #C2D3C7.
- **Requirement groups `KG`** (2364): link #5E8A70, mat #B4CBBC, utf #E4E3DF, ok #4A4870, nopost #D39484, miss #A35F50.
- **Thumbnail strip `STRIP`** (2579): link #9DB3A4, info rgba(23,22,43,.12), check #D6BFA0, rev #C2D3C7, scan #B9705F, krav #C9D6BF.
- **Underlag overview bars `BAR`** (2593): link rgba(23,22,43,.6), krav/rev .38, info .10, check #D6BFA0, scan #B9705F.
- **Calculation section mini-bar** (2555, 72×6 px): B rgba(23,22,43,.6), R+I .28, A #D6BFA0, S #B9705F.
- **Requirement bar `kBar`** (2469): link .72, ok .38, open .10, miss #B9705F.
- **Assumption bars** in "Innan du lämnar anbud": `#D6C3A6`.
- **Danger:** text/button `#A35F50`, icon background `#F8F0ED`. Missing-quantity input: `inset 1.5px #D39484`, bg `#FBF7F5`. Hatched row: `repeating-linear-gradient(45deg,#FAF5F3 0 6px,#FFF 6px 12px)`.
- **Search highlight `<mark>`:** `#E2F9BE` (lime).
- **Boxes over page images:** `rgba(94,125,87,.09)` with outline `1px rgba(94,125,87,.55)`. Focused: `rgba(94,125,87,.24)` with outline `2px #3F5A38`.
- **Logo:** tile `#2b2539` with radial depth `#3a3350`, the "e" in `#eeefc8`, the dot and halo in `#efc8c8`, sheen white at 12 %.

### Type scale (size / weight / letter-spacing / line-height)
- **Page H1** (147): 30 / 300 / −0.015em / 1.15.
- **Home greeting** (207): 28 / 500 / −0.02em.
- **Overview section H2:** 22 / 300 / −0.01em, with one word in 500 ("Vad estim har **läst**", "Innan du lämnar **anbud**", "Vad ska **göras**").
- **Card headings:**
  - 20/500 for "Räkna själv först" (hidden).
  - 18/500 for the reading screen and "Stämmer uppgifterna?".
  - 17/400 for "Bemanning och tidplan".
  - 16/500 for the panel title and the empty state.
  - 15/500 for small cards.
  - 14.5/500 for settings and site-visit headings.
- **Hero numbers** (weight 200, tabular):
  - 96 / −0.045em / .95 for "Beräknad arbetstid", with the unit at 32/300 top-aligned, `top:6px`.
  - 80 for the price hero (hidden).
  - 72 / −0.04em for "≈ N veckor".
  - 44 / −0.03em for "Står i underlaget".
  - 40 / −0.03em / 1 for "sidor" and "krav", with the unit at 15/300.
  - 30 for quantity tiles, 28 for legend hours, 24 for moment-row hours and assumption hours, 22 for crew alternatives.
- **Medium-weight numbers:** 26/500 ("N av M klara"), 22/500 (settings total), 21/500 (side card), 20/500 (requirement title).
- **Body:**
  - 15: drop-zone title, moment name.
  - 14.5: side nav, focal row text.
  - 14: tables, inputs.
  - 13.5: buttons and most rows.
  - 13: secondary text.
  - 12.5: meta and `.lbl` (12.5/400 #5F5E6B).
  - 12: table headers (list header is 12/500), chips.
  - 11.5: small meta.
  - 11: tags and "Esc".
- **Line-heights:** 1.35–1.6 for text blocks. Post rows use a fixed 18px.

### Spacing
- Header: `24px 28px 0`.
- Content: list `20px 28px 64px`, project main `22px 28px 64px`.
- Gaps between overview cards: 20px vertical (`max-width:1200px`), 16px in grids.
- Card padding is 24–32px horizontal and 18–28px vertical, for example covH `24px 28px 18px` and hours `28px 32px 26px`.
- Rows: list 14px 22px; post rows 14px 16px; tables 9–13px 16–18px.

### Radii
| Element | Radius |
|---|---|
| `.card` / `.glass` | 20px |
| Buttons, chips, segmented controls | 999px |
| `.in` inputs | 12px |
| Inner tiles, review strip, summary card | 14px |
| Delete dialog | 18px; panel top-left corner 18px |
| Anbud backdrop | 16px |
| Product image | 10px |
| Search rows | 10px |
| Mini "VV" tile | 9px |
| Small tags | 6–8px (krav chips 7px, mono tags 6px, product code 5px) |
| Page image, overlay boxes | 4px / 3px |
| Article | 6px |
| Thumbnails | 3px |
| Bars | 4–6px or 999px |

### Shadows
- **Page image:** `0 1px 2px rgba(16,24,40,.08), 0 8px 24px rgba(16,24,40,.10)`.
- **Anbud article:** `…, 0 14px 36px rgba(16,24,40,.10)`.
- **Excel table:** `0 1px 3px rgba(16,24,40,.12)`.
- **Sticky back button:** `0 6px 18px rgba(16,24,40,.18)`.
- **Search dialog:** `0 24px 64px rgba(16,24,40,.28)`. **Delete dialog:** `…,.22`. **Toast:** `0 12px 32px rgba(16,24,40,.28)`.
- **Box tag:** `0 1px 2px rgba(16,24,40,.15)`. **Active segmented button:** `0 1px 2px rgba(0,0,0,.06)`. **Switch knob:** `0 1px 2px rgba(0,0,0,.2)`.
- **Focus ring** (line 67): `outline:2px solid #17162B; outline-offset:2px`.

### Transitions and easings
- Sidebar width: `.15s`.
- Chevrons: `transform .15s`, rotating 0 → 90deg.
- Switch: `background .15s`, knob `left .15s`.
- Reading rows: `opacity .3s`. Reading bar: `background .2s`.
- Project sub-menu entry: `pnavIn .32s ease both`, staggered `j*45ms`, `translateX(-6px)` → 0.
- Spinner: `.8s linear infinite`.
- Logo curves: `cubic-bezier(.2,.9,.25,1)` (pop), `(.45,0,.55,1)` (in-out), `(.6,0,.85,.3)` (fall), `(.65,0,.35,1)` (sheen).

---

## 2. Layout

- **Canvas.** w1440 × h1200 (line 1385, `$preview`). `canvas.json` uses `expand:"fill"`. The root flex row is `display:flex;flex-wrap:wrap;min-height:100vh;overflow:clip` (line 95).
- **Sidebar** (`sideStyle`, line 2985):
  - `flex:0 0 256px` or `76px`, width transition `.15s`, white, `border-right:1px solid #EBEAE6`, `padding:22px 14px`, vertical flex with `gap:2px`.
  - **Top row:** the Volt Vision logo image, 112px wide, goes to Home. When collapsed it becomes a 32px "VV" tile. A 32px ghost toggle sits beside it (`PanelLeft` icon, `#5F5E6B`).
  - **Nav items** (`sideItem`, line 2259): height 40, radius 999, 14.5px, `#5F5E6B`, `padding:0 10px`. Active: `background:#1F1C3B;color:#fff`. Collapsed: centred, no padding.
  - **Then:** a divider `rgba(0,0,0,.06)` with margin `12px 10px 0`, "Senaste projekt" (13px, muted), and project rows (name 13.5, client 11.5 muted).
  - **Open project:** its sub-menu (`PNAV`, 7 items) is indented `padding-left:22px`, has `margin-top:8px` before "Inställningar", and animates in with pnavIn.
  - **Unused:** the side card (`sideCardOn:false`) and the user slot (empty).
- **Content column** (line 142): `flex:999 1 760px`.
  - **Header** (143): H1 on the left. On a project it is followed by the "Utkast" pill: 28px tall, `#F3F2EF`, 12.5px muted, ring glyph. On the right sit the "Sök" `.btn`, the panel toggle (only where the panel is allowed) and "Nytt projekt" `.btnp` (list screen only). `hSub` is always empty.
  - **Top tab bar** (168): shown **only when the sidebar is collapsed**. Pills are 34px high, 13.5/500. The active pill is `rgba(255,255,255,.78)` with an inset white shadow, which is nearly invisible on white; inactive pills are `#5F5E6B`. There are only 3 tabs here (line 2254).
- **Header titles** (`hTitle`, line 2991):
  - project → project name
  - list → "Aktiva projekt"
  - **every other screen, including Home → "Nytt projekt".** The Home screen therefore shows a 30px "Nytt projekt" header above the greeting. Decide whether to keep this.
- **Project area** (331): flex-wrap.
  - `<main>`: `flex:999 1 520px; padding:22px 28px 64px`.
  - Källpanel: `panelStyle` (line 3033).
- **Källpanel container** (`panelStyle`):
  - Size: `flex:1 1 480px; max-width:640px`. In "Bredda" (wide) mode: `flex:1 1 62%; max-width:1040px`.
  - Look: `align-self:stretch; background:rgba(255,255,255,.88); backdrop-filter:blur(22px); border-left:1px solid rgba(255,255,255,.6); border-top-left-radius:18px`.
  - Inner `#kp-col` (1129): `position:sticky;top:0;height:100vh`, vertical flex, `padding:18px 18px 0`.
  - **Top area** (`#kp-top`): `flex:1 1 auto; min-height:96px; overflow-y:auto`. Holds the context card.
  - **Splitter** (1264): 18px tall with a 44×4 grip `rgba(0,0,0,.18)`, `cursor:row-resize`. Pointer drag sets `pvH = (colBottom − y)/colHeight`, clamped to 0.25–0.85 (default 0.55). Arrow Up/Down change it by 0.05; double-click resets to 0.55. ARIA separator with `aria-valuemin/max 25/85`.
  - **Viewer:** height `pvH%`.
  - **Which tabs:** the panel only exists on the `kalk`, `m` and `fr` tabs (`inPanelTab`, line 1961), and only when `st.panel` is true. Picking any post, section, question, risk or apartment sets `panel:true`.
  - **At 1440 px** with the sidebar open, the content is about 1184 px, so main gets about 704 px and the panel about 480 px.
- **Content widths per screen:**
  - Home and upload: centred column, `max-width:560px`, `padding:12vh 24px 80px`.
  - Reading screen: sections `max-width:680px`, `padding:40px 24px 80px`.
  - Overview: `max-width:1200px`.
  - Empty project card: `max-width:720px`.
  - Anbud article: `max-width:780px`.
  - Search dialog: `min(780px,100%)`. Delete dialog: 420px. Toast: `min(560px, 100%−32px)`.
- **Grids** are listed per screen in §4.

---

## 3. Component inventory

1. **Buttons** (lines 72–77):
   - `.btn`: 40h, pill, `#F3F2EF`, 13.5/400, gap 8, padding 0 17. Hover `#EBEAE6`; disabled opacity .4.
   - `.btnp`: 40h, `#1F1C3B` with white text, hover `#2E2A52`, padding 0 18.
   - `.ib`: 36×36 circle `#F3F2EF`. Panel uses a 30×30 variant.
   - `.b`: reset (no border or background, inherits font, left-aligned).
   - Link-buttons: 13px `#5F5E6B` text, often `text-decoration:underline; text-underline-offset:3px`, sometimes with `text-decoration-color:rgba(23,22,43,.25–.3)`.
   - Danger: 38h pill `#A35F50`, white 14/500.
   - Dark small action: 34h pill `#17162B`, white 13/500.
   - Outline small action: 34h, white, `inset 0 0 0 1px rgba(0,0,0,.06)`.
2. **Inputs:** `.in` is 40h, `1px solid #E4E3DF`, radius 12, 14px. Numeric inputs are right-aligned, 96px or 84px wide, 34h. The "Sök post" input is a 36h pill `#F3F2EF` with a search icon. Selects use `.in` with `appearance:none` and a chevron-down icon placed at `right:12px`.
3. **Filter chips** (`chipS`/`tabStyle`, lines 2402, 2560): 32h pill, 13/500, gap 7. Off: `#F3F2EF` / ink. On: `#17162B` / white. The count is 11.5/500, `#5F5E6B` (off) or `#D4D4D8` (on). Used in Kravkontroll, Mängd filters and Frågor/Risker.
4. **Segmented control** (`kModeTabs`, line 2728): track `#F3F2EF`, 36h, padding 3. Items are 30h pills, 13px. Active: `#fff` with `0 1px 2px rgba(0,0,0,.06)`.
5. **Source chips:**
   - Form chips (311): 12px muted, `border:1px solid rgba(79,75,71,.22)`, pill, `padding:2px 9px`, `#F3F2EF`. Text such as "AF s. 7" or "Bedömt ur AF". The `title` holds the full source.
   - Panel ref chips (1967): 30h, radius 8, 12.5/500, file icon. Off `#F3F2EF`, on `#17162B` with white text.
   - "Kravet" / "Antalet" chips (1163): 24h pill `#F3F2EF`, 12px.
   - Post-number chips (1002, 849): radius 6, `#F3F2EF` with `inset 1px rgba(0,0,0,.07)`, 12.5px.
   - Krav "Finns i" chips: radius 7.
   - Ref links: underlined text.
6. **Status markers:** the glyphs in §1 plus text. **Status pill:** `pill()`, i.e. glyph + 12.5px muted text, no background.
7. **Bars:**
   - **Segment bars:** flex rows of spans with `flex:N 1 0`. Coverage: height 8, gap 3, radius 4. Hours hero: height 10, gap 4, radius 6. Moment rows: height 18, gap 3, radius 5, width scaled to the largest section.
   - **Mini 4-segment bar:** 72×6, radius 999, gap 1, track `rgba(0,0,0,.05)`.
   - **Progress bars:** 3–4px tall, track `rgba(0,0,0,.06)` or `#E4E3DF`, fill ink.
   - **Reading bar:** a linear-gradient hard stop at `prog%`.
8. **Tables:** built from CSS grid rows, not `<table>`. Header row 12px `#5F5E6B` with bottom border `rgba(0,0,0,.06)`. Rows have bottom border `rgba(0,0,0,.05)` and `.hov` hover `#F6F5F2`. Wrappers use `overflow-x:auto` with a `min-width` (560–900).
9. **Cards:**
   - `.card` / `.glass`: white, `1px #EBEAE6`, radius 20. The two classes are identical.
   - `.card.soft`: `#F6F5F2`, border the same colour. Used for Bemanning, Grundmängder and "Vad ska göras".
10. **Tabs:** sidebar sub-menu (primary navigation), top tab bar (collapsed sidebar only) and chip tabs (item 3).
11. **Stepper** "montörer" (410): white pill, padding 3, 36×36 "−" and "+" buttons (17px muted) around a 14.5px value. Range 1–80, default 8.
12. **Toast** (1376): fixed `bottom:24px`, centred, `z-index:60`, `#17162B`, white 13.5/1.5, radius 14, `padding:12px 14px 12px 18px`, close × in `#D4D4D8`. **No auto-dismiss.**
13. **Delete confirm** (1363): backdrop `rgba(23,22,43,.28)` + `backdrop-filter:blur(4px)`, z 70. The 420px card has radius 18 and padding 26. A 36px circle icon (`#F8F0ED` / `#A35F50`, trash) sits above the heading at 17/500. Buttons: "Avbryt" (`.btn`) and "Ta bort projekt" (danger). Clicking outside cancels.
14. **Drop zone** (208/226): a `label.glass` with a hidden `<input type=file multiple>`, padding 34px 24px, centred column with gap 8. Upload icon 24px, title 15px ink, sub 13px muted. Handles onDragOver/onDrop. **There is no drag-hover state.**
15. **Reading row** (268): grid `20px 1fr 22px`, gap 14, padding 11px 0. Doc/drawing/list icon in 18px muted. Name 14px (500 while active). Sub 12.5px muted. While active: a 2px progress line. Status column:
    - ok: 20px circle `#EEF3EF` with a `#4D7560` check
    - warn: half-filled circle glyph
    - active: 14px spinner (ring `inset 1.6px rgba(23,22,43,.12)`, top border `1.6px #17162B`)
    - waiting: 6px dot `rgba(23,22,43,.18)`
    - Waiting rows are at opacity .55.
16. **Page viewer** (Underlag 693, panel 1279):
    - Page wrapper `pageStyle` (1948): `position:relative; margin:0 auto; background:#fff; radius 4`, page shadow, `width: Z*100%`, `aspect-ratio: 1/doc.ar`. `ar` is height/width: about 1.415 for A4 portrait, 0.707 for A3 drawings.
    - The `<img>` is absolutely positioned to fill.
    - Overlay boxes are absolutely positioned buttons using **percent rects** `left/top/width/height`. Each has a tag pill hanging to the left (`right:100%; margin-right:5px`, `padding:3px 5px`, radius 4). Tag colours: focused `#17162B`/white, others white/ink. Tag text is the post number, "F1", "R3", "Träff", "!" or an apartment or pole id.
    - Scroll padding leaves 44px (Underlag) or 40px (panel) on the left for the tags.
    - Scroll backgrounds: Underlag `rgba(0,0,0,.025)`. Panel and Anbud use a dot grid: `rgba(0,0,0,.05)` + `radial-gradient(#DCDCE2 1px,transparent 1px)` at 14px.
    - **Zoom:** Underlag defaults to 1.5 for drawings and 1 otherwise (clamped 0.5–4). The panel defaults to 2.4 (drawings) or 1.35 (others), and 1.8 / 1.05 when wide (clamped 0.6–4). Each step is ×1.25. The label reads like "135 %".
    - **Auto-scroll** (1408–1425): 60 ms after state changes, the first `[data-focus=true]` element (or else the first box) is scrolled to `top−90, left−60`.
    - **Pulse:** hovering the active reference card adds `.kp-pulse`, and the boxes animate `kpPulse` 1.1s (box-shadow ring `rgba(94,125,87,.55)` → 6px transparent). With reduced motion it becomes an outline `#5E8A70`.
    - **Excel docs** render as a white table instead (`obj` columns: Objekt, Typ, Nr, m², Adress, Plan; `tid` columns: Objekt, Etapp, Adress, Utflytt, Återflytt). Highlighted rows get `rgba(23,22,43,.045)` with `inset 2px 0 0 #17162B`.
17. **Thumbnail sprite** (2581): each document's sprite is one image of 45×64 px tiles in a row. A thumbnail is 45×64 with `background-size:(pages*45)px 64px; background-position:-(p−1)*45px 0`, radius 3, ring `0 0 0 1px rgba(0,0,0,.07)`. Below it: a 3px status strip and an 11px page number. Active wrap: `#F3F2EF` with `inset 1.5px #17162B`, radius 8. The sprite CSS classes are `.sp-<docId>` (84–91).
18. **Search modal** (1308): z 60, backdrop `rgba(24,24,27,.34)`, `padding-top:9vh`, max-height 80vh. Input row: 18px icon, 16px input, "Esc" keycap (11px, 1px border, radius 6). Results area padding `6px 8px 12px`. Footer 12px muted with the legend dots.
19. **Hint text** (`.lbl`): 12.5px muted section labels.
20. **Switch** (1098, `priceTog`): 38×22 track (`#17162B` or `rgba(0,0,0,.16)`) with a 16px white knob.
21. **Sticky "Tillbaka till …" button** (671): `position:sticky; top:12px`, 40h dark pill `#17162B`, white 14/500, arrow-left icon, shadow.
22. **Info toggle (i)** (926, 474): 14px circle-info icon in `#6E6D79` that expands the definition text below.

---

## 4. Screen by screen

### Home (`screen:'home'`, 204–220, `home` at 2971)
- **Greeting row** (H1, 28/500, gap 10): the 30×30 animated SVG logo, then `home.greeting`, chosen by hour: before 10 "God morgon", before 17 "God eftermiddag", otherwise "God kväll".
- **Drop zone** with `margin-top:36px`. A drop or file pick calls `loadFiles(names)` and then sets `screen:'upload'`. It does **not** start reading.
- **Bottom row** (`margin-top:40px`, space-between):
  - "Fortsätt där du var" (13 muted), then a button with `{name} · {N att komplettera | Komplett} →` (14 ink). It opens the project at Översikt. It is hidden when the current project's dataset is `'none'`.
  - On the right, the link "Aktiva projekt" (underlined), which goes to the list.
- N is `kpOpenN`, the count of open completion items. For Baggen this counts missing quantities, missing documents, assumptions, differences and scanned pages.

### Anbudslista (`isList`, 179–201)
- A card table with grid `minmax(170px,2fr) minmax(120px,1.2fr) 76px 170px 116px 116px 32px`, gap 20.
  - Header padding `11px 22px`, 12/500.
  - Rows padding `14px 22px` with hover.
- **Columns:**
  - Projekt: name 14/500, address 12.5 muted.
  - Kund.
  - Status: always ring + "Utkast".
  - Komplettera: glyph + `kpN`. The glyph is red × when N > 0, a green check when complete, a grey ring for "Ej öppnat".
  - Beräknat: `{sum} kr`, right-aligned. **Kronor shows here even though it is hidden everywhere else.**
  - Sista anbudsdag.
  - Trash `.ib` 32px.
- Clicking a row runs `switchTo(i)`. Trash sets `delAsk:i`, which opens the confirm dialog. Deleting shows the toast "{name} är borttaget."
- Empty state: "Inga aktiva projekt. Starta ett nytt projekt".

### Nytt anbud / upload (`isUpload`, 223–250)
- Drop zone, then (once files exist) a section `glass`, padding `22px 26px 24px`:
  - Count ("8 filer").
  - File rows: min-height 44, bottom border. Scanned files get a × glyph. Name 13.5 ellipsis. Type 13 muted, for example "PDF · 33 sidor", "Ritning · 1 sida", "Excel · …". A 28px remove ×.
  - After 5 files: "{n} filer till" / "Visa färre".
  - `.btnp` "Läs underlaget" (`margin-top:22px`). It sets `screen:'proc', prog:0` and starts a 110 ms interval.
- `loadFiles` (2129):
  - Matches names against the known file lists (`ak()` normalisation; compares the first 16 characters, then 10).
  - Rewrites the rows' descriptive notes.
  - Computes `upSet` (`kar`, `bag` or `other`), `upDs` (`none` when any known file is missing) and `upMissing`.
  - After 650 ms it fills `up`/`upSrc` from `FILL`.

### Läser / reading (`isProc`, 253–327; logic `pr2` 2923, `NUS` 2910)
- **Card 1** (`glass`, max 680, padding `28px 32px 22px`, `aria-live=polite`):
  - Head 18/500 with `{prog} %` on the right.
  - A 3px progress bar.
  - Unpack line: spinner then check (`#4D7560`), with "Packade upp zip-filen · N filer" or "N filer i uppladdningen".
  - Per-file rows (§3 item 15).
  - Tail steps, rows of min-height 30: check / spinner / dot glyph, label 13.5 and a detail.
  - When done: the summary box (radius 14, `rgba(255,255,255,.75)`, `inset 1px rgba(0,0,0,.05)`). A 30px icon circle: green `#EEF3EF`/`#4D7560` check, or sand `#F7F3EC`/`#86704F` "!". Title 15/500, text 13 muted, optional "Saknas: …".
- **Card 2** "Stämmer uppgifterna?" (shown once `prog>=100`, padding `30px 32px 26px`):
  - Four labelled inputs (`NUF`): Projektnamn, Beställare, Adress, Sista anbudsdag. The label row has the label on the left (13 muted) and the source chip on the right.
  - A chip text is the short source ("AF s. 7"), "Bedömt ur AF", or "Ändrat av dig" after the user edits. Clicking a chip creates the project and opens Underlag at that page.
  - "Er roll" select (`ROLLS`: Underentreprenör el, Direkt mot beställaren, Totalentreprenör, Generalentreprenör) with its own chip.
  - "Kontaktperson": collapsed to a "Lägg till" link until clicked.
  - If nothing was found, a half-circle note: "Projektuppgifterna hittades inte i filerna. Fyll i dem här."
  - `.btnp` "Öppna kalkylen" calls `openNewProj()`. That appends `{ds:upDs||'none', name, addr||'[ADRESS]', kund||'[KUND]', date:fmtD||'[DATUM]', …}` and then `switchTo(last)`.

### Projekt: Översikt (`tabOv`, 341–560)
- **"Vad estim har läst"** (`card`, padding `24px 28px 18px`): a 2-column auto-fit grid (min 300px, gap `22px 44px`).
  - **Left:** `{allPages} sidor` at 40/200 with a "Sida för sida →" link, the detail line ("{pdfPages} PDF-sidor i N dokument och 2 Excel-filer. Varje sida har en status."), an 8px segment bar, and rows with a dot, a 14.5 count and a label. The labels come from `LB` (2355): "gav poster i kalkylen", "med krav och villkor", "lästa, inget för el", "att kontrollera", "skannade, behöver granskas", "granskade av dig". Every row opens Underlag "Allt underlag".
  - **Right:** `{N} krav` with "Krav för krav →", the sub "i el-beskrivningen. Varje krav har en status.", a bar, and rows from `KG`, each opening Kravkontroll with a filter.
  - **Gaps** below a top border: "!" ring rows (16px circle, `inset 1.4px #D39484`, "!" in `#A35F50`):
    - "{n} handlingar saknas i underlaget" with the first two titles, then " · +3".
    - "{n} uppgifter går isär mellan dokumenten".
- **Hours card and Bemanning** in an auto-fit grid (min 380, gap 16, stretch).
  - **Hours card:**
    - "Beräknad arbetstid": 96px number.
    - Sub line: "{h/lgh} h per lgh · {n} poster".
    - Right side: "Står i underlaget" at 44px, sub "av X h är bekräftat eller räknat ur ritning".
    - "Varifrån timmarna kommer": a 10px bar and legend tiles (auto-fit min 118). Each tile has a dot + label, hours at 28/200 and a sub. Labels: Bekräftad / Räknad / Satt av dig / Antagen / Saknas, with subs "Står i underlaget", "Ur ritning eller lista", "Bekräftad eller ändrad av dig", "Inte i underlaget, kan ändras", "Prissatt med schablon".
    - Review strip (`#F6F5F2`, radius 14): "Granskat av dig · n av 9 moment", a 4px bar, and "Fortsätt med moment k →" or "Alla moment granskade" in green.
    - Flag link: "+ N poster utanför kalkylen, ≈ X h enligt schablon →".
  - **Bemanning** (`card soft`, **Baggen only**: `tidOn:!isK`): the −/+ stepper and the sub "40 h per montör och vecka, etapper och väntetider ej inräknade".
    - "≈ {veck}" at 72px + "veckor", where `veck = round(hoursIn/(mont*40))`.
    - "Jämför bemanning": three tiles for mont−2, mont and mont+2. Tile: radius 14, padding 11px 14px, bg `#ECEBE7`. The selected tile is white with `inset 1.5px #17162B`.
- **"Innan du lämnar anbud"** (Baggen only) next to **"Grundmängder"** / "Mängder i projektet" (`card soft`).
  - Assumption rows: grid `30px 1fr 90px auto 16px`, padding 15px 6px, top border.
    - A 28px numbered ring.
    - Title 14.5 and sub 12.5.
    - A 4px bar `#D6C3A6`.
    - Hours 24/200 with "N % av totalen".
    - "›".
  - The rows are "X sovrum, Y badrum och Z WC är antagna" plus the two largest assumed posts, followed by the flag row.
  - Quantity tiles: auto-fit min 190. Label 14 with the number at 30/200, then a glyph + source line. Below that, "Övriga mängder" with "{69} poster i kalkylen →" and inline dot + count + label links (`OVA`).
- **"Vad ska göras"** (`card soft`):
  - Sub "Klicka på ett moment för att granska posterna. n av 9 granskade."
  - Legend at line 489.
  - Nine rows, grid `26px minmax(180px,280px) 1fr 80px 96px 14px`, min-height 62.
    - Number, or a black 20px check circle once reviewed.
    - Name 15/400 with meta ("N poster", red "N utanför kalkylen", "störst: …, X h").
    - Segment bar.
    - "X h/lgh" (sections 1–4 only).
    - Hours 24/200.
    - "›".
  - Clicking a row opens the Moment tab with that section open and selected in the panel.
- **"Ingår och ingår inte"** (Baggen only, `glass`): two columns (auto-fit min 340).
  - "Ingår i el" rows: text plus "El-beskrivning s. N" and, on the right, "Post 9.1 →", "N poster →" or "Ingen post i kalkylen" (in `#86704F`).
  - "Ingår inte, eller behålls".
- **Hidden blocks** (all false): `heroBlind`, `heroKr`, `cmpView.show`, `showExtra` ("Att göra", "Inläst").

### Projekt: Moment / Kalkyl (`tabKalk`, 563–642)
- **Toolbar:**
  - "{label} · N poster" + "Visa alla" when `nrSet` filters the list.
  - The "Sök post" pill input (150px).
  - **Per moment / Per rum** segmented control (Baggen only).
  - `.btn` 36h "Fäll ut alla" / "Fäll ihop alla".
- **Legend card** (578): 4 columns plus an auto column.
  - Bekräftad: "Antal står i underlaget".
  - Räknad: "Ur ritning eller lägenhetslista".
  - Antagen: "Antagen av estim".
  - Saknar mängd: "Fyll i mängden".
  - Separated by a left border: "Tid per enhet" / "estims schablon".
- **Per moment table:**
  - `GRID` = `48px minmax(260px,1fr) 120px 96px 150px`, gap 12, min-width 720.
  - Header: Nr, Post och källa, Mängd, Timmar, Säkerhet. Á-pris and Summa are hidden (`display:none`).
  - **Section header** (padding 12px 16px, bg `#FBFAF8`; when selected `#F6F5F2` with `inset 3px #17162B`): rotating chevron, mono number 12.5/500, name 13.5/500 spanning 2 columns, meta "N poster" (or "x av N poster" while filtering), a black "✓ Granskat" pill (20h, 11.5) and the 72×6 mini bar; hours 13.5/500.
  - Clicking a header toggles the section and selects it in the panel. Default open: `{'2':true}` for Baggen, `{'3':true}` for Karolinagården. While filtering, sections with hits open automatically and empty ones are hidden.
  - **Post row** (padding 14px 16px, align start): left 3px status stripe (`inset 3px 0 0 <LV dot colour>`). The selected row is `#F6F5F2` with an ink stripe. Schablon rows are hatched.
    - Nr (13 muted).
    - Name (13.5/18px).
    - Formula line 12.5 ink, for example "82 lgh × 7,16 h = 587,1 h", plus " · Ingår: kabel, rör, dosa, uttag och montage".
    - Source line: 12px file icon + "El s. 12 · Plan 5", or "Ingen källa kopplad".
    - Mängd: qty + unit. Timmar. Säkerhet: glyph + label.
    - Clicking a row runs `pick('p',nr)`, which opens the panel.
  - **Per section footer** (bg `#FBFAF8`, right-aligned): a pill button (white, `inset 1px #DAD8D3`, 40h) with a 20px ring that gets a check. Text "Markera moment k som granskat" / "Du har gått igenom posterna och källorna". Once reviewed: "Granskat av dig 6 dec kl 14.05" / "Klicka för att ångra". It is saved to localStorage.
  - An extra section "Utanför kalkylen: saknar mängd eller väntar på offert" (Baggen, `OUTON`) holds the SC/SP/EXT posts, with meta "Räknas inte in i totalen · …".
  - Empty state: "Inga poster matchar filtret."
- **Per rum** (586–610): grid `24px 1fr 90px 120px 120px` with columns Rum, Antal, Tid per rum, Timmar.
  - Room rows have bg `rgba(23,22,43,.022)` and expand into a sub-table (`44px 1fr 90px 100px 110px 120px`: Nr, Ingår per rum, Antal, Tid per st, Tid per rum, Säkerhet). Footer: calculation "N × X h = Y h" and source text.
  - A rest row "Fastighet, servis, provisorier och dokumentation", then "Totalt".

### Projekt: Underlag (`tabDoc`, 670–768)
- **Sticky "Tillbaka till {view}"** appears when you arrived from another tab. `saveBack` (1886) stores the tab, panel, filters and scroll Y; `goBack` restores them and re-scrolls at 30, 180 and 420 ms. The back state is cleared when switching to any other tab or screen (rule at 1702).
- One `glass` section: a left column `flex:999 1 520px` and an aside `flex:1 1 260px` with a left border.
- **Toolbar:** a document select (38h, 14/500, max-w 440). The first option is "Allt underlag · 8 filer"; the rest read "{name} · N sidor" or "· lista". In single-document mode: prev/next `.ib`, "Sida p av N" (min-w 88), zoom −, "100 %", zoom +.
- **"Allt underlag" table:** grid `1fr 120px 150px minmax(150px,.8fr)`, columns Dokument, Sidor, Medräknat, Inte medräknat.
  - Name 14 with kind 12.5.
  - Pages text plus a 96×4 bar.
  - "N poster" / "X h".
  - Notes: glyph + "N sidor inget för el" and so on, or "Allt medräknat".
  - Then "Saknas i underlaget" with its count. Rows: × glyph, title 14, sub 12.5. On the right: "Påverkar N poster · X h →" with the numbers listed, which applies `nrSet` on the Moment tab.
  - Aside: "8 filer · 81 sidor + 2 listor", "N av 69 poster är kopplade till underlaget", and total rows (Gav poster, Gav krav, Inget för el, Skannad svårläst, Handlingar som saknas).
- **Single document:**
  - Thumbnail strip (only for multi-page documents).
  - Viewer with `max-height:76vh`.
  - Legend line "Den här sidan: Gav poster · 3 poster, 1 fråga".
  - **Aside:**
    - Page summary 14/500.
    - Status line (glyph + text from `stText` at 1942, for example "Gav poster · 3 saker i kalkylen", "Skannad, svårläst · tolkad ur bilden").
    - Items: tag (34px wide) + name. Clicking one sets `uhl`, which focuses the box. Shows 6 items, then "Visa N till".
    - For check/scan pages: `.btnp` "Markera som granskad" and `.btn` "Lägg till post från sidan". The latter only switches to the Moment tab.
    - When reviewed: "Ångra granskning".
    - "Nästa sida att granska →".
- Clicking a box in the Underlag viewer only sets `uhl` (highlight). Clicking one in the panel picks that item.

### Projekt: Kravkontroll (`tabKrav`, 817–867)
- **Header card:**
  - "{N} ska-krav i el-beskrivningen" (20/500) + "{n} kopplade".
  - Baggen only: a × glyph with "Inte genomgångna: Administrativa föreskrifter, Rambeskrivning bygg och VVS".
  - A 4px bar.
- **Filter chips:**
  - Utan post i kalkylen (default `kflt:'open'`)
  - Påverkar materialval
  - Kopplade
  - Kontrollerade av dig
  - Alla
- **List card.** Each requirement (padding 14px 20px):
  - A page link "El s. 12" (underlined) and "Kan påverka priset". The status sits on the right, except on the "open" filter.
  - Text 14/1.55, clickable. It opens Underlag with the paragraph rectangle highlighted as "Träff".
  - "Finns i" chips (posts, Fråga n, Risk n).
  - "Påverkar N poster · X h" with post chips (up to 10, then "+N").
  - Open items get `.btn` 32h buttons: "✓ Täcks av priset" (green check) and "× Saknas i kalkylen" (red ×). Marked items get "Ångra".
- 20 requirements show first, then "Visa N till".
- Empty state: "Inga krav i den här listan."
- Requirements are **derived at runtime** from `DATA.lines.el` by regex (1592–1620) for Baggen, and from `DATA.krav` for Karolinagården.

### Projekt: Mängdunderlag (`tabM`, 916–981)
- **Baggen:**
  - Lead: "63 av 82 lägenheter är antagna eftersom A-ritningarna saknas…" (computed).
  - **Mängder** table, grid `minmax(150px,1.2fr) 56px minmax(170px,1.4fr) minmax(130px,1.1fr) 90px`, columns Mängd, Antal, Underlag, Påverkar, Per styck.
    - Label + (i) toggle, plus a sand exception pill (22h, `#F7F3EC`, `inset 1px #EBDFCC`, `#735E40`), for example "Lgh 1702: 2 kök".
    - Source text + a 72×6 bar (green drawn / sand assumed).
    - "N poster · X h" (underlined) applies `nrSet`.
    - "≈ X h".
    - Legend: "Räknat ur ritning eller lista" / "Antaget".
  - **Avstämning** lines: dot + text + underlined source.
  - **Lägenhetstyper** histogram: 52px columns, a 22×44 bar area, bars `rgba(23,22,43,.55)` with radius `4px 4px 0 0`.
- **Karolinagården:** tiles (auto-fit min 150): label, value 22/500, note, and "Används i 2.1, …". Plus the note "Ingen situationsplan. Placering och avstånd är antagna."
- **Apartment list:**
  - Note "32 av 82 utan ritning".
  - Chips: Alla / Ritning / Samma som plan 5 / Antagen. Karolinagården: Alla / Dubbla hållare / Enkla hållare.
  - Grid with 12 columns (`120px 56px 40px 60px 44px 54px 54px 36px 50px 32px 1fr 150px`, min-width 900): Adress, Lgh, Plan, Rum, m², Sovrum, Brandv., Kök, Badrum, WC, Typkod, Källa.
  - Rows from a drawing open Underlag at that drawing. Others pick the apartment in the panel.

### Projekt: Frågor och risker (`tabFr`, 984–1009)
This tab is not in any menu. It is reached through krav chips, search hits, or the panel's related items.
- Chips "Frågor 10" / "Risker 13", plus the deadline text on the right ("Sista dag för frågor 19 nov 2025 (AFB.35)").
- **Question card** (padding 16px 20px; selected: `rgba(23,22,43,.045)` + `inset 2px #17162B`):
  - "Fråga n" tag and text 14.5/500 (clickable, opens the panel).
  - `.btn` 32h "Markera som skickad" / "Ångra skickad", with a green check + "Skickad" when sent.
  - Why-text 13.5 muted.
  - "Påverkar X h" + post chips | divider | ref links.
- **Risks** are sorted H, M, L with the tags "Hög" (×), "Medel" (half circle), "Låg" (ring). The action reads "Påverkar X h", otherwise the handling text ("Ingen post i kalkylen").

### Projekt: Anbud (`tabAnb`, 1012–1091)
Effectively unreachable: `PR=false` (line 1717) always renders the "unpriced" box.
- **Unpriced box:** "Lägg på era priser innan anbudet kan skapas." with the button "Lägg på era priser". The button sets `priced:true` and goes to Inställningar, but has no visible effect.
- **The document**, if it were ever shown:
  - Backdrop: dot-grid, radius 16.
  - Article: 780px, padding `48px 52px 52px`, 13.5/1.6, text colour `#27272A`.
  - Logo at 150px. "ANBUD {name}". "Datum [DATUM]".
  - Title 26/500.
  - 2-column meta grid.
  - A sum band with top and bottom borders `rgba(0,0,0,.12)`.
  - Sections "1 · Prisspecifikation" through "8 · Underlag".
  - Signature: "För Volt Vision", "[NAMN], [TITEL]", "[TELEFON] [E-POST] Org.nr [ORG.NR], F-skatt".
  - Sticky aside: "Internt" ("Följer inte med i anbudet") and the "Kontroll" checklist, ending with "Export till PDF och Word kommer snart."

### Projekt: Inställningar (`tabSet`, 1094–1123)
- Total card: "Timmar totalt" + "5 760 h".
- Switch row "Lägg på era priser" with "Av" / "På". Toggling it changes nothing visible, because `PR` is a constant.
- **Groups** (14.5/500 headings). Rows: label 14 (flex 240) with a 96px number input and a unit.
  - "Projektering via konstruktör": Offert från konstruktör, kr.
  - "Typrecept där underlaget saknar antal": Bänkuttag per kök; Vägguttag per vardagsrum / per sovrum eller halvrum / per hall.
  - "Produktion": Serieeffekt i lägenheterna, %.
  - "Antal där underlaget säger emot sig självt": Antal lokaler.
  - "Priser och påslag" is hidden.
- "Lärt av Volt": "Inga regler än." Learning is disabled (`canLearn:false`).
- Each input writes to `set`, and every number recalculates live.

### Hidden tabs
- **Komplettera** (`tabKomp`, 771–815), reachable only through Karolinagården "Saknas" rows:
  - Header "N av M klara" with a bar.
  - Group cards with status badges: Mängder som saknas, Handlingar som saknas, Antagna mängder, Avvikelser i underlaget, Sidor att granska, Krav.
  - Items have a 24px done/open ring, an optional number tag, title and sub. Factor inputs read like "83 kök × [3] per kök = 249 st". Also "Underlaget: …" / "Saknas: …", and buttons: Använd N, Godkänn antagande, Öppna, Ladda upp / Byt fil, Förbehåll i anbudet, Granskad, Visa krav, Ångra.
- **Platsbesök** (`tabSite`, 870–913):
  - Banner + "Visa kravet →".
  - Form "Ny iakttagelse": "Vad såg du?", kind chips, Post, "Pris eller avdrag, kr", "Foto och röst kommer", "Spara iakttagelse".
  - List "Iakttagelser" with "Ta bort".
- **Material** (`tabMat`): unreachable.

### Källpanel (1127–1301)
- **Header:** "Källa i underlaget" (`.lbl`), then:
  - `.btnp` 30h "Öppna i Underlag" (when a page is shown)
  - `.btn` "Bredda" / "Smalare" (resets zoom)
  - close ×
- **Nothing selected:** a card with a file icon and "Välj en post, fråga eller rad".
- **Context card:**
  - Kind (glyph + "Post 2.7" / "Fråga 3" / "Risk" / "Flagga" / "Avsnitt 2" / "Lägenhet" / "Stolpe") plus the level badge for posts.
  - Title 16/500. Note 13 muted.
- **For a post:**
  - A grid `62px 1fr`:
    - "Kravet": ref chips, or "Ingen sida kopplad".
    - "Antalet": a level dot + source text ("Står i underlaget", "Räknat ur lista eller ritning", "Antaget av estim", "Satt av dig", …), the basis, ref chips, and for A-level posts `.btnp` "Bekräfta 249 st" + "eller ändra mängden nedan".
  - Then "Mängd": a 100px input (commits on Enter or blur, Esc cancels; `DRo` at 1707) with a unit tag.
  - "Räknas som …" and "Ingår: …".
  - For SC posts: "estim antar 60 st (…)" + "Använd 60", and the blocks "Ur underlaget" (facts with "El s. 12 →") and "Saknas".
  - "Ändrad av dig · Återställ".
  - Time table (radius 12, inset border): "Tid | Per st | × 249 st" / "Tid (estims schablon) | 0,95 h | 237,4 h".
  - For EXT posts: a box with `konTxt`.
- **For a section:** stats (Poster, Timmar), a 6px bar, "N bekräftade eller räknade, N antagna, N saknas." and a "Referenser i underlaget" card with "{n} sidor". Each ref card shows document + page tag, "N poster" and the page summary. The active card is `rgba(94,125,87,.08)` with `inset 3px #5E8A70`, page tag `#5E8A70` white. Hovering the active card pulses the boxes.
- **Below the context card:**
  - Product card (`prodMap`): 96px image (or a package icon), code tag (mono 11/500), "Armaturspecifikation", name 14/500, place and spec 12px, footer "Visa i specen →". The kronor part is hidden.
  - Ref chips (non-section items).
  - "Ingen sida i underlaget är kopplad hit." when there are none.
  - "Mer från samma sida": tag + title.
  - "Frågor och risker som rör posten": kind 11/500 coloured `#86704F` (FRÅGA) or `#A35F50` (RISK).
- **Viewer card:**
  - Header: document name 13/500 and the nav label ("Referens 2 av 4 · Sida 12 av 33", otherwise the page label).
  - Prev/next step between references when there are several, otherwise between pages.
  - Zoom −/label/+, then an "open full" icon.
  - Optional note row for scanned or check pages.
  - Scroll area and page.
  - Footer: page summary in 12px ellipsis.

### Sök modal (1308–1362, 2788–2812)
- Opened with the "Sök" button. Esc closes. Enter opens the first line hit.
- **Empty** (query under 2 characters): "Prova" + suggestion chips (30h, white, inset border). Baggen: laddplats, brandvarnare, håltagning, lokaler, garanti, golvvärme, tvättstuga, Ellevio, kabel. Karolinagården: laddbox, kabel, jordfelsbrytare, stolp, moms, bidrag, Witty, LLM.
- **Results:**
  - Summary box (`#F3F2EF`, radius 10): `"q" finns på N sidor i underlaget. X av dem är kopplade till kalkylen. Y sidor saknar koppling.` or "Inga träffar. Prova ett annat ord." / "Ingen träff i underlagets text."
  - "Poster i kalkylen": up to 6. Mono number tag, name, level badge, hours.
  - "I underlaget · N träffar, visar 40": grid `92px 1fr auto`. Document tag "El s. 12", a ±70/110-character excerpt with `<mark>`, and "I kalkylen" / "Ingen koppling".
  - "Frågor och risker": up to 5.
- Clicking a line hit opens Underlag with the line highlighted (`hit`, tag "Träff").
- Footer: "Klicka på en träff för att öppna sidan med raden markerad." and a legend: green "Finns i kalkylen", sand "Ingen koppling".

---

## 5. State model

**Initial state** (1393–1405):
- `screen:'home'` (home / list / upload / proc / project), `tab:'ov'`, `cur:0`.
- `projects:[{ds:'bag', name:'Baggen 7 & 22', addr, kund:'MCK Fastighets AB', kontakt:'Elise Granqvist', date:'1 dec 2025', roll:'Underentreprenör el', filesTxt:'8 filer, 83 sidor'}]`.
- Calculation view: `filter:'all'`, `q:''`, `open:{'2':true}`.
- Panel and viewer: `ctx:null` (`{k:'p'|'q'|'r'|'f'|'s'|'a'|'h', id}`), `src:null` (`{d,p}`), `zoom:null`, `panel:false`.
- Underlag: `uAll:true`, `doc:'el'`, `unit:11`, `uhl`, `uzoom`, `rev:{}` (page reviews), `momRev:revLoad('bag')`, `onlyOpen`, `repOpen`.
- `ov:{}`: quantity overrides per post number.
- `set:{tim:800, rab:30, pas:15, eta:5, ofo:5, bank:3, vard:4, sovr:3, hall:1, kokArm:1, wcF:1, trappF:1, tvatt:2, garP:2.5, lok:9, serie:0}`.
- Upload and reading: `files[]` (rows `[name, note, kind, icon, flag, docId]`), `up{}`, `upSrc{k:[srcText, 'ok'|'warn'|'inf'|'user']}`, `upSet`, `upHave`, `upDs`, `upMissing`, `upReading`, `upFilled`, `prog`.
- Others: `aflt:'all'`, `fr:'q'`, `sent{}`, `exp`, `stepOk{}`, `sOpen`, `sq`, `hit`, `exported`, `sideMin:false`, `vv{tot:'7700000', h:'5000', mat:'3500000'}`, `vvSec`, `cmpOpen`, `kflt:'open'`, `kmark{}`, `learn{}`, `toast:''`, `delAsk`, `kMore`, `kView:'sec'`, `back`, `priced:false`, `my{}`, `cmp`, `reveal`.
- `obs:[Daniel's site-visit note]`, `od{text, post, kind:'opt', price}`, `bags{}`.

**Added later:** `dr` (input drafts), `pvH`, `pvHov`, `pWide`, `mont`, `ppOpen`, `roomOpen`, `mInfo`, `att`, `nrSet`/`nrSetLabel`/`nrSetLvl`, `flagMore`, `uvMore`, `filesMore`, `kontaktOpen`, and `set.ft` (factor edited by the user).

**Per-project bags.** `PK` (2077) lists the keys saved per project. `switchTo(i)` (2083) saves the current keys plus a summary into `bags[cur]`, then loads `bags[i]` or `initFor(ds)`. `delProj` re-indexes the bags.

**localStorage.** Key `estim-granskning-v1` holds `{bag:{secNr:ISOdate}, kar:{…}}` (1386–1389). Only moment review is saved this way.

**Dataset switch:**
- `proj.ds` is `bag`, `kar` or `none`. `D = ds==='kar' ? buildKar() : build()` (1697), and `isK = D.key==='kar'`. A `none` project still builds Baggen in the background and renders the empty card.
- `pickSet` (2128) normalises names with `ak()` (NFD, strips diacritics, lowercase, drops the extension and non-alphanumerics), then:
  - `/karolina|offertnr198|witty|polebox/` → `kar`
  - `/baggen|rambeskrivning|administrativa|armatur|tidsplan|lagenheteroch|specifikationlagenheter/` → `bag`
  - anything else → `other`
- A file matches a known file if the uploaded name contains the first 16 (or else 10) normalised characters of a known file name. A matching zip marks every known file as present.
- `ds = upSet` only when nothing is missing. Otherwise it is `none`, with a note listing the missing files.

**Hard-coded per-dataset branches** (line, what):
1. 1395 initial project (Baggen only); 1398 `revLoad('bag')`.
2. 1621 `KONSTR {h:150, kr:250000}` (Baggen only); 1529–1531 the 9.1/9.6 merge; 1527 two extra risks; 1528 "1-vägs/2-vägs, antaget" name suffixes; 1532 extra risk refs.
3. 1699 `KD` ('besk' or 'el'); 1700 `KRT` text.
4. 1745 `SEC`; 1746 `SCOPE`.
5. 1774–1790 formulas `F` ("35 trapphusplan", "53 bilplatser", lokaler, 7.12); 1798 serie section cutoff (2 vs 4); 1811 `FD`; 1819 room-multiple calculation text (Baggen only).
6. 1848 `aptRefs`; 1868/1871 page status (check/krav); 1942 status text for check pages; 1972–1973 apartment vs pole context text.
7. 2004 `ingOf` (Baggen only); 2011 `konTxt` "Baggen: ca 150 h hos konstruktör".
8. 2078–2082 `initFor` (settings, `vv`, `obs`, `open`, `doc`, `unit`).
9. 2114 `KAR` file list; 2121 `BAG`; 2122 `FILL`; 2153 Karolinagården name; 2170–2195 `STEPS` (literals such as "Packar upp Baggen.zip", "2 ritningar…", "70 poster i 9 avsnitt").
10. 2225 `FX`; 2273–2274 `aptP`/`UL`; 2318 `OUTON = !PR && !isK`; 2331 `UL1`; 2336 `tidOn:!isK`; 2365 krav sub.
11. 2471 `siteKrav` regex; 2488 trust foot; 2507–2523 `STEP` (literals "19 nov 2025 (AFB.35)", etappvite and others).
12. 2612 `MISSDOC` (Baggen only, hard-coded flag indexes 2–6); 2629–2643 apartment grid, columns, filters and cells; 2644 `mRec`; 2650 `typeView`.
13. 2662 `mTiles`; 2675 `MDEF`; 2678 `mRows`; 2698 `forut`; 2700–2703 `SCOPE_IN`/`SCOPE_UT` (el page numbers); 2705 `rooms`; 2728 `kModeTabs`; 2729 `mLead`; 2733 `mNote`.
14. 2748–2758 `setGroups`; 2771 `brandOf` (ELKO/Schneider, el s. 25/26); 2786 `diff = tot − 7697231`.
15. 2812 `sSuggest`; 2823–2852 `anb` (meta "[TOTALENTREPRENÖR]", MCK, AFB.43, reservation literals); 2855–2870 `anbChecks` ("4 förbehåll saknar pris", always false).
16. 2874 `PS`; 2877–2899 `tx` (includes "83 sidor" as a literal for Baggen); 2911–2914 `NUS` ("8 filer", "70 poster i 9 avsnitt", "20 poster i 5 avsnitt"); 2924 `pr2` known list.
17. 3010–3011 `filesSummary`; 3068 `mIsBag`/`mIsKar`/`kModeOn`/`aHasNoDraw`; 3073 `kHasNotRead:!isK` and the `kNotRead` literal; 3082 `diffStr`.
18. 2189/2193 Baggen step literals; 2207 `NAVI` count '21' (unused).

**Global constants:** `PR=false; HID=false` (1717). These hide every kronor UI except the project list's "Beräknat" column.

---

## 6. Animations

**Reading sequence:**
- `setInterval` 110 ms, `prog += 1` up to 100, about 11.0 s in total (3018).
- 0–8 %: "Packar upp", about 0.88 s.
- 8–70 %: file rows, one after another. Each file's share is weighted by `w = clamp(pages||3, 3, 30)`. The active row shows "Sida n av N", "Tolkar ritningen ur bilden" or "Läser raderna", with a 2px bar.
- About 70 %: the head switches to "Bygger kalkylen".
- Tail steps (`NUS` slots of 20 %): "Hittar projektuppgifter" 40–60 %, "Bygger kalkylen" 60–80 %, "Kopplar posterna till underlaget" 80–100 %. Active steps say "Pågår…".
- At 100: "Underlaget är inläst", the summary box and the form card appear.
- Separately, 650 ms after a drop, the form fields fill in (`loadFiles`).

**Logo** (lines 18–48, SVG at 207):
- **Intro, 3.4 s, once.** Percentages are of 3.4 s:
  - `aiTile`: tile pops 0 → 1.07 → .975 → 1, from 4.4 % to 24 %.
  - `aiCur`: a text cursor blinks, 23–47 %.
  - `aiEX`: the "e" stretches from scaleX .085, 44–60 %.
  - Eye (`aiEyeP` 58–68 %), stem (`aiStemP` 62–71 %) and mouth (`aiMouthP` 64–74 %) pop in.
  - `aiDrop`: the pink dot falls from −200px with squash and bounce, 75–94 %.
  - `aiReact`: the e squashes on impact, 82–96 %.
  - `aiH1` (3.71 s): a halo ring.
- **Idle loop, 8 s infinite, starting at 3.6 s:**
  - `aiBreath`: dot scale 1.07 twice per cycle.
  - `aiH2`: halo at 67–79 %.
  - `aiLook`: eye looks at (8,−8) then (−8,0).
  - `aiLid`: blink at 45–53 %.
  - `aiFloat`: −4px.
  - `aiSheen`: diagonal sheen sweep from −520 to 640px, 78–89 %.
- Reduced motion turns all of this off (line 48).
- Lines 51–63 (`.eb/.edot/.ehalo/.elid/.elook/.esheen`) are defined but **not used**.

**Other keyframes:** `pnavIn` (82), `kpPulse` (49), `spin` (50).

---

## 7. Icons

**There is no icon font.** No anthropicons, lucide or material icons appear in the file. Every icon is an inline 24×24 SVG with `fill="none"`, `stroke="currentColor"`, stroke width 1.6–2.4 and mostly round caps and joins. That maps one-to-one onto lucide-react at `strokeWidth ≈ 1.6`:

| Role (line) | Path signature | lucide-react |
|---|---|---|
| Sidebar collapse (102) | `M4 5h16v14H4zM9 5v14` | `PanelLeft` |
| Panel toggle (158) | `M3 5h18v14H3zM15 5v14` | `PanelRight` |
| Search (156, 571, 1313) | circle + `M20 20l-4-4` | `Search` |
| New project / zoom in (161, 683) | `M12 5v14M5 12h14` | `Plus` |
| Zoom out (681, 1272) | `M5 12h14` | `Minus` |
| Delete (195, 1366) | trash outline | `Trash2` |
| Upload / drop zone (210, 228, 802) | arrow up + tray | `Upload` |
| Close (240, 856, 1134, 1379) | `M6 6l12 12M18 6L6 18` | `X` |
| Check (262, 276, 492, 619, 636, 784, 855) | `M5 12l5 5 9-10` | `Check` |
| Chevron right, left, down (523, 591, 618, 678, 675) | | `ChevronRight`, `ChevronLeft`, `ChevronDown` |
| Back (671) | `M19 12H5M11 6l-6 6 6 6` | `ArrowLeft` |
| Open in Underlag (1132, 1275) | `M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7` | `Maximize2` |
| Bredda / Smalare (1133) | `M9 6l-6 6 6 6M15 6l6 6-6 6` | `ChevronsLeftRight` |
| Info (474, 926) | circle + `M12 11v5M12 8v.5` | `Info` |
| Source / document (628, 1140, 1227; nav "Aktiva projekt"; `IC.doc`) | file with lines | `FileText` |
| Nav "Nytt projekt" | file with plus | `FilePlus` |
| Attached file (794) | plain file | `File` |
| Export (649) | `M12 4v11M7 10l5 5 5-5M5 20h14` | `Download` |
| Product missing (1211) | cube | `Package` |
| Drawing file (`IC.drw`) | frame with inner walls | `LayoutPanelLeft` (or `Map`) |
| List / Excel (`IC.lst`) | grid sheet | `Sheet` / `Table` |
| PNAV Översikt | 4 squares | `LayoutGrid` |
| PNAV Underlag | arrow-up tray | `Upload` (or `FolderUp`) |
| PNAV Kravkontroll | scan corners + line | `ScanLine` |
| PNAV Moment | calculator | `Calculator` |
| PNAV Mängdunderlag | ruler | `Ruler` |
| PNAV Anbud | file + pen | `FilePen` |
| PNAV Inställningar | gear | `Settings` |
| Spinner | CSS ring | keep the CSS (or `Loader2`) |

These icons are computed but never rendered: NAVI (House, Menu, CircleHelp, Building, SlidersHorizontal), KPG and DOCIC.

**Recreate the status glyphs** (check, light check, half circle, ×, ring) **in CSS** exactly as in §1. They are not icons.

**Images:**
- Volt Vision wordmark `a9332899….png`: 112px in the sidebar, 150px in Anbud.
- The collapsed sidebar shows a text "VV" tile instead.

---

## 8. Swedish UI copy (verbatim, grouped)

**Global and sidebar**
- Labels: "Huvudmeny", "Till startsidan", "Fäll ihop sidomenyn" / "Fäll ut sidomenyn".
- Nav: "Aktiva projekt", "Nytt projekt", "Senaste projekt".
- PNAV: "Översikt", "Underlag", "Kravkontroll", "Moment", "Mängdunderlag", "Anbud", "Inställningar".
- Unused side card: "Visa anbud", "N av M klara".

**Header**
- "Aktiva projekt" / "Nytt projekt" / {project name}, "Utkast", "Sök", "Visa källpanel" / "Dölj källpanel", "Nytt projekt".
- Top tabs: "Översikt", "Moment", "Underlag".

**Home**
- "God morgon" / "God eftermiddag" / "God kväll", "Släpp förfrågningsunderlaget här", "Hela mappen eller en zip", "Fortsätt där du var", "{name} · N att komplettera →" / "Komplett", "Aktiva projekt".

**List**
- Columns: "Projekt", "Kund", "Status", "Komplettera", "Beräknat", "Sista anbudsdag".
- Values: "Utkast", "N att komplettera" / "Komplett" / "Ej öppnat", "{sum} kr", "Ta bort projekt".
- Empty: "Inga aktiva projekt." / "Starta ett nytt projekt".
- Dialog: "Ta bort {name}?", "Projektet tas bort helt, med kalkyl, inläst underlag, kompletteringar och anteckningar. Det går inte att ångra.", "Avbryt", "Ta bort projekt".
- Toast: "{name} är borttaget."

**Upload**
- "N filer", "N filer till" / "Visa färre", "Skannad ritning", "Ta bort {name}", "Läs underlaget".
- Row notes: "Ritning · skannad bild utan text, läses visuellt", "{kind} · läses när du startar", "ZIP med N filer, packas upp".

**Reading screen**
- Heads: "Packar upp", "Läser fil i av N", "Bygger kalkylen", "Underlaget är inläst".
- Unpack: "Packade upp zip-filen · N filer" / "N filer i uppladdningen".
- Rows: "Sida n av N", "Tolkar ritningen ur bilden", "Läser raderna", "Läser", "Skannad ritning, läst ur bilden", "Lista · …", "N sidor lästa · N poster", "Ur {zip}".
- Steps: "Packar upp", "Läser varje dokument", "Hittar projektuppgifter" ("Projektnamn, beställare, adress och sista anbudsdag"), "Bygger kalkylen" ("70 poster i 9 avsnitt" / "20 poster i 5 avsnitt" / "Underlaget är inte komplett"), "Kopplar posterna till underlaget" ("Varje post har sida och rad"), "Pågår…".
- Summary: "Allt i uppladdningen kom med" / "N filer saknas i underlaget" / "Alla filer är lästa", "N av N filer lästa · …", "Saknas: …".

**Form**
- "Stämmer uppgifterna?", "Projektuppgifterna hittades inte i filerna. Fyll i dem här."
- Fields and placeholders: "Projektnamn" ("T.ex. Brf Eken, stambyte"), "Beställare" ("Den som beställer jobbet"), "Adress" ("Gata och ort"), "Sista anbudsdag" ("T.ex. 1 dec 2025"), "Er roll", "Kontaktperson" ("Lägg till", placeholder "Namn").
- Chips: "Ändrat av dig", "Bedömt ur AF".
- Button: "Öppna kalkylen".
- Roles: "Underentreprenör el", "Direkt mot beställaren", "Totalentreprenör", "Generalentreprenör".

**Empty project**
- "Underlaget är inte komplett" / "Filerna kunde inte läsas i prototypen", "Ladda upp igen", "Till aktiva projekt".

**Översikt**
- Reading card: "Vad estim har läst", "sidor", "Sida för sida →", "Varje sida har en status.", "krav", "Krav för krav →".
- Row labels: "gav poster i kalkylen", "med krav och villkor", "lästa, inget för el", "att kontrollera", "skannade, behöver granskas", "granskade av dig", "kopplade till post, fråga eller risk", "styr material i befintliga poster", "utförandekrav utan egen kostnad", "markerade som täckta av dig", "utan post, kan påverka priset", "markerade som saknade".
- Gaps: "N handlingar saknas i underlaget", "N uppgifter går isär mellan dokumenten".
- Hours card: "Beräknad arbetstid", "h per lgh · N poster", "Står i underlaget", "av X h är bekräftat eller räknat ur ritning", "Varifrån timmarna kommer", "Granskat av dig · n av 9 moment", "Fortsätt med moment k →", "Alla moment granskade", "+ N poster utanför kalkylen, ≈ X h enligt schablon", "Projektering via konstruktör ingår inte i timmarna."
- Crew card: "Bemanning och tidplan", "40 h per montör och vecka, etapper och väntetider ej inräknade", "Färre montörer" / "Fler montörer", "N montörer", "≈ N veckor", "Jämför bemanning", "N v".
- Assumptions: "Innan du lämnar anbud", "Det timmarna vilar på som inte står i underlaget", "N % av totalen".
- Quantities: "Grundmängder" / "Mängder i projektet", "Räknade ur objektlista och ritningar" / "Det timmarna bygger på", "Övriga mängder", "N poster i kalkylen →", plus the `OVA` labels.
- Moments: "Vad ska göras", "Klicka på ett moment för att granska posterna. n av 9 granskade.", "störst: …", "h/lgh", "Granskat av dig".
- Legend: "Bekräftad", "Räknad", "Satt av dig", "Antagen", "Saknas".
- Scope: "Ingår och ingår inte", "Ingår i el", "Ingår inte, eller behålls", "El-beskrivning s. N", "Post X →", "Ingen post i kalkylen", "N krav saknar post" / "Ur el-beskrivningen".

**Moment**
- Toolbar: "Sök post", "Per moment", "Per rum", "Fäll ut alla" / "Fäll ihop alla", "Visa alla".
- Legend hints: "Antal står i underlaget", "Ur ritning eller lägenhetslista", "Antagen av estim", "Fyll i mängden", "Tid per enhet", "estims schablon".
- Columns: "Nr", "Post och källa", "Mängd", "Timmar", "Säkerhet".
- Row text: "N poster", "Granskat", "Ingen källa kopplad", "Mängd saknas i underlaget", "1 post = X h".
- Review: "Markera moment k som granskat", "Du har gått igenom posterna och källorna", "Granskat av dig {date}", "Klicka för att ångra".
- Out-of-total section: "Utanför kalkylen: saknar mängd eller väntar på offert", "Räknas inte in i totalen".
- Empty: "Inga poster matchar filtret."
- Per rum: "Rum", "Antal", "Tid per rum", "Ingår per rum", "Tid per st", "Lägenhet, gemensamt", "Kök", "Badrum", "Separat WC", "Sovrum och halvrum", "Brandvarnare", "Fastighet, servis, provisorier och dokumentation", "Totalt".

**Underlag**
- "Tillbaka till {Moment · 2.7 …}", "Allt underlag · 8 filer", "Föregående sida" / "Nästa sida", "Zooma ut" / "Zooma in".
- Table: "Dokument", "Sidor", "Medräknat", "Inte medräknat", "Allt medräknat", "Saknas i underlaget", "Påverkar N poster · X h →", "Ingen post kopplad".
- Page status: "Gav poster", "Gav krav", "Inget för el", "Skannad, svårläst", "Handlingar som saknas", "Den här sidan: …".
- Actions: "Visa N till" / "Visa färre", "Markera som granskad", "Lägg till post från sidan", "Ångra granskning", "Nästa sida att granska →".
- Labels: "Sida p av N", "Ritning, 1 blad", "Excel-lista".

**Kravkontroll**
- "N ska-krav i el-beskrivningen", "N kopplade", "Inte genomgångna: Administrativa föreskrifter, Rambeskrivning bygg och VVS".
- Chips: "Utan post i kalkylen", "Påverkar materialval", "Kopplade", "Kontrollerade av dig", "Alla".
- Items: "Kan påverka priset", "Finns i", "Påverkar N poster · X h", "Täcks av priset", "Saknas i kalkylen", "Ångra", "Kopplad till kalkylen", "Ingen egen post", "Inga krav i den här listan.", "Visa N till".

**Mängdunderlag**
- "Mängder", "N mängder", "Antal", "Underlag", "Påverkar", "Per styck", "Räknat ur ritning eller lista", "Antaget", "Avstämning", "Lägenhetstyper", "N rok", "N av 82 utan ritning".
- Filters: "Alla", "Ritning", "Samma som plan 5", "Antagen".
- Karolinagården: "Används i", "Dubbla hållare", "Enkla hållare".

**Frågor och risker**
- "Frågor", "Risker", "Fråga n", "Markera som skickad" / "Ångra skickad", "Skickad", "Påverkar X h", "Påverkar hela anbudet", "Hög", "Medel", "Låg".

**Källpanel**
- Header: "Källa i underlaget", "Öppna i Underlag", "Bredda" / "Smalare", "Dölj källpanelen", "Välj en post, fråga eller rad".
- Post details: "Kravet", "Antalet", "Ingen sida kopplad", "Bekräfta N st", "eller ändra mängden nedan", "Mängd", "Räknas som …", "Ingår: …", "Ur underlaget", "Saknas", "estim antar …", "Använd N", "Ändrad av dig", "Återställ", "Tid", "Per st", "Tid (estims schablon)".
- Section and product: "Referenser i underlaget", "N sidor", "Armaturspecifikation", "Visa i specen →".
- Related: "Mer från samma sida", "Frågor och risker som rör posten", "Ingen sida i underlaget är kopplad hit.", "Referens n av N", "Dra för att ändra höjden på dokumentvisaren".
- Toast: "Post X är bekräftad av dig."

**Sök**
- "Sök i underlaget, kalkylen och frågorna", "Esc", "Prova", "Poster i kalkylen", "I underlaget · N träffar", "Frågor och risker", "I kalkylen", "Ingen koppling", "Inga träffar. Prova ett annat ord.", "Klicka på en träff för att öppna sidan med raden markerad.", "Finns i kalkylen".

**Inställningar**
- "Timmar totalt", "Lägg på era priser", "Av" / "På", "Projektering via konstruktör", "Offert från konstruktör", "Typrecept där underlaget saknar antal", "Bänkuttag per kök", "Vägguttag per vardagsrum", "Vägguttag per sovrum eller halvrum", "Vägguttag per hall", "Produktion", "Serieeffekt i lägenheterna", "Antal där underlaget säger emot sig självt", "Antal lokaler", "Lärt av Volt", "Inga regler än.", "Ta bort".

**Anbud (unreachable)**
- "Lägg på era priser innan anbudet kan skapas.", "Lägg på era priser", "Anbudssumma exkl. moms".
- Sections: "1 · Prisspecifikation" … "8 · Underlag", "Summa exkl. moms", "Inga alternativ.", "Anbudet bygger på följande handlingar:".
- Signature: "För Volt Vision".
- Aside: "Internt", "Följer inte med i anbudet", "Kontroll", "N att åtgärda" / "Klart att skicka".

### Copy that reveals a prototype, example or placeholder (do not ship these in a showreel)
- **2979–2980:** "Filerna kunde inte läsas i **prototypen**" and "**Prototypen** läser bara de **förberedda exemplen**, Baggen och Brf Karolinagården. **I verktyget** läses varje sida…"
- **"I verktyget …" toasts** (3072–3080; their buttons are not rendered): importWk, addPhoto, addVoice, recMeet, importPrices.
- **"kommer snart" / "kommer":** "Export till PDF och Word **kommer snart**." (1086), "Export för prisförfrågan **kommer snart**." (2781), "Foto och röst **kommer**" (888).
- **Bracket placeholders:**
  - Anbud: "[DATUM]", "[NAMN], [TITEL]", "[TELEFON]", "[E-POST]", "Org.nr [ORG.NR]", "[TOTALENTREPRENÖR]", "[KONTAKTPERSON]", "[PRIS]" (2479, 2827), "[Ange reglering för kabel och koppar vid senare start.]", "[Ange pris för övriga förbehåll.]", "[Ange pris för byte till typ B.]".
  - New projects: "[ADRESS]", "[KUND]", "[DATUM]" (2901).
- **Internal or meeting references:**
  - "Förifyllt med de avrundade siffrorna från mötet. Ersätt med siffrorna ur Wikells." (2897, hidden)
  - "Baggen: ca 150 h hos konstruktör" (2011; shows in the 9.1 row and the panel)
  - "första kalkylen (7 697 231 kr, före schabloner)" (3082, hidden)
  - "Daniel, platsbesök" (seeded note)
- **Hidden-tab comments in code:** "övriga flikar dolda tills vidare" (2254), "förenklad vy" (1717).
- **Odd literals and inconsistencies to fix or decide on:**
  - "Bygger kalkylen · 70 poster i 9 avsnitt" when there are 69 posts (2193, 2914).
  - Home's header title says "Nytt projekt".
  - The list shows kronor while the rest of the app hides it.
  - Status is always "Utkast".
  - "4 förbehåll saknar pris" is always false.
