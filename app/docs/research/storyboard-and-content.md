# Estim demo plan for Monday 7 Dec: storyboard, datasets and copy

**Basis.** I read all three exploration reports, Volt's Sektionsdata calc (`kalkyl.txt` and the normalised JSON), the persona, judge and market research, and these sources directly:
- the Kolven bid form xlsx
- E-BSK pages 3–28
- the AF clauses
- the etappindelning
- the Ekorren AF, el-beskrivning, bid form and flat register
- the Fågeln description and offer

I created or changed no files.

**Three corrections to the brief:**
- **Kolven has 11 etappytor, not 8.** The etappindelning lists F1–F3, V1–V3, L1, P1–P2 and R1–R2, running June to January.
- **The Ekorren "offer" document is from a moving firm**, not the electrical subcontractor. The file is "Offerterbjudande Baggen 22 & 7 (1).pdf", 2 pages. It exists, so its "saknas" flag is false, but name it correctly in the app.
- **Ekorren flats are emptied during their own etapp.** AFD.133 says "evakuering av ett halvt trapphus… kvarboende i övrig byggnad". So the cost of residents is provisional power for the occupied stairwells, not a per-flat tillägg.

---

## 1. Storyboard (about 14:30)

Two kinds of payoff are listed per beat: **K** is the "aha" for the senior el-kalkylator, **I** is the "aha" for the investor.

| Time | Screen and click | On screen | Presenter line | Aha |
|---|---|---|---|---|
| 0:00 | Hem | Greeting; Senaste projekt shows Ekorren and Fågeln | "Tre riktiga förfrågningsunderlag. Det här är en förberedd körning, så vi hinner visa helheten." | I: looks like a finished product |
| 0:20 | Drag the Finder folder "Bilhallen Kv. Kolven" onto the drop zone, then click "Läs underlaget" | "102 filer · 400 sidor och 1 Excel", grouped A 80 · EL 16 · Övriga 5 · AF 1 | "Hela underlaget, precis som det kom från beställaren." | K: no sorting needed. I: no onboarding |
| 0:35 | Reading animation, 11 s | About 22 rows (EL, AF, Övriga) plus one weighted row "A-ritningar · 80 filer · 265 sidor". Then the steps, ending with "Bygger kalkylen · 80 poster i 12 moment" | (silent) | K: it also clears what isn't el |
| 0:50 | Summary, then "Stämmer uppgifterna?" | Projektnamn (AF s. 1), Beställare Mälardalens Bil AB (AF s. 1), Adress (AF s. 3), Sista anbudsdag 21 dec 2026 (AF s. 5), Er roll "Underentreprenör el" (Bedömt ur AF) | "Projektuppgifterna, och var de står." Click "Öppna kalkylen". **Never click the date chip.** | K: source on every field |
| 1:10 | Översikt | 400 sidor; **4 343 h**; "Står i underlaget 1 543 h"; 4 montörer ≈ 24 veckor; "6 handlingar saknas · 11 uppgifter går isär" | "4 343 timmar. En dryg tredjedel står i underlaget eller är räknad ur ritning. Resten är bedömt, och visas som bedömt." | K: honest split. I: transparency is the product |
| 1:40 | "Vad ska göras", Belysning, row 6.1 | "825 st × 0,55 h = 453,8 h" with chip "Sektionsdata El · E7214576 Armatur · 0,41 h" and "+0,14 h infälld, DALI" | "Största posten: 825 infällda paneler." | K: norm and formula visible |
| 1:55 | "Visa på ritningen" | Viewer: E-63F-01-1100, A0+, fit to screen. Chips L1i 825 · L3k 290 · KS1 42 … Teckenförklaring panel | "Bladet är två meter brett. Varje beteckning är läst." | K: takeoff without a highlighter |
| 2:10 | Preset "Serviceverkstad" | 168 L1i boxes in rows beside the VPS lanes. Legend row from Bilaga 1 s. 3: Sky OP 595×595, 42 W, DALI | "Varje ruta är en armatur, och förteckningen bredvid säger vilken." | K: the two days with a highlighter, gone |
| 2:30 | Click row 6.2 in the side list, then 6.1, then the chip "1 · 19 · Förslag" | The L2 boxes light up, then L1i. Then the uncertain digit tags | "Det den inte är säker på blir förslag. Det granskar du." | K: trust. I: human in the loop |
| 2:50 | "Tillbaka till Moment", then Översikt, "Innan du lämnar anbud", the Tanka risk | Panel: E-BSK s. 12 with the sentence highlighted | "Sidan 12: datorn som styr Tanka-stationen bredvid får under inga omständigheter bli spänningslös. Det blir en provisorisk matning vid varje centralbyte, post 2.4, och en fråga om avbrottsfönster." | K: the classic missed line |
| 3:25 | "11 uppgifter går isär", the restaurant row | Viewer: E-63F-01-1110 with 8 L3k boxes inside RESTAURANG | "Restaurangen ingår inte enligt beskrivningen, men 8 spotlights är ritade där. De är inte medräknade, och det blir en fråga." | K: cross-document check |
| 4:00 | Risker (the risk register) | Hour ranges and handling. Block "Villkor i AF": 0,5 % per week, no completion date; 500 000 kr per key-person swap; no indexation | "Risker i timmar, och AF:s egna belopp citerade. Vite utan slutdatum blir ett förbehåll." | I: Brickanta is qualitative; this is tied to hours |
| 4:40 | Frågor | 12 questions; "Sista dag för frågor: idag, 7 dec (AFB.23)". Click Exportera, then "Frågor till beställaren (Word)" | "Tolv frågor med sida och påverkan i timmar. Sista dagen är idag." | K: question letter in one minute |
| 5:10 | Översikt, "Poster utan ritning" | 24 items: 22 "Med i kalkylen", 2 "Utanför timmar" | "Det som aldrig syns på en ritning är med: byggström, Tanka, de 20 inventeringstimmarna, garantibesöken." | K: missed posts lose money |
| 5:35 | Anbud | The client's two sheets. Riktpris: an El row for each of the 7 areas, with hours beside each field. Type 7 numbers with Tab. Below: per-central table (A1F/A1J/A1P/A1D) and options A/B in hours | "Estim fyller beställarens eget formulär. Priset sätter du." | K: no re-keying. I: owns the last mile |
| 6:25 | Exportera, then "Anbudsformulär i beställarens format" | Preview of both sheets filled, then "Ladda ner" and a toast | "Rakt in i beställarens Excel." | I: drops into existing workflow |
| 6:50 | Sidebar: Kv. Ekorren | Översikt: **9 261 h**, "90 h per lgh i lägenheterna", "1 handling saknas: Brandskyddsbeskrivning" | "Stambyte, 82 lägenheter, fyra etapper. Samma flöde, redan inläst." | |
| 7:20 | Moment, Per rum | Room-type rows with chips such as "Sektionsdata El · 4.010 WC/Dusch · 17,52 h". Ombyggnadstillägg +15 % and Seriefaktor −8 % are their own rows. Change −8 to −10 live | "Varje rumstyp är ett Sektionsdata-typrum. Tillägg och seriefaktor är egna rader som du styr." | K: it speaks my norms |
| 8:15 | Mängdunderlag | Clean HSARK plan (page 6) with type-code boxes | "Rumsantalen kommer ur arkitektens typritningar." | |
| 8:40 | Underlag, the conflict | Handdukstork: Somatherm Haga (El SBP.183) against Habo Fern 7 (Kök Bad), both pages shown | "Beskrivning och ritning säger olika. Det blir en fråga." | K: TB-versus-drawing check |
| 9:05 | Post 9.8 | "4,0 h · Bekräftad · YKB.6 'Beräknad tidsåtgång 4 timmar'" | "Står det fyra timmar, räknar den fyra." | K: it doesn't improve the document |
| 9:20 | Bemanning, then Etapper | Weeks per etapp against crew; the summer holiday flagged in etapp 2; quote "Vite per lägenhet med 3 500 kr för varje påbörjad vecka, detta vite jämkas ej" | "Etappvitet går inte att jämka. Bemanningen räknas mot varje etapps fönster, med semestern i etapp 2." | K/I: planning, not just counting |
| 10:20 | Anbud | Stambyte (typed), "antal produktionsveckor per etapp" 9/10/12/11 filled in, Elektriker kr/tim and påslag 8a/8b from the company profile | "Formuläret frågar efter veckor per etapp. De kommer från bemanningen." | |
| 11:00 | Sidebar: BRF Fågeln | 67,7 h · 14 laddpunkter · 4,8 h per laddpunkt | "Litet jobb, fyra filer. Två minuter." | I: range from small to large |
| 11:15 | "4 uppgifter går isär" | Typ A in the material list against typ B in the description. The product sheet is XVL122CLM, 22 kW with fixed cable, not Witty Pro 11 kW | "Om typ A räcker beror på laddboxens DC-skydd, och produktbladet gäller fel modell. Det går inte att avgöra förrän rätt blad finns." | K: chained reasoning |
| 11:50 | Same list, then Risker | Witty Pro is missing from the Polebox list; 270 D has no product sheet; 154 kW against LLM 20 with unknown main fuse; 50 m 5G10 | "14 gånger 11 kilowatt är 154. Utan uppgift om huvudsäkring blir det en fråga och ett förbehåll." | |
| 12:25 | Anbud (titled "Offert") | Price incl. moms typed; Ingår / Ingår ej; grant shown as a quote; Exportera PDF | "Offerten till föreningen, med bidraget som citat, inte som löfte." | |
| 13:10 | Aktiva projekt | 3 rows: Timmar, Status, Sista dag | "102 filer, 82 lägenheter, 14 laddboxar. Varje timme har en källa, och priset är ert." | I: one product across all job types |

**What not to show:**
- Inställningar
- Kravkontroll's "Inte genomgångna" line
- the hidden tabs (Platsbesök, Komplettera, Material)
- delete project
- the collapsed sidebar
- free search terms
- AF pages showing 2025 dates, and the Ekorren tidsplan with its original years
- the bid form's dummy riktpris 402,99
- Bilaga 2 pages 2–9 and the raster "Definition av områden"
- A-42-4-1003, which carries a price note
- Fågeln's offer page with Volt's kronor
- the scanned Ekorren plans with handwritten names
- any comparison with Volt, any accuracy percentage, anything in kronor that Estim computes

---

## 2. Kolven calc review

**Verdict on the blueprint (4 235 h).** The structure is sound. I would sign it after these fixes:

| Item | Blueprint | Change and reason |
|---|---|---|
| L1i h/enh | 0,45 | **0,55**. Sektionsdata armatur 0,41 h (E7214576) plus 0,14 h for a recessed panel in a grid ceiling with safety wire and DALI connection. Working from a lift at 5 m goes in its own höjdtillägg line, not in the unit time. |
| Is 825 L1i plausible? | open | **Yes.** 825 × 5 050 lm ≈ 4,2 Mlm, and about 620 of them are in workshop zones. With a utilisation × maintenance factor of about 0,5, that gives roughly 500–1 000 lux over about 3 000 m², which matches the 1000/500 lux requirement on E-BSK s. 18. A median spacing of 0,58 m means continuous rows of 595 mm panels. Keep it **Räknad**, with a risk of −90 to +150 h. The miljöinventering's 196 fittings are existing hazardous waste, probably long batten rows or only part of the building. That becomes a question, not a contradiction about the count. |
| Cable | 6 250 m at 4 m per fitting | **5 700 m**, by type: L1i in rows 3 m each (2 475), track feeds 44 × 15 m (660), all other fittings 6 m each (2 586). 0,045 h/m (E0461301). |
| L3k | 306 | **298**. The 8 in the restaurant are left out (fråga 9). 0,20 h for snap fitting plus aiming; 0,15 was low. |
| Projektering | 608 h | **524 h**. The client's consultant already delivered systemhandling-level E-drawings and a fixture schedule. Bygghandlingar 9 × 28 h, belysning and Febdok 80, schedules 36, inventering 20, meetings 52, relationshandlingar and DoU 84. Riktpris puts it in the El row ("el-projektering ingår"). |
| Etapper | 8 | **11 etappytor** (F1–F3, V1–V3, L1, P1–P2, R1–R2). |
| Tillägg | 10 % "pågående" + 80 h höjd | **Three lines:** ombyggnadstillägg 10 % on moments 4–10 (Sektionsdata assumes new build); pågående verksamhet 8 % on moments 2–10; höjdtillägg 20 % on workshop posts only (L1i in the workshops, L2, stege, AS, half the fixture cable; "UK= 5100 ÖFG" ×9). |
| Arbetsledning | 8 % = 208 h | **10 % = 321 h**, which is about 9,5 h a week over 34 weeks with 11 etapper and 12 side contractors. Plus coordination 12 × 4 h and site meetings 17 × 2 h. |
| Centrals | A1J 40 h | A1J is 2 sections in a new niche: 24 h (17.019 Central 12x3p, 21x1p = 10,28 h). A1F and A1P are 10,28 h each. Group transfers are their own posts. The per-central split required by E-BSK s. 13 is shown in Anbud. |
| VPS-matning to AS01/AS02, LB | in base | Moved to Option A. E-BSK s. 5 makes it an option; base text and option contradict each other (contradiction 10). |

**Status key:** B = Bekräftad, R = Räknad, A = Antagen. **Chip shorthand:** "SD" expands to "Sektionsdata El · …" in the UI.

**Final post table (80 posts):**

| Nr | Post | Mängd | Enh | h/enh | Tim | St | Normchip | Källa |
|---|---|---|---|---|---|---|---|---|
| **1** | **Projektering och handlingar** | | | | **524** | | | |
| 1.1 | Bygghandlingar kraft, belysning, kanalisation, tele pl 09–11 | 9 | ritn | 28 | 252 | A | Antagen · 28 h/A0+-blad | E-HF; E-BSK s.3–4 |
| 1.2 | Belysningsberäkning, Febdok, selektivitet | 1 | st | 80 | 80 | A | Antagen | E-BSK s.4, 18–19 |
| 1.3 | Enlinjescheman och centralritningar A1F, A1J, A1P | 3 | st | 12 | 36 | B | Antagen | E-BSK s.13; Bilaga 2 s.1 |
| 1.4 | Inventering befintliga gruppcentraler | 20 | h | 1 | 20 | B | Står i underlaget | E-BSK s.13 |
| 1.5 | Projekteringsmöten, programmeringsunderlag DALI/Plejd | 1 | st | 52 | 52 | A | Antagen | AF s.16; E-BSK s.17 |
| 1.6 | Relationshandlingar, DoU, gruppförteckningar sv/eng | 1 | st | 84 | 84 | A | Antagen | E-BSK s.26–27 |
| **2** | **Etablering, byggström, provisorier** | | | | **201** | | | |
| 2.1 | Etablering och avetablering, delad bod | 1 | st | 24 | 24 | A | Antagen | AF s.23 AFG.12 |
| 2.2 | Byggcentraler | 4 | st | 6 | 24 | A | Antagen | AF s.23 AFG.14 |
| 2.3 | Flytt av byggström och byggbelysning mellan etappytor | 11 | st | 5 | 55 | R | Antagen | Etappindelning s.1 |
| 2.4 | Tillfällig matning Tanka-stationen vid centralbyte | 1 | st | 16 | 16 | B | Antagen | E-BSK s.12, 22 |
| 2.5 | Provisoriska matningar, verksamhet i drift | 11 | st | 6 | 66 | R | Antagen | AF s.8, 25 |
| 2.6 | Inbrotts- och brandlarm i drift | 1 | st | 16 | 16 | A | Antagen | AF s.24 |
| **3** | **Rivning och förarbeten** | | | | **165** | | | |
| 3.1 | Frånkoppling, spänningslöst, märkning per etappyta | 11 | st | 4 | 44 | R | Antagen | E-BSK s.22 |
| 3.2 | Demontering befintliga armaturer | 196 | st | 0,25 | 49 | A | Antagen | Miljöinv. s.4; E-BSK s.16/22 |
| 3.3 | Farligt avfall, 392 lysrör | 1 | st | 8 | 8 | B | Antagen | Miljöinv. s.4 |
| 3.4 | Håltagning ≤ 30 mm inkl. brandtätning | 120 | st | 0,4 | 48 | A | Antagen | E-BSK s.6 |
| 3.5 | Utsättning håltagning > 30 mm, spårning | 1 | st | 16 | 16 | A | Antagen | E-BSK s.6, 10 |
| **4** | **Centraler och huvudledningar** | | | | **182** | | | |
| 4.1 | Ny central A1J Serviceverkstad, ny nisch, 2 fält | 1 | st | 24 | 24 | B | SD · 17.019 Central 12x3p, 21x1p · 10,28 h | E-BSK s.12–13; Bilaga 2 |
| 4.2 | Ny central A1F Kundmottagning | 1 | st | 10,28 | 10,3 | B | SD · 17.019 · 10,28 h | E-BSK s.13 |
| 4.3 | Ny central A1P Passage plan 2 | 1 | st | 10,28 | 10,3 | B | SD · 17.019 · 10,28 h | E-BSK s.13 |
| 4.4 | Omkoppling grupper till nya centraler | 85 | gr | 0,5 | 42,5 | A | Antagen | E-BSK s.12 |
| 4.5 | Förlängning och flytt av befintliga grupper | 30 | st | 1,0 | 30 | A | Antagen | E-BSK s.12 |
| 4.6 | A1D uppsäkring 50 → 63 A | 1 | st | 6 | 6 | B | Antagen | E-BSK s.13 |
| 4.7 | Huvudledningar FXQJ 4x25/16, EXQJ 4x10/10 inkl. avslutning | 50 | m | 0,33 | 16,5 | A | Antagen | E-63-01-1090/1100/1110 |
| 4.8 | Fasadskyltar: grupper A1A, astro-ur, H-0-A | 3 | st | 6,33 | 19 | R | Antagen | E-BSK s.16; E-63-01-1100 |
| 4.9 | PE-skena, märkning, översiktsschema per central | 3 | st | 7,93 | 23,8 | B | SD · 9.108 Potentialutjämning · 3,93 h | E-BSK s.20–23 |
| **5** | **Kanalisation** | | | | **443** | | | |
| 5.1 | Kabelstege KS 200/400/600, TS 200 | 300 | m | 0,48 | 144 | A | SD · 9.006 Kabelstege · 0,48 h | E-61-01-1100 |
| 5.2 | Vertikal stege | 25 | m | 0,90 | 22,5 | A | SD · 9.005 Kabelstege vertikal · 0,90 h | E-61-01-1100 |
| 5.3 | Armaturskena AS 70, 16 sträckor | 320 | m | 0,20 | 64 | A | Antagen | E-61-01-1100 |
| 5.4 | Vitlackerad kabelränna, försäljning | 120 | m | 0,50 | 60 | A | Antagen | E-BSK s.11 |
| 5.5 | Golvboxar GB1/GB2/GB3 inkl. ingjutning | 18 | st | 2,5 | 45 | R | Antagen | E-61-01-1100 |
| 5.6 | Rör i platta till golvboxar | 300 | m | 0,105 | 31,5 | A | SD · E1402580 Flexrör 16 · 0,105 h | E-BSK s.11 |
| 5.7 | Tomrör 2×Ø20 data till VPS (pos 10) | 37 | st | 0,8 | 29,6 | R | Antagen | E-61-01-1100 |
| 5.8 | Uttagsstavar US | 5 | st | 3,34 | 16,7 | R | SD · 9.093 Uttagsstav · 3,34 h | E-61-01-1100 |
| 5.9 | Dosor D/TV, rör för annan entreprenad (pos 3/9/11) | 53 | st | 0,55 | 29,3 | R | SD · E1438249 Kopplingsdosa · 0,62 h | E-61-01-1100 |
| **6** | **Belysning** | | | | **1 056** | | | |
| 6.1 | L1i Sky OP 600×600 infälld DALI | 825 | st | 0,55 | 453,8 | R | SD · E7214576 Armatur · 0,41 h | E-63F-01-1100; Bil.1 s.3 |
| 6.2 | L2p/s/v Liteline IP65 | 71 | st | 0,50 | 35,5 | R | SD · E7215547 Liteline · 0,41 h | E-63F-01-1100 |
| 6.3 | L3k/L4k spotlight i skena, utan restaurang | 298 | st | 0,20 | 59,6 | R | Antagen | E-63F-01-1100; Bil.1 s.3–4 |
| 6.4 | Kontaktskena KS1/KS2 DALI, 44 skenor | 260 | m | 0,35 | 91 | A | Antagen | Bil.1 s.8–9 |
| 6.5 | L5i Pleiad G4 downlight DALI | 25 | st | 0,32 | 8 | R | SD · Pleiad G4 0,21 + montageskiva 0,11 h | Bil.1 s.4 |
| 6.6 | L6i Cube DS, levereras av verksamheten | 39 | st | 0,30 | 11,7 | R | Antagen | Bil.1 s.4 |
| 6.7 | L7–L13 trapphus, WC, lager, pentry, omklädning, förråd | 253 | st | 0,41 | 103,7 | R | SD · E7214576 Armatur · 0,41 h | E-63F ×3 |
| 6.8 | L15p pendel kontor | 25 | st | 0,80 | 20 | R | SD · Itza Beta pendel · 0,80 h | Bil.1 s.7 |
| 6.9 | L14s, L16t EX, L17v bastu | 18 | st | 0,61 | 11 | R | Antagen | Bil.1 s.7–8 |
| 6.10 | Armaturledningar EQLQ 3G1,5/5G1,5 | 5 700 | m | 0,045 | 256,5 | A | SD · E0461301 EQLQ 3G1,5 · 0,045 h | formel |
| 6.11 | Miljöbelysning MB via relä | 6 | st | 0,8 | 4,8 | R | Antagen | E-BSK s.18 |
| **7** | **Belysningsstyrning** | | | | **162** | | | |
| 7.1 | DALI- och närvarosensorer | 20 | st | 0,22 | 4,4 | R | SD · E1301390 Närvarosensor · 0,22 h | E-63F-01-1100 |
| 7.2 | Återfjädrande strömställare | 40 | st | 0,53 | 21,2 | A | SD · 15.027 Vipptryckknapp · 0,53 h | E-BSK s.17 |
| 7.3 | Plejd försäljning inkl. DAL-01 | 1 | st | 32 | 32 | B | Antagen | E-BSK s.17 |
| 7.4 | Förregling mot inbrottslarm, nattlås | 8 | zon | 3 | 24 | A | Antagen | E-BSK s.17 |
| 7.5 | Adressering och programmering DALI/Plejd | 1 554 | st | 0,05 | 77,7 | A | Antagen | E-BSK s.17 |
| 7.6 | Doslock plan 2 | 30 | st | 0,1 | 3 | A | Antagen | E-BSK s.16 |
| **8** | **Nödljus** | | | | **4** | | | |
| 8.1 | Handstrålkastare med nöddrift, elrum | 1 | st | 0,15 | 0,2 | B | SD · E7300081 Handlampa nöddrift · 0,15 h | E-BSK s.19 |
| 8.2 | Provning nödbelysning skarpt läge 1 h | 1 | st | 4 | 4 | B | Antagen | E-BSK s.25 |
| **9** | **Kraft** | | | | **404** | | | |
| 9.1 | Matning elbilsladdare 11 kW inkl. brytare | 4 | st | 5,0 | 20 | B | Antagen | E-BSK s.12; E-63-01-1100 |
| 9.2 | VPS-centraler 32 A, matning och avslutning | 8 | st | 4,0 | 32 | R | Antagen | E-63-8-01 |
| 9.3 | Verkstadsplatser: billyft och uttag | 21 | st | 1,5 | 31,5 | R | Antagen | E-63-01-1100; E-60-4-01 |
| 9.4 | Manöverpanel lyft 5G2,5 | 5 | st | 2,0 | 10 | R | Antagen | E-63-01-1100 |
| 9.5 | CEE 16 A 3-fas i VPS-inredning | 19 | st | 1,10 | 20,9 | R | SD · 13.157 CEE 16A utanpål. · 1,10 h | E-63 legend pos 1 |
| 9.6 | Uttag på elrulle 2900 ÖFG | 30 | st | 0,81 | 24,3 | R | SD · 15.143 Uttag 2-v utanpål. · 0,81 h | E-63-01-1100 |
| 9.7 | Uttag i golvbox och övriga uttag (GB, S, F, TV, US) | 68 | st | 0,68 | 46,2 | R | SD · 13.150 Uttag kapslat · 0,68 h | E-63-01-1100/1110 |
| 9.8 | Pentry M, K, KM, DM, TM, T, H | 24 | st | 0,80 | 19,2 | R | SD · 13.128 Uttag 1-v · 0,80 h | A-46-4-1010 |
| 9.9 | Dörr- och portautomatik DA, P | 9 | st | 2,5 | 22,5 | R | Antagen | E-63-01-1100; A-PM-02 |
| 9.10 | Ridåvärmare, truckladdare, EX-uttag | 6 | st | 2,0 | 12 | R | Antagen | E-63-01-1100 |
| 9.11 | Förberedande matningar (avgasrullar, fläktar, SÖE, nät, brandlarm, passage) | 12 | st | 2,5 | 30 | A | Antagen | E-BSK s.6–7 |
| 9.12 | Gruppledningar kraft EQLQ | 3 000 | m | 0,045 | 135 | A | SD · E0461351 EQLQ 5G2,5 · 0,045 h | formel |
| **10** | **Tele** | | | | **13** | | | |
| 10.1 | RWC-larm komplett | 2 | st | 4 | 8 | R | Antagen | E-64-01-1100 |
| 10.2 | RJ45 vid LB-aggregat, högtalarstyrning | 4 | st | 1,24 | 5 | B | SD · 16.006 Datauttag · 0,65 h | E-BSK s.20 |
| **11** | **Kontroll och garanti** | | | | **202** | | | |
| 11.1 | Egenkontroll, isolations- och funktionsprovning | 1 | st | 110 | 110 | A | Antagen | E-BSK s.24–25 |
| 11.2 | Samordnad provning | 1 | st | 16 | 16 | A | Antagen | AF s.13 |
| 11.3 | Besiktningar per etapp och slutbesiktning | 6 | st | 6 | 36 | A | Antagen | AF s.21 |
| 11.4 | Anmälan till nätägaren | 1 | st | 4 | 4 | A | Antagen | E-BSK s.8 |
| 11.5 | Driftgenomgång | 1 | st | 4 | 4 | B | Står i underlaget | E-BSK s.28 |
| 11.6 | Servicebesök under garantitiden (4:e med termografering) | 4 | st | 8 | 32 | B | Antagen | E-BSK s.28 |
| **12** | **Ledning och tillägg** | | | | **987** | | | |
| 12.1 | Ombyggnadstillägg 10 % på moment 4–10 | 2 264 | h | 0,10 | 226,4 | A | Antagen | Sektionsdata = nyproduktion |
| 12.2 | Tillägg pågående verksamhet, 11 etappytor, 8 % på 2–10 | 2 630 | h | 0,08 | 210,4 | A | Antagen | AF s.8 AFD.133 |
| 12.3 | Höjdtillägg, lift över 3,5 m, 20 % på verkstadsposter | 736 | h | 0,20 | 147,3 | A | Antagen | E-61 "UK= 5100 ÖFG" |
| 12.4 | Arbetsledning 10 % | 3 213 | h | 0,10 | 321,3 | A | Antagen | |
| 12.5 | Samordning sidoentreprenörer, utan ersättning | 12 | st | 4 | 48 | B | Antagen | AF s.7 AFD.131 |
| 12.6 | Byggmöten varannan vecka | 17 | st | 2 | 34 | A | Antagen | AF s.16 |
| | **Totalt** | | | | **4 343 h** | | B+R 1 543 h | |

**Optioner, outside the total:**
- **A.** Matning apparatskåp AS01/AS02 entresol: 2//FXQJ 4x35/16, 160 m × 0,15 + 4 avslutningar × 3 + 2 grupper × 3 = **42 h** (E-BSK s.5, 13).
- **B.** Hänvisningsarmaturer N1/N2: 26 × 0,6 + 260 m × 0,045 = **27 h** (E-BSK s.5; E-63F).

**Riktpris split for the Anbud helper.** El includes el-projektering. The split is Antagen because "Definition av områden" is an image with no text. Areas are assigned by room names on A-40-01-1100, using the blueprint's zone counts. Common moments are spread pro rata to montage.

| Område | Andel | El-raden, h (varav projektering) |
|---|---|---|
| Plåtverkstad | 16,2 % | 703 (85) |
| Serviceverkstad | 28,3 % | 1 229 (148) |
| Försäljning nybil A | 20,4 % | 886 (107) |
| Försäljning nybil B | 10,2 % | 443 (53) |
| Försäljning begagnat | 10,2 % | 443 (53) |
| Lager | 6,2 % | 269 (32) |
| Plan 2 | 8,5 % | 370 (46) |

Rename "Volvo/Nissan" to "nybil A/B" in the app, because the brands identify the site.

**Per central** (E-BSK s.13): A1J 67 h · A1F 41 h · A1P 33 h · A1D 13 h.

**Bemanning:** 3 787 site hours, which is 4 montörer ≈ 24 veckor, inside the June–January plan.

---

## 3. Ekorren rebuild

**Room-type basis** (Sektionsdata El, new build; counts from the flat register plus HSARK):

| Typrum | Mängd | h | Tim |
|---|---|---|---|
| 4.002 Kök (mindre) | 83 (lgh 1702 has 2) | 15,85 | 1 315,6 |
| 4.010 WC/Dusch m. plats för tvättm. | 87 | 17,52 | 1 524,2 |
| 4.013 Sovrum (incl. halvrum) | 169 | 6,09 | 1 029,2 |
| 4.015 Vardagsrum | 82 | 9,52 | 780,6 |
| 4.019 Hall (mindre) | 82 | 4,96 | 406,7 |
| 4.017 Balkong | 0 | 3,69 | 0. Visible row: "Inga balkonger i underlaget" |
| 16.013 Mediacentral | 0 | 17,21 | 0. Visible row: "Tele och kabel-TV behålls (El 64.EB, 64.ECC)" |
| **Typrum** | | | **5 056 h = 61,7 h/lgh** |
| Ombyggnadstillägg +15 % | | | +758. Kitchen and bath are rebuilt; rooms and hall are in existing concrete, and "Befintlig kanalisation får nyttjas om storlek är tillräcklig" (El 61) |
| Seriefaktor −8 % | | | −405. 82 flats in 4 etapper of 13–25 each |
| **Typrum netto** | | | **5 410 h** |

Golvvärme counts as part of 4.010, so it has no separate post. If the founders doubt that, add it back as 87 × 2 h. Don't do both.

**Post changes against the prototype.** All h/enh values drop the ×1,193 scaling.
- **Replaced by the room types:** 2.1–2.8, 2.10, 3.1–3.3, 3.5 and 4.1–4.8.
- **Removed:** 1.3. The builder demolishes kitchens and baths; only the show flat is put back.
- **1.4 Lägenhetscentral:** 4 → **9,56 h** (15.022) = 784 h.
- **Kept:** 1.1 syn 0,5 h · 1.2 rivning 6,0 h · 1.5 mätarplats 2,0 h · 1.6 huvudledning 3,0 h.
- **2.9 L2 under överskåp:** 0,94 h (E7214576 + 15.027).
- **3.4 Handdukstork:** 1,0 h, with the conflict flag.
- **3.6 Separat WC:** 39 × 1,6 h.
- **4.9 Brandvarnare:** 150 × 0,285 (E6300703).
- **5.1 Lokalcentral:** 10,28 (17.019).
- **6.4 Tvättstuga:** 24 h, with the chip "Sektionsdata El · 7.004 Fläktrum 40 m² · 23,63 h".
- **6.3 Källarbelysning:** source E-3-01.
- **6.8 CEE:** 1,10.
- **7.6 PE:** 3,93.
- **7.14 Kabelstege:** 0,3 → 0,48 h/m.
- **8.1 Byggström:** 4 etapper × 16 h.
- **8.3 Håltagning:** source is the K-utlåtande.
- **9.1 EXT konstruktör:** removed. Replaced by 9.1 Bygghandlingar 120 h and 9.6 Relationshandlingar 60 h.
- **9.8:** **4,0 h Bekräftad (YKB.6)**.
- **9.9:** 2 × 4 h (YLC.6).
- **New:** Arbetsledning 5 %.

**Totals:**

| Del | Tim |
|---|---|
| Lägenheter (room types netto 5 410 + flat posts 1 997) | 7 407 (90,3 h/lgh) |
| Lokaler 146 · allmänt 220 · fastighet 425 · provisorier 292 · projektering och provning 346 | 1 429 |
| Arbetsledning 5 % | 425 |
| **Totalt** | **9 261 h** (prototype: 5 760). Bekräftad + Räknad ≈ 7 300 h |

**Flag for the lead.** The total rises because of the room-type basis (+2 325 h against the prototype's room posts) and Volt's own 9,56 h per central. If that feels high, the honest levers are seriefaktor −15 % (−354 h) and ombyggnadstillägg 10 % (−253 h). Never scale the norms.

**Flags:**
- **Delete:** A-ritningar saknas · K-utlåtande saknas · Ursprungsritningar · Offert saknas · both scan flags · the handwritten-names flag. Use the clean HSARK pages 6 and 8 instead of the scans.
- **"Typrums- och brandskyddsbeskrivning saknas"** becomes **"Brandskyddsbeskrivning saknas"**.
- **Add:** "Handdukstork: Somatherm Haga (El SBP.183) eller Habo Fern 7 (Kök Bad)".
- **Keep:** 6 eller 9 lokaler · byggstart (no year on the tidsplan side) · datum el-beskrivning · dubbla nummer · deltider lokaler/garage.

**Weeks per etapp.** Assumptions: 40 h per montör a week; the electrician is active in about 75 % of the net window; years shifted to 2027–28; 108 site hours per flat including its share of common work.

| Etapp | Lgh | Tim | Fönster (netto) | 4 mont | 5 | 6 | Bid form |
|---|---|---|---|---|---|---|---|
| 1 · v10–25 | 13 | 1 409 | 16 v | 8,8 v | 7,0 | 5,9 | **9 v (4 mont)** |
| 2 · v26–42 | 21 | 2 276 | 13 v (semester v28–31) | 14,2 | 11,4 | 9,5 | **10 v (6)** |
| 3 · v43–v7 | 25 | 2 710 | 15 v (jul/nyår) | 16,9 | 13,6 | 11,3 | **12 v (6)**, or 7 mont gives 10 v |
| 4 · v8–24 | 23 | 2 493 | 16 v (påsk) | 15,6 | 12,5 | 10,4 | **11 v (6)** |
| Lokaler | 9 | 146 | in parallel | | | | 4 v (1 mont) |

---

## 4. Fågeln: the two-minute beat

**Keep the four hooks, but sharpen them:**
- **RCD.** Make it a chain: typ A is only acceptable with 6 mA DC detection in the box, and the product sheet in the folder is for XVL122CLM (22 kW, fixed cable), so it can't be verified.
- **Holders.** Witty Pro is not on the Polebox 270 list, and the 270 D has no product sheet at all.
- **New central catch.** 14 four-pole RCBOs need at least 56 modules. Ask whether they fit in the existing central; otherwise a new laddcentral costs +5–8 h (Sektionsdata 17.019, 10,28 h).
- **Cable.** The 50 m of 5G10 is the new cable. Merge prototype post 3.4 into it, and put the reused-cable failure in the risk register (+0–24 h).
- **Load.** 154 kW is about 222 A against LLM 20 with an unknown main fuse. That is a question plus an exclusion: "Uppgradering av servis ingår ej".

**Posts (67,7 h):**

| Post | Mängd | h/enh | Tim |
|---|---|---|---|
| Demontering motorvärmaruttag | 14 | 0,3 | 4,2 |
| Polebox 270 S | 2 | 1,25 | 2,5 |
| Polebox 270 D | 6 | 1,75 | 10,5 |
| Stolptopp, kabelinföring | 8 | 0,5 | 4 |
| Witty Pro 11 kW | 14 | 1,0 | 14 |
| Gummikabel plint–box | 14 | 0,15 | 2,1 |
| Personskyddsbrytare 4-pol | 14 | 0,25 | 3,5 |
| 5G10 in existing ground conduit (chip: Sektionsdata El · E1414471 · 0,12 h/m) | 50 m | 0,12 | 6 |
| Isolationsmätning | 8 | 0,4 | 3,2 |
| LLM 20 | 1 | 3 | 3 |
| Inkoppling i central | 1 | 5 | 5 |
| Driftsättning | 14 | 0,3 | 4,2 |
| Märkning | 1 | 1,5 | 1,5 |
| Instruktioner | 1 | 0,5 | 0,5 |
| Genomgång | 1 | 1 | 1 |
| Bidragsunderlag | 1 | 2 | 2 |
| Avfall | 1 | 0,5 | 0,5 |

That is 4,8 h per laddpunkt.

**Other changes:**
- Drop the 0-hour rows for servicebil and fästmaterial. They are kronor items.
- Relabel the `priv` flags as "Notering".
- Delete all Volt comparison values.
- In the app, name the documents "Offertbeskrivning", "Materiallista 198", "Produktblad Witty Pro" and "Produktblad Polebox 270".

---

## 5. Content per project

### Kolven

**Questions.** Sista dag för frågor: 7 dec 2026 (AFB.23).
1. Nödbelysning och hänvisning: grundanbud eller option? (E-BSK s.5, 20; Bil.1 s.9)
2. Vem demonterar armaturer och kanalisation? Avser 196 st hela huset? (E-BSK s.16, 22; Miljöinv. s.4)
3. Kat6 hos EE eller MotorIT? (E-BSK s.20; AF s.7)
4. Vem kompletterar brand- och utrymningslarm? (BSB s.16–17; AF s.7)
5. Rör-handlingar och el-underlag för kyla och fläktluftsvärmare? (Anbudsformulär rad 12–16)
6. Hur redovisas kostnad per central och två optioner? (E-BSK s.5, 13)
7. "Ny elservice": gäller "Befintlig servis om 400A"? (AF s.7; E-BSK s.8)
8. Färdigdatum, arbetstider, avbrottsfönster för centralbyten och Tanka? (AF s.18; E-BSK s.12)
9. Ingår restaurangen? (E-BSK s.3; E-63F-01-1110)
10. VPS: 8 centraler eller 21 platser, och vem levererar VPS-centralen? (E-63-8-01; E-BSK s.12)
11. Inredning nybil B "enligt senare besked"? (E-63-01-1100)
12. E-61-01-1100 har fel titelblock, och AF:s datum stämmer inte. (AF s.4)

**Risks:**

| Risk | Range | Handling |
|---|---|---|
| Tanka: avbrott bara i samråd, kvällstid | +0–45 h | I kalkylen (2.4) + fråga 8 |
| 825 L1i, en etikett per armatur | −90/+150 h | I kalkylen |
| Fler centraler efter inventering | +0–120 h | Förbehåll |
| A1 byggs om för nya huvudledningar | +0–40 h | Förbehåll |
| Demontering hos EE, fler än 196 | +0–250 h | Fråga 2 |
| Kat6 hos EE | +0–150 h | Fråga 3 |
| Brandlarm hos EE | +0–300 h | Fråga 4 |
| VPS 21 platser | +0–72 h | Fråga 10 |
| Kvälls- och helgarbete utöver 12.2 | +130–520 h | Förbehåll |
| Restaurang | +0–40 h | Fråga 9 |
| Nybil B-inredning | +0–60 h | Förbehåll |
| EX-klassning | +0–30 h | Förbehåll |

**AF terms quoted:**
- "0,5 % av riktkostnaden för varje påbörjad vecka" (AFD.511), combined with no completion date in AFD.45. Förbehåll.
- "500 000 kronor för varje enskilt tillfälle" (AFD.3). Förbehåll.
- "Timpriser eller riktpriset ska inte indexregleras" (AFD.614).
- 50/50 sharing of over- and underrun (AFB.14).
- "samordningsansvar utan ersättning" (AFD.131). In the calc as 12.5.
- ÄTA under 10 % gives no extra time (AFD.46).
- Resor ersätts inte (AFD.613).
- Bygglov not granted (AFD.161).

**Missing documents (6):** Detalj E-60-6-01 · Kontrakt ("ej framtaget") · Rör-handlingar · SÖE-handlingar · Riskutredning brandfarlig vara/EX · readable enlinjeschema (Bilaga 2 s.2–9 has no text). "Definition av områden" is not missing but is shown as "bild, inte läsbar".

**Contradictions (11):** the blueprint's list. Reframe number 11 as "196 befintliga mot 1 554 nya: underlag för demontering".

**Poster utan ritning (24):** 2.1–2.6, 3.1, 3.3–3.5, 1.4, 7.5, 1.6, 11.1–11.6, 12.4–12.6.
- **Utanför timmar:** "Lifthyra (kronor, ert pris)" and "Resor och traktamente ersätts inte (AFD.613)".

**Anbud fields:**
- **Sheet Anbudsformulär:** Företag, Org.nr, Kontaktperson (from the company profile) · Riktpris = sum of the El row · Optioner i elhandling (A 42 h + B 27 h shown) · Kyla enl. Rör: "Ingår ej i el" · El till kyla: "Underlag saknas · fråga 5" · Fläktluftsvärmare: "Ingår ej i el" · Arvode UE / material / tillhandahållet % · Organisation, 9 roles with namn and kr/tim (profile) · Bilagor PIP, CV, APD.
- **Sheet Riktpris:** El for 7 areas (typed live) · Risker & möjligheter.
- **Extra:** kostnad per central (4 rows).

**Masking (pages the script shows):**
- **E-63F-01-1100 and E-63F-01-1110, E-63-01-1100:** title block x 5300–5580, y 2018–2181; Beställare box y 1933–2016; labels VOLVO, NISSAN, HERTZ, CARSPECT; legend "TILLHANDAHÅLLS AV BILIA".
- **E-BSK s.12, 5, 13, 20:** header, P:\ footer, Volvo/Nissan in the text.
- **AF s.15, 18, 19, 20:** header, PM and ombud names.
- **Bil.1 s.3:** header and footer.
- **E-61-01-1100, if shown:** keep the sheet-number field visible.
- **Filenames:** rename every "Bilia…" file, plus "ENTRÉPORTAL VOLVO" and "VÅTRUMSUPPSTÄLLNINGAR VOLVO".
- **Dates:** mask the original dates on any AF page that is shown.

### Ekorren

**Questions.** Sista dag: 18 dec 2026 (AFB.35).
1. Lokaler: central och huvudledning, eller full installation?
2. 6 eller 9 lokaler? (AF/El against the flat register)
3. Får vi syna befintlig kanalisation före anbud? (El 61; decides the ombyggnadstillägg)
4. Handdukstork: Haga eller Fern 7?
5. Brandskyddsbeskrivning saknas: krav i trapphus?
6. Servis för fler än 8 laddplatser? (El, laddplatser)
7. Deltider för lokaler och garage? (AFD.44)
8. Byggstart enligt AF eller tidsplan?
9. Belysning i källargångar: byts den helt? (E-3-01)

The old questions about A-ritningar, T1 and spis are deleted; the documents answer them.

**Risks:**
- Etappvite (quoted, "jämkas ej"): +0–160 h of catch-up crew. I kalkylen, through the week margin.
- Förseningsvite 0,5 % (quoted).
- AFD.512 25 000 kr (quoted). A process issue.
- Förskola i drift: +0–24 h. In the calc as 5.3.
- Kvarboende i övriga trapphus: +0–40 h. In the calc as 8.2.
- Kanalisation for liten: +0–330 h. Förbehåll + fråga 3.
- Lokaler: ±46 h. Fråga 2.
- Elnätsbolagets ledtid: 0 h. Förbehåll.
- Semester in etapp 2: handled in the bemanning.

**Poster utan ritning:** syn, rivning, byggström per etapp, provisorier kvarboende, håltagning (K-utlåtande), projektering, relationshandlingar, kvalitetsplan, provning per lgh and common, märkning, DoU, utbildning 4 h, 2 servicebesök, nätägare, arbetsledning, förskola. Ingår ej: avisering (the TE does it, AFD.263).

**Anbud fields:** Stambyte med lägenhetsrenovering kr (typed) · produktionsveckor E1–E4 and lokaler (filled) · Elektriker kr/tim · Påslag 8a % / 8b % (from the profile).

**Masking:**
- **El pages:** the header block (KV BAGGEN, TULEGATAN, FREJGATAN, handläggare) and the SharePoint footer.
- **AF:** PM name and e-mail, Teoge, MCK.
- **HSARK p6/p8, Kök Bad, K-utlåtande:** title blocks.
- **Data:** replace the street names, "Baggen", names, e-mails and org numbers in data.json.

### Fågeln

**Questions:**
1. Isolationsprotokoll?
2. Huvudsäkring and servis?
3. Stolpdiameter?
4. Typ A eller B?
5. Vem gräver?
6. Laddoperatör (CPOXEM520)?
7. Gäller offerten utan bidrag?
8. När kan centralen bli spänningslös?
9. Ryms 56 moduler?

**Risks:**
- Kabel underkänd: +0–24 h. Förbehåll.
- Servis: 0–8 h. Förbehåll.
- Ny laddcentral: +5–8 h. Fråga.
- Hållare passar inte: +0–4 h. Fråga.
- Bidrag nekas: förbehåll.
- Vinterarbete: +0–6 h.

**Missing documents:** situationsplan · isolationsprotokoll · servisdata · 270 D-blad.

**Poster utan ritning:** demontering, mätning, driftsättning/LLM, märkning, instruktioner, genomgång, bidragsunderlag, avfall. Ingår ej: grävning, servis, CPO-avtal.

**Offert fields:**
- Pris inkl. moms (typed)
- Giltighet 30 dagar
- Ingår / Ingår ej
- "Direkt mot beställaren, inkl. moms"
- Grant note: "Enligt offertbeskrivningen kan föreningen få bidrag från Naturvårdsverket, upp till 144 450 kr inkl. moms (50 %). Föreningen söker bidraget själv, och det är inte garanterat."

**Masking:**
- **Description:** the BRF name and address.
- **Materiallista:** customer block, contact, Volt's reference person, footer, and the kronor summary.
- **Product sheets:** nothing to mask.

---

## 6. Copy

### Prototype strings that must change

| Prototype | Change to |
|---|---|
| "Filerna kunde inte läsas i prototypen…", "Prototypen läser bara…" | "Filerna kunde inte läsas. Kontrollera att det är PDF, Excel eller Word." |
| "I verktyget …" toasts; "kommer snart"; "Foto och röst kommer" | Delete |
| [DATUM] [NAMN] [TITEL] [TELEFON] [E-POST] [ORG.NR] [TOTALENTREPRENÖR] [KONTAKTPERSON] [PRIS] [Ange …] [ADRESS] [KUND] | Values from the company profile, or labelled inputs |
| "Baggen: ca 150 h hos konstruktör"; meeting and 7 697 231 strings; seeded "Daniel, platsbesök"; `vv` 7,7 Mkr; Fågeln 231 120 | Delete |
| "70 poster i 9 avsnitt" | Real counts per project ("80 poster i 12 moment") |
| Home header "Nytt projekt" | Hide on Home |
| List column "Beräknat … kr" | "Timmar" |
| "Utkast" on every project | Kolven "Under kalkyl", Ekorren "Frågor skickade", Fågeln "Klar att skicka" |
| "Lägg på era priser…", "4 förbehåll saknar pris", "Lärt av Volt · Inga regler än", "Saknar pris", "Offert från konstruktör", "Projektering via konstruktör ingår inte i timmarna" | Delete |
| "estims schablon", "Tid (estims schablon)", "Antagen av estim" | "Tid per enhet" with the norm chip; "Antagen · bedömd, står inte i underlaget" |
| "Prissatt med schablon" | "Mängd saknas · räknas utanför totalen" |
| Column "Säkerhet" | "Status" |
| "63 av 82 lägenheter är antagna eftersom A-ritningarna saknas" | "82 lägenheter · rumstyper ur A-ritningarna" (after the recount) |
| "Inte genomgångna: Administrativa föreskrifter…" | Delete |
| "19 nov 2025 (AFB.35)" and the other deadlines | Shifted dates |
| Signature "För Volt Vision" | Depends on the tenant decision (open point 1) |

### New strings

**Drawing viewer:**
- Title: "E-63F-01-1100 · Belysning plan 10 · A0+ 1:100"
- Toolbar: "Anpassa", "Teckenförklaring", "Alla beteckningar"
- Presets: "Serviceverkstad", "Plåtverkstad", "Försäljning", "Lager"
- Chips: "L1i 825 · Räknad" and "1 · 19 · Förslag"
- Tooltip, Räknad: "Räknat ur ritningens text."
- Tooltip, Förslag: "Beteckningen kan betyda flera saker. Granska innan du använder antalet."
- Link to the calc: "Post 6.1 · 825 st × 0,55 h = 453,8 h"
- Buttons: "Godkänn antalet" / "Godkänt av dig"
- Selection: "168 av 825 i vyn"
- Unreadable sheet: "Bladet saknar läsbar text. Antalen är inte räknade."
- Legend source: "Armaturförteckning · Bilaga 1 s. 3"

**Risk register:**
- Columns: "Risk · Källa · Timmar · Hantering · Poster"
- Handling values: "I kalkylen", "Förbehåll", "Fråga"
- Block heading: "Villkor i AF"
- Quote label: "Citat ur AF s. 19"
- Range format: "+0–45 h"
- Summary: "Utöver kalkylen: +130 till +1 777 h"

**Checklist:**
- Heading: "Poster utan ritning"
- Sub-line: "Det som inte syns på ritningen men ska med."
- States: "Med i kalkylen · 2.4", "Saknas i kalkylen", "Ingår ej enligt underlaget", "Utanför timmar"

**Export:**
- Button: "Exportera"
- Options: "Kalkyl (Excel)", "Anbudsformulär i beställarens format", "Frågor till beställaren (Word)", "Anbud (PDF)" (for Fågeln: "Offert (PDF)")
- Preview: "Förhandsvisning"
- Toast: "Anbudsformulär_Kolven.xlsx är nedladdad."

**Password page:**
- Logo, then "Logga in", "Lösenord", button "Logga in"
- Error: "Fel lösenord. Försök igen."

---

## 7. Demo-day risks and rehearsal

**Risks:**
- **Tenant brand.** The prototype shows the Volt Vision logo and signs "För Volt Vision", and the audience is a large competitor. Decide tonight between Volt Vision as the pilot tenant or estim branding only. Either way, the company profile must hold real names, org nr and rates, because there can be no placeholders.
- **Dates that contradict the masks.** Original 2025 dates sit on AF pages behind the shifted deadlines. Mask them, and never click the date chips.
- **Folder drop.** Dragging a folder means sharing the whole screen. Test Chrome's directory drop. Fallback: click the drop zone and pick the folder.
- **Deep zoom on a 13" machine.** Use tiles. Test 825 boxes plus the A0 image at 1440×900. Hand-check all 168 Serviceverkstad boxes against the image; one wrong box is worse than no viewer.
- **Typing live.** Swedish keyboard. Put the 7 riktpris numbers on a card. The field should format thousands as you type.

**Rehearsal checklist:**
- [ ] **Backup recording:** the full run at 1440×900, saved on the desktop and on a USB stick. A second laptop is ready.
- [ ] **Offline build:** local preview with fonts (Outfit), tiles and images bundled. Test with wifi off.
- [ ] **Reset:** a hidden shortcut or `?reset` that gives Kolven unread, Ekorren and Fågeln read, clean review state, and a filled company profile.
- [ ] **Screen:** Chrome zoom 100 %, fullscreen (⌃⌘F), clean profile with no extensions or autofill, bookmarks bar hidden.
- [ ] **Interruptions:** Focus mode on; Slack, Mail and Messages quit; screen sleep off; charger in; desktop icons hidden.
- [ ] **Desktop setup:** the Finder window with the "Bilhallen Kv. Kolven" folder (renamed files) sits next to the browser.
- [ ] **Timing:** three timed runs, each 15 minutes or less. Mark the lines to cut if over: the 9.8 beat and the checklist.
- [ ] **Q&A prep:**
  - "Is it live?" → "A prepared run on the same engine."
  - "Where do the times come from?" → Sektionsdata codes plus stated assessments. ATL in conversation only.
  - "Stiimo?" → They read drawings; we read the whole tender, the AF, the hours and the client's form.

**Open points for you:**
1. The tenant brand, as above.
2. Whether the Ekorren total of about 9 260 h is acceptable. If not, adjust only through seriefaktor and ombyggnadstillägg.
3. A visual recount of the HSARK type codes. Only the visible labels count, because the text layer holds labels that aren't drawn.

### Critical files for implementation
- /Users/ibrahimasfadai/.claude/projects/-Users-ibrahimasfadai-Documents-estim-v2-workspace/78f7efb7-018f-4b25-84bb-616283c9276b/tool-results/b55yg9kvn.txt (Kolven blueprint: boxes, counts, masking coordinates)
- /Users/ibrahimasfadai/Documents/estim-v2/workspace/private/pricebook/wikells-contractor-v1.json (Sektionsdata codes and h/enh for the chips)
- /private/tmp/claude-501/s/897359175604/scratchpad/art/data.json (Ekorren obj/tid/refs to rebuild and anonymise)
- /private/tmp/claude-501/s/897359175604/scratchpad/claude-0/a/00000000-0000-0000-0000-000000000000/scratchpad/artifact-files/34025e96-73d4-4a22-9c6e-410fcbeb7b2b/project/Main.dc.html (prototype posts, copy and logic to port)
- /Users/ibrahimasfadai/estim-os-data/projects/bilia-sodertalje/tender/EL/E-63F-01-1100.pdf (the drawing-viewer sheet)
