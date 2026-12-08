/**
 * Kolven documents: all 102 files of the tender. pages.length equals the pipeline page count.
 * Status per page: 'read' gave posts, 'info' read without calc impact, 'image' raster or outlined text.
 */
import type { Doc, PageInfo, PageStatus } from '../../types/bundle'
import { aDocs } from './docs-a'

const pg = (list: [PageStatus, string][]): PageInfo[] => list.map(([status, summary]) => ({ status, summary }))
const R = 'read' as const, I = 'info' as const, IMG = 'image' as const

const bsk = pg([
  [I, 'Försättsblad. Rambeskrivning el- och telesystem, förfrågningsunderlag ABT 06.'],
  [I, 'Innehåll och bilagor: armaturförteckning och enlinjeschema. Prickade ritningar ingår.'],
  [R, 'Orientering och omfattning: ca 9 500 m² på tre plan. Restaurang, Carspect och leveransverkstad ingår inte. Projektering ingår.'],
  [R, 'Synliga installationer i försäljningsytor byts. Alla armaturer på plan 1 och 2 byts till LED. Magicad, Febdok, platsbesök före anbud.'],
  [R, 'Discipliner i EE. Optioner: matning av apparatskåp på entresolen och hänvisningsarmaturer redovisas separat.'],
  [R, 'Gränsdragning: håltagning upp till 30 mm i EE. Förberedande installationer för andra entreprenörer.'],
  [R, 'Förberedande installationer, samordning, miljökrav. Kanaler i aluminium, halogenfritt material.'],
  [R, 'Materiel och utbyten. Ny elnisch i serviceverkstaden. Befintlig servis 400 A och mätanordning behålls.'],
  [I, 'Sektionering, ledningssystem, kablar i utrymningsväg, platsutrustning och kapslingsklasser.'],
  [R, 'Kanalisation: golvboxar med ingjutningsdetaljer, spårning i BE, 20 % reserv, infällt i försäljningsytor.'],
  [R, 'Kanaler och uttagsstavar, vitlackerad kabelränna i försäljning, rör i platta till golvboxar.'],
  [R, 'Elkraft: omläggning av grupper, VPS-stationer, 4 laddare 11 kW. Tanka-datorn får inte bli spänningslös. Ny nisch för A1J, pentry plan 2.'],
  [R, 'Centraler: 20 timmar inventering, A1F, A1J och A1P byts, kostnad per central redovisas separat. A1D säkras upp till 63 A.'],
  [R, 'Reservgrupper, gruppcentraler, huvudledningar AXQJ/FXQJ/EXQJ, gruppledningar EQLQ, spänningsfall.'],
  [R, 'Jordfelsbrytare typ A 30 mA. Uttag IP44 i verkstad, 2-vägs 300 ÖFG, antal enligt prickade ritningar.'],
  [R, 'Belysning: LED, infällt i verkstad, spotlights i skena i försäljning. Befintliga armaturer byts. Doslock, fasadskyltar via A1A.'],
  [R, 'Plejd i försäljning, all programmering ingår, förregling mot inbrottslarm, nattlås, DALI-buss.'],
  [R, 'Styrning och luxnivåer: verkstad 1 000/500 lux, försäljning 500 lux, lager 300 lux. Miljöbelysning via relä.'],
  [R, 'Luxnivåer för kontor, trapphus, pentry och möten. Elrum får handstrålkastare med nöddrift.'],
  [R, 'Hänvisningsskyltar 60 min enligt brandskisser. RWC-larm, RJ45 vid LB-aggregat, Kat6, potentialutjämning.'],
  [I, 'Skyddsutjämning, skenor med 5 reserver. Undermätning bara för BBR-krav.'],
  [R, 'Demontering ingår i annan entreprenad, EE gör spänningslöst och märker. Tillfällig anslutning till Tanka. Märkning.'],
  [I, 'Märkning av centraler, huvudledningar och gruppledningar. Gruppförteckning.'],
  [R, 'Skyltar och varningsskyltar. Kontroll: samtliga system provas, samordnad provning.'],
  [R, 'Provningar och mätningar. Nödbelysning provas i skarpt läge en timme.'],
  [R, 'Injustering. Bygghandlingar, enlinjescheman, kabellistor och armaturförteckning.'],
  [R, 'Bygghandlingar för elkraft. Relationshandlingar, huvudledningsschema, gruppförteckningar på svenska och engelska.'],
  [R, 'Driftgenomgång 4 timmar. 4 servicebesök under 5 års garanti, termografering vid det fjärde.'],
])

const af = pg([
  [I, 'Försättsblad: totalentreprenad, ombyggnad Bilhallen Kolven, beställare Mälardalens Bil AB.'],
  [I, 'Innehållsförteckning.'],
  [I, 'Kontaktuppgifter och objekt: fullservicebilanläggning, adress och fastighetsbeteckning.'],
  [R, 'Förhandlad upphandling, totalentreprenad, självkostnad med riktpris och 50/50-delning. Kontrakt ej framtaget.'],
  [R, 'Frågor senast 10 arbetsdagar före sista anbudsdag. Båda flikarna i anbudsformuläret fylls i. Anbud senast 21 dec 2026.'],
  [I, 'Uteslutningsgrunder och prövning av anbud.'],
  [R, 'Sidoentreprenörer: samordningsansvar utan ersättning. Larm, fasadskyltar, lyftar, ny elservice, datanät.'],
  [R, 'Verksamheten pågår under hela projektet. Bygglov ännu inte beviljat.'],
  [I, 'Kontrollplan enligt PBL, kontrollansvarig inte utsedd. Arbetsmiljöansvar, BAS-P.'],
  [I, 'BAS-U, CE-märkning, fabrikat eller likvärdigt, kvalitets- och miljöledning.'],
  [R, 'Skydd och arbetsmiljö. Störande arbeten och håltagning i samråd med beställaren.'],
  [I, 'Ordningsregler, heta arbeten, avfall och slutrengöring.'],
  [I, 'Anslutning till befintlig installation, kvalitets- och miljöplan.'],
  [R, 'ÄTA riktprisjusterande. Bygghandlingar granskas 10 arbetsdagar. Relationshandlingar senast 2 veckor före slutbesiktning.'],
  [R, 'Samordnad provning. Vite vid byte av namngiven nyckelperson.'],
  [R, 'Nyckelpersoner, projekteringsmöten leds av entreprenören, byggmöten varannan vecka.'],
  [I, 'Personalliggare, underentreprenörer, beställarens kontroll, samordning, dagbok.'],
  [R, 'Tidplan, igångsättning omgående. Färdigställande utan datum. ÄTA under 10 % ger ingen tidsförlängning.'],
  [R, 'Vite vid försening 0,5 % av riktkostnaden per påbörjad vecka. Försäkring.'],
  [R, 'ROT-försäkring, brandskyddsansvar. Resor ersätts inte, ingen indexreglering.'],
  [R, 'Produktionsanpassad besiktning, slutbesiktning anmäls 12 veckor före.'],
  [I, 'Garantibesiktning efter fem år, efterbesiktning på entreprenörens bekostnad, hävning, tvist.'],
  [R, 'Bodar delas med sidoentreprenörer, inget utrymme i byggnaden. Byggström i mån av befintlig effekt.'],
  [R, 'Utsättning. Befintliga inbrotts- och brandlarm ska fungera under entreprenadtiden.'],
  [R, 'Avbrott i mediaförsörjning ska förhindras. Håltagning inom egen entreprenad.'],
  [I, 'Väderskydd, snöröjning, avfallshantering och slutrengöring.'],
])

const bil1 = pg([
  [I, 'Försättsblad, armaturförteckning.'],
  [I, 'Beteckningssystem: L, N, K, montagesätt och piktogram.'],
  [R, 'L1i Sky OP 595×595 42 W DALI i verkstäder. L2 Liteline IP65. L3k spotlight i skena i försäljning och restaurang.'],
  [R, 'L4k spotlight svart. L5i Pleiad G4 i kontor. L6i Cube DS i livingroom, levereras av verksamheten.'],
  [R, 'L7 trapphus och korridor, L8v WC, L9 Allfive i lager och däckhotell.'],
  [R, 'L10t pentry och möten, L11t omklädning, L12t förråd och datarum.'],
  [R, 'L13t UC och elrum, L14s korridor plan 2, L15p pendel kontor 2 100 ÖFG.'],
  [R, 'L16t EX-armatur, L17v bastu. KS1 kontaktskena DALI vit.'],
  [R, 'KS2 kontaktskena svart. N1 och N2 hänvisning, omfattning enligt brandskyddsbeskrivningen.'],
])

const bil2 = pg([
  [R, 'Försättsblad, preliminärt enlinjeschema för A1J.'],
  ...Array.from({ length: 8 }, (_, i): [PageStatus, string] => [IMG, `Enlinjeschema A1J, blad ${i + 1}. Texten är vektorgrafik och går inte att söka i.`]),
])

const bsb = pg([
  [I, 'Försättsblad, brandskyddsbeskrivning förfrågningsunderlag.'],
  [I, 'Projektinformation och bilagor.'],
  [I, 'Innehållsförteckning.'],
  [I, 'Innehållsförteckning, forts.'],
  [R, 'Inledning: restaurangen på övre plan drivs också av beställaren. Carspect och Sverull har egna lokaler.'],
  [I, 'Byggnadsbeskrivning och dimensioneringsmetod.'],
  [I, 'Byggnadsklass Br2 och personantal per lokal.'],
  [R, 'Brandfarlig vara: EX-klassad utrustning i rum för spillolja och spolarvätska om inte riskutredning anger annat.'],
  [I, 'Utrymning från Sverull och källarplan, gångavstånd.'],
  [R, 'Utrymning för personer med nedsatt rörelseförmåga, dörrautomatik.'],
  [R, 'Nödöppning, nattlås förreglat över väsentlig funktion.'],
  [I, 'Luftbehandling och kablar, brandsektioner.'],
  [I, 'Brandteknisk klass på avskiljande konstruktioner, storkök.'],
  [I, 'Schakt för ventilation, el och rör.'],
  [R, 'Utrymningsskyltar: nya ska vara genomlysta och lysa minst 60 minuter vid strömbortfall.'],
  [R, 'Brand- och utrymningslarm ska ses över och kompletteras. Brandlarmscentralen flyttas till trapphuset vid restaurangen.'],
  [R, 'Utrymningslarmet kompletteras för hörbarhet, optiska larmdon i publika WC.'],
  [I, 'Restaurangen: inga ändringar. Brandsläckare och inomhusbrandposter.'],
  [I, 'Luftbehandling, brand- och brandgasspjäll.'],
  [I, 'Uppvärmning och räddningstjänstens insats.'],
  [I, 'Brandskydd under byggtiden.'],
  [R, 'Kontrollpunkter, bland annat utrymningsskyltarnas nödström 60 minuter.'],
  [IMG, 'Brandskiss bottenplan, A3. Skyltning och brandceller.'],
  [IMG, 'Brandskiss överplan, A3. Pentry, omklädning, entresol, EX-rum.'],
])

const miljo = pg([
  [I, 'Försättsblad, miljö- och materialinventering inför ombyggnad.'],
  [I, 'Innehåll och lagstiftning.'],
  [R, 'Fastighet och omfattning: bara verkstadsdelen är inventerad.'],
  [R, 'Besiktningsutlåtande: inga asbest- eller PCB-fynd. Elinstallationer av blandad ålder.'],
  [R, 'Rivningsplan: 196 armaturer och 392 lysrör som farligt avfall, elcentraler som elavfall.'],
  [I, 'Asbest och bly: inga misstänkta material.'],
  [R, 'Kvicksilver: lysrör och lågenergilampor.'],
  [R, 'Elavfall: elcentraler och 196 armaturer, producentansvar.'],
  [I, 'Radioaktiva produkter, PAH, PCB: inga fynd.'],
  [I, 'Freoner och PVC.'],
  [I, 'Flamskyddsmedel: inga fynd.'],
  [I, 'Dokumentredovisning för rivningsentreprenören.'],
  [I, 'Bildbilaga: fasad och allmänna utrymmen.'],
  [I, 'Bildbilaga: verkstad och WC-grupp.'],
  [I, 'Bildbilaga: ventilation och avlopp.'],
  [I, 'Bildbilaga: infart och styrdon från 80-talet.'],
  [IMG, 'Bildbilaga, sista sidan.'],
])

const etapp = pg([
  [R, 'Översikt över 11 etappytor: F1–F3, V1–V3, L1, P1–P2 och R1–R2.'],
  [R, 'Juli: R1 pågår.'],
  [R, 'Augusti: F1 och V1 pågår, R1 klar.'],
  [R, 'September: R2, F1, V1, L1 och F3 pågår.'],
  [R, 'Oktober: F1, V2, V3 och L1 pågår.'],
  [R, 'November: P1, P2, F2, V2 och V3 pågår.'],
  [R, 'December: P1 och F2 pågår.'],
  [R, 'Januari: F2 pågår, övriga ytor klara.'],
])

type DrawingSpec = [id: string, code: string, title: string, scale: string, size: string, status: PageStatus, summary: string]
const DRAWINGS: DrawingSpec[] = [
  ['e-60-4-01', 'E-60-4-01', 'Uppställning VPS', '1:10', 'A1', R, 'Uppställning av VPS-station: rör till central och skåp, trådstege, höjder.'],
  ['e-61-01-1100', 'E-61-01-1100', 'Kanalisation plan 10', '1:100', 'A0+', R, 'Kanalisation bottenplan: 18 golvboxar, 5 uttagsstavar, 16 armaturskenor AS 70 på 5 100 ÖFG, stegar. Titelblocket anger fel bladnummer.'],
  ['e-61-01-1110', 'E-61-01-1110', 'Kanalisation plan 11', '1:100', 'A0+', I, 'Kanalisation överplan: tomrör för nätverk och huvudkanalisation till apparatskåp på entresolen.'],
  ['e-63-01-1090', 'E-63-01-1090', 'Kraft plan 09', '1:100', 'A0+', R, 'Kraft källarplan: huvudledningar från elrummet, FXQJ 4x25/16 och EXQJ 4x10/10.'],
  ['e-63-01-1100', 'E-63-01-1100', 'Kraft plan 10', '1:100', 'A0+', R, 'Kraft bottenplan: 4 laddpunkter, 25 uttag på elrulle, 21 VPS-platser, dörrautomatik, fasadskyltar.'],
  ['e-63-01-1110', 'E-63-01-1110', 'Kraft plan 11', '1:100', 'A0+', R, 'Kraft överplan: pentry, A1P, apparatskåp AS01 och AS02 på entresolen.'],
  ['e-63-8-01', 'E-63-8-01', 'Huvudledningsschema', '', 'A1', R, 'Huvudledningsschema: inkommande servis, A1J med VPS-1 till VPS-8, apparatskåp AS01/AS02.'],
  ['e-63f-01-1090', 'E-63F-01-1090', 'Belysning plan 09', '1:100', 'A0+', R, 'Belysning källarplan: 11 armaturer i UC, elrum och trapphus.'],
  ['e-63f-01-1100', 'E-63F-01-1100', 'Belysning plan 10', '1:100', 'A0+', R, 'Belysning bottenplan: 825 L1i, 290 L3k, 42 kontaktskenor och övriga armaturer.'],
  ['e-63f-01-1110', 'E-63F-01-1110', 'Belysning plan 11', '1:100', 'A0+', R, 'Belysning överplan: kontor, omklädning, korridor. 8 L3k ritade i restaurangen.'],
  ['e-64-01-1100', 'E-64-01-1100', 'Allmän tele plan 10', '1:100', 'A0+', R, 'Allmän tele bottenplan: RWC-larm i två RWC.'],
]

export const docs: Doc[] = [
  { id: 'bsk', name: 'Rambeskrivning el och tele (E-BSK)', short: 'E-BSK', group: 'EL', type: 'Teknisk beskrivning el', file: 'E-BSK.pdf', kind: 'pdf', view: 'page', relevant: true, pages: bsk },
  { id: 'hf', name: 'Handlingsförteckning el', short: 'E-HF', group: 'EL', type: 'Handlingsförteckning', file: 'E-HF.pdf', kind: 'pdf', view: 'page', relevant: true,
    pages: pg([[I, 'E-handlingsförteckning: beskrivning, 2 bilagor och 11 ritningar, alla daterade 2025-04-25.']]) },
  { id: 'bil1', name: 'Armaturförteckning (E-Bilaga 1)', short: 'Bilaga 1', group: 'EL', type: 'Armaturförteckning', file: 'E-Bilaga 1.pdf', kind: 'pdf', view: 'page', relevant: true, pages: bil1 },
  { id: 'bil2', name: 'Preliminärt enlinjeschema A1J (E-Bilaga 2)', short: 'Bilaga 2', group: 'EL', type: 'Enlinjeschema', file: 'E-Bilaga 2.pdf', kind: 'pdf', view: 'page', relevant: true, pages: bil2 },
  ...DRAWINGS.map(([id, code, title, scale, size, status, summary]): Doc => ({
    id, name: `${code} ${title}`, short: code, group: 'EL', type: 'Ritning', file: `${code}.pdf`, kind: 'pdf', view: 'deepzoom', relevant: true,
    pages: pg([[status, summary]]), sheet: { code, title, ...(scale ? { scale } : {}), size },
  })),
  { id: 'af', name: 'Administrativa föreskrifter', short: 'AF', group: 'AF', type: 'Administrativa föreskrifter', file: 'AF-del Bilhallen Kolven (250519).pdf', kind: 'pdf', view: 'page', relevant: true, pages: af },
  { id: 'form', name: 'Anbudsformulär och riktpris', short: 'Anbudsformulär', group: 'Övriga', type: 'Anbudsformulär', file: 'Anbudsformulär Bilhallen Kolven (250519).xlsx', kind: 'xlsx', view: 'table', relevant: true,
    pages: pg([[R, 'Två flikar: anbudsformulär med optioner, arvoden och organisation, och riktpris per sju områden. Beloppen fylls i av anbudsgivaren.']]) },
  { id: 'bsb', name: 'Brandskyddsbeskrivning', short: 'BSB', group: 'Övriga', type: 'Brandskyddsbeskrivning', file: 'Bilhallen Kolven Brandskyddsbeskrivning FU (1).pdf', kind: 'pdf', view: 'page', relevant: true, pages: bsb },
  { id: 'omr', name: 'Definition av områden', short: 'Områden', group: 'Övriga', type: 'Områdesindelning', file: 'Definition av områden - Bilhallen Kolven (250519).pdf', kind: 'pdf', view: 'page', relevant: true,
    pages: pg([[IMG, 'Plan med riktprisområdena på bottenplanen. Bilden saknar text, områdena är avlästa visuellt.']]) },
  { id: 'miljo', name: 'Miljö- och materialinventering', short: 'Miljöinventering', group: 'Övriga', type: 'Miljöinventering', file: 'Miljö- Och materialinventering Bilhallen Kolven.pdf', kind: 'pdf', view: 'page', relevant: true, pages: miljo },
  { id: 'etapp', name: 'Utkast etappindelning', short: 'Etappindelning', group: 'Övriga', type: 'Etappindelning', file: 'Utkast etappindelning - Bilhallen Kolven (250519).pdf', kind: 'pdf', view: 'page', relevant: true, pages: etapp },
  ...aDocs.map((a): Doc => ({
    id: a.id, name: a.name, short: a.short, group: 'A', type: a.type, file: a.file, kind: 'pdf', view: 'page', relevant: false,
    pages: a.pages.map((summary) => ({ status: 'info' as const, summary })),
  })),
]
