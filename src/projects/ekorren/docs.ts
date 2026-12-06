// Documents of Kv. Ekorren as they open in the app. Page counts follow pipeline/projects/ekorren.json.
import type { Doc, PageInfo, PageStatus } from '../../types/bundle'

const pg = (status: PageStatus, summary: string): PageInfo => ({ status, summary })
const r = (s: string) => pg('read', s)
const i = (s: string) => pg('info', s)

const EL: PageInfo[] = [
  i('Försättsblad. Rambeskrivning el- och telesystem, förfrågningsunderlag.'),
  i('Innehållsförteckning.'),
  r('Orientering om objektet: 82 lägenheter, 6 lokaler, garage med 53 platser, fyra trapphus.'),
  r('Entreprenadens omfattning. Ritningar över befintliga installationer saknas enligt beskrivningen.'),
  r('Allmänt: provisoriska installationer, elavbrott, kontakter med nätägaren.'),
  r('Samordning och elleverans: ny servisledning dimensionerad för elbilsladdning.'),
  r('Skyltning, kvalitetsplan och egenkontroll. Allmänna bestämmelser hänvisar till brandskyddsbeskrivning och typrumsbeskrivning.'),
  r('61 Kanalisation: befintlig kanalisation får nyttjas om den räcker. All håltagning ingår. Tomrör för solceller.'),
  r('63 Elkraft: serviscentraler, gruppcentraler i elrum, tvättstuga, lägenheter, lokaler och garage. Mätning.'),
  r('63.BC Huvudledningar 3x20A, städuttag i trapphus, tvättstuga, CEE-uttag och fasaduttag.'),
  r('Lägenheter: wc/dusch med badrumsskåp, golvvärme och handdukstork. Kök med uttag. Garage med 8 laddplatser.'),
  r('63.F Belysning i trapphus, garage, källargångar, tvättstuga och tekniska utrymmen.'),
  r('Belysning i lägenheter: dimmer i vardagsrum, L5 i badrum, L1 och L2 i kök, lamputtag i övriga rum.'),
  r('63.H Elvärme och 63.J motordrift: golvvärme 80 W/m², matning till fläktar, hiss, fjärrvärme och dörrautomatik.'),
  r('64 Telesystem: brandvarnare med 10-årsbatteri. Tele och kabel-TV behålls.'),
  r('66 Spänningsutjämning: potentialutjämningsskena och inledningsskydd vid serviscentraler.'),
  r('BE Demontering och rivning: allt rivs, syn och protokoll före rivning.'),
  r('SB Kabelstegar och dosor.'),
  r('SBJ Kabelgenomföringar: all håltagning ingår, brandtätning utförs av el.'),
  r('SBQ Elinstallationsrör: halogenfria, klartextmärkta, dimension enligt SS 437 01 02.'),
  r('SC Kablar: RQ i rör, EXQJ eller FXQJ. FQ i rör eller EXQ-light i lägenheter.'),
  r('SE Dvärgbrytare 10 kA karakteristik C, jordfelsbrytare typ A 30 mA.'),
  r('SK Serviscentraler med reservgrupp för solceller och elbilsladdare.'),
  r('SKB Centraler: vitlackerad plåt, 30 % reserv, 3-fas mätarblock.'),
  r('SL Strömställare med storvipp, manöveromkopplare typ Kraus Naimer.'),
  r('SM Vägguttag och lamputtag: 2-vägs uttag, DCL med lampstickpropp.'),
  r('SN Armaturer och SP elvärme: handdukstork Somatherm Haga, värmekablar fotodokumenteras.'),
  r('Y Märkning av huvudledningar och fastighetsutrymmen.'),
  r('Märkning av centraler: gruppförteckningar och graverade skyltar.'),
  r('YH Kontroll och provning, samordnad funktionsprovning.'),
  r('YJ Bygghandlingar och relationshandlingar.'),
  r('YJL Drift- och underhållsinstruktioner.'),
  r('YK Utbildning, beräknad tidsåtgång 4 timmar. Två servicebesök under garantitiden.'),
]

const AF: PageInfo[] = [
  i('Försättsblad. Administrativa föreskrifter, totalentreprenad.'),
  i('Innehållsförteckning.'),
  r('AFA.1 Kontaktuppgifter, byggherre och beställare.'),
  r('AFA.2 Orientering: två huskroppar, fyra trapphus, förskola i drift, byggstart och evakueringstidplan.'),
  r('AFA.22–AFA.6 Läge, upphandlingsform, totalentreprenad, fast pris utan indexering.'),
  r('AFB.3 Förfrågningsunderlag och förteckning över handlingar. Frågor under anbudstiden.'),
  r('AFB.41–AFB.5 Anbudets innehåll, anbudstidens utgång och giltighetstid.'),
  r('AFB.6 Prövning. AFD.1 Omfattning, etapper och ändringar i ABT 06.'),
  r('AFD.113–AFD.132 Ritningar från uppförandet är informationsritningar. Syn och arbetstider.'),
  r('AFD.133 Pågående drift: halva trapphus evakueras i etapp 1 och 2, kvarboende i övrig byggnad, förskola.'),
  r('AFD.15–AFD.18 Tillstånd, anmälningar och kontroll enligt PBL.'),
  r('AFD.183–AFD.22 Arbetsmiljö, CE-märkning, kvalitets- och miljöledning.'),
  r('AFD.225–AFD.24 ÄTA-arbeten ska beställas skriftligt. Bygghandlingar och relationshandlingar.'),
  r('AFD.26–AFD.31 Information till boende och beställarens organisation.'),
  r('AFD.32–AFD.33 Entreprenörens organisation och möten.'),
  r('AFD.333–AFD.35 Byggmöten, personalliggare och underentreprenörer.'),
  r('AFD.36–AFD.45 Samordning, tidplan, igångsättning och deltider per etapp, lokal och garage.'),
  r('AFD.46–AFD.532 Garanti fem år. Vite vid försening och etappvite per lägenhet som inte jämkas.'),
  r('AFD.54 Försäkringar.'),
  r('AFD.55–AFD.622 Brandskydd, avhjälpande, ersättning för ÄTA och betalningsplan.'),
  r('AFD.623–AFD.631 Förskott, fakturering och säkerhet.'),
  r('AFD.7 Besiktning efter varje etapp. AFD.9 Tvistelösning.'),
  r('AFG.1 Etablering och tillfällig el. Befintliga eluttag får inte användas.'),
  r('AFG.2–AFG.34 Inmätning, skydd av ledningar och egendom.'),
  i('AFG.34 Skydd mot buller.'),
  r('AFG.35–AFG.6 Damm, logistik, håltagning och brandcellsgränser.'),
  r('AFG.75–AFG.84 Väder, städning, avetablering. Flytt och evakuering via förupphandlad flyttfirma.'),
  r('Nyckelhantering, hyresgästval och kontaktperson för hyresgäster.'),
]

const BYGG: PageInfo[] = [
  i('Försättsblad. Rambeskrivning bygg och VVS.'),
  i('Innehållsförteckning.'),
  i('Allmänt och orientering.'),
  r('Omfattning, okulärbesiktning och bärverk. Håltagning i bjälklag enligt K-utlåtandet.'),
  i('4 Rumsbildande byggdelar.'),
  i('44.C Ytskikt på väggar.'),
  i('45–46 Hus- och rumskompletteringar.'),
  r('46.C Utrustning i kök och våtrum: vitvaror, spiskåpa.'),
  r('5 VA och VVS: tappvatten. Våtrum förbereds för tvättmaskin, kök för diskmaskin.'),
  i('53.B Avloppsvatten och köksutrustning.'),
  r('53.BC–57.B Dagvatten, värme och ventilation. Förberedelse för tvättmaskin per badrumstyp.'),
  r('Ventilation och 6 El-system: handdukstork och golvvärme enligt rambeskrivning el.'),
  i('B Demontering och rivning.'),
  i('BED.5 Rivning av VVS, målning.'),
  i('PGB Rörrenovering, YSC provning.'),
  i('YSK Teknisk dokumentation.'),
  i('YTC Provning och injustering av värme.'),
]

const ARM: PageInfo[] = [
  i('Försättsblad: Bilaga 1, armaturspecifikation.'),
  r('Armaturer L1–L3: kök och spegelskåp.'),
  r('Armaturer L4–L6: trapphus, badrum, källare och förråd.'),
]

const TYPRUM: PageInfo[] = [
  i('Hyresgästens val: bänkskivor i kök. Inget för el.'),
  i('Provkarta för väggkulörer. Inget för el.'),
  i('Golv: linoleum i kök, standardkulör och tillval. Inget för el.'),
  i('Kakel i kök. Inget för el.'),
  pg('none', 'Sidfot utan innehåll.'),
]

const PLAN: PageInfo[] = [
  r('Teckenförklaring för typkoderna: L antal rum, K kökstyp, B badrumstyp, W WC-typ, E enrumslägenhet.'),
  r('Plan 1: 12 lägenheter med typkod. Ett läge är markerat EJ LGH.'),
  r('Plan 2: 13 lägenheter med typkod.'),
  r('Plan 3: 13 lägenheter med typkod.'),
  r('Plan 4: 13 lägenheter med typkod.'),
  r('Plan 5: 11 lägenheter med typkod.'),
  r('Plan 6: 11 lägenheter med typkod.'),
  r('Vindsplan (7): 8 lägenheter med typkod, två fläktrum.'),
]

function kokbadPages(): PageInfo[] {
  // [first page, type, has a text sheet]; drawing-only pages follow their sheet
  const seq: [string, number][] = [
    ['K1', 2], ['K2', 2], ['K3', 2], ['K4', 1], ['K6', 1], ['K7', 1], ['K8', 2], ['K10', 2], ['K11', 2], ['K12', 1], ['K13', 2], ['K14', 2], ['K15', 2], ['K16', 1],
  ]
  const out: PageInfo[] = [r('Försättsblad: kök och trinett, badrum och WC.')]
  for (const [k, n] of seq) {
    out.push(r(`Kök typ ${k}: uppställning, elspis med ugn, kyl, frys, väggskåp för mikro och spiskåpa.`))
    if (n === 2) out.push(r(`Kök typ ${k}: planritning och uppställning.`))
  }
  out.push(r('Trinettkök typ T1: minikök Borö Trinett med belysning och uttag.'))
  const bad: [string, number][] = [['B1', 1], ['B2', 1], ['B3', 1], ['B4', 1], ['B5', 1], ['B7', 2], ['B8', 1], ['B9', 1], ['B10', 1], ['B11', 1], ['B12', 2], ['B13', 1]]
  for (const [k, n] of bad) {
    out.push(r(`Badrum typ ${k}: badrumsskåp med belysning och uttag, handdukstork Habo Fern 7, förberett för tvättmaskin.`))
    if (n === 2) out.push(r(`Badrum typ ${k}: planritning.`))
  }
  out.push(r('WC typ W1: belysning och uttag.'))
  out.push(r('WC typ W2: belysning och uttag.'))
  return out
}

export const DOCS: Doc[] = [
  { id: 'el', name: 'Rambeskrivning el- och telesystem', short: 'El', group: 'EL', type: 'Teknisk beskrivning el', file: 'Rambeskrivning el- och telesystem.pdf', kind: 'pdf', view: 'page', relevant: true, pages: EL },
  { id: 'af', name: 'Administrativa föreskrifter', short: 'AF', group: 'AF', type: 'Administrativa föreskrifter', file: 'Administrativa Föreskrifter Ekorren 2025-10-06.pdf', kind: 'pdf', view: 'page', relevant: true, pages: AF },
  { id: 'bygg', name: 'Rambeskrivning bygg och VVS', short: 'Bygg', group: 'Bygg', type: 'Rambeskrivning bygg', file: 'Rambeskrivning Ekorren 250918.pdf', kind: 'pdf', view: 'page', relevant: true, pages: BYGG },
  { id: 'arm', name: 'Armaturspecifikation', short: 'Armatur', group: 'EL', type: 'Bilaga 1 till el', file: 'Armaturspecifikation.pdf', kind: 'pdf', view: 'page', relevant: true, pages: ARM },
  { id: 'typrum', name: 'Typrumsbeskrivning hyresgästval', short: 'Typrum', group: 'Bygg', type: 'Hyresgästval', file: 'Typrumsbeskrivning Hyresgästval 2025-10-06.pdf', kind: 'pdf', view: 'page', relevant: false, pages: TYPRUM },
  { id: 'plan', name: 'Översiktsplan typer per plan', short: 'A-plan', group: 'A', type: 'A-ritning, typkoder per plan', file: '241209 ARK Ekorren 7 22 Översiktsplan typer per plan.pdf', kind: 'pdf', view: 'page', relevant: true, pages: PLAN },
  { id: 'kokbad', name: 'Uppställningar kök och bad', short: 'Kök Bad', group: 'A', type: 'A-ritning, kök, badrum och WC', file: '241209 ARK Ekorren 7 22 Kök Bad.pdf', kind: 'pdf', view: 'page', relevant: true, pages: kokbadPages() },
  { id: 'kut', name: 'K-utlåtande håltagningar i bjälklag', short: 'K-utlåtande', group: 'K', type: 'Konstruktionsutlåtande', file: 'K-Utlåtande håltagningar i bjälklag.pdf', kind: 'pdf', view: 'page', relevant: true, pages: [r('Bjälklag 180 mm med ingjutna rör. Tre hål per badrumsbjälklag går bra, sidodragningar i nytt undertak våningen under.')] },
  { id: 'form', name: 'Anbudsformulär', short: 'Anbudsformulär', group: 'AF', type: 'Anbudsformulär', file: 'Anbudsformulär Ekorren 250918.pdf', kind: 'pdf', view: 'page', relevant: true, pages: [r('Anbudssumma, produktionsveckor per etapp, á-prislista med elektriker kr/tim och påslag enligt ABT 06 kap 6 § 9 punkt 8a och 8b.'), i('A-priser för byggarbeten. Inget för el.')] },
  { id: 'flytt', name: 'Offert flytt och magasinering', short: 'Flytt', group: 'Övriga', type: 'Offert från flyttfirma', file: 'Offerterbjudande Ekorren 22 & 7 (1).pdf', kind: 'pdf', view: 'page', relevant: false, pages: [i('Flyttfirmans offert på flytt inför stambytet, 74 lägenheter i storleksklasser. Inget för el.'), i('Magasinering och villkor. Inget för el.')] },
  { id: 'obj', name: 'Specifikation lägenheter och lokaler', short: 'Lägenheter', group: 'Övriga', type: 'Lägenhetsförteckning', file: 'Specifikation lägeheter och lokaler..xlsx', kind: 'xlsx', view: 'table', relevant: true, pages: [r('82 lägenheter och 9 lokaler med nummer, typ, yta, adress och plan.')] },
  { id: 'tid', name: 'Tidsplan etapper', short: 'Tidsplan', group: 'Övriga', type: 'Tidsplan, utflytt och återflytt', file: 'Tidsplan etapper Avisering.xlsx', kind: 'xlsx', view: 'table', relevant: true, pages: [r('Etapp 1–4 med utflytt och återflytt per lägenhet och port.')] },
  { id: 'e301', name: 'Originalritning E-3-01, nedre källarplan', short: 'E-3-01', group: 'Original', type: 'Originalritning el, skannad', file: 'E-3-01.pdf', kind: 'pdf', view: 'page', relevant: true, pages: [pg('image', 'Nedre källarplan, elanläggningar, från uppförandet. Skannad, utan text.')], sheet: { code: 'E-3-01', title: 'Nedre källarplan, elanläggningar', scale: '1:50' } },
]
