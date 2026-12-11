/**
 * BRF Fågeln – laddboxar. 14 laddpunkter på 8 befintliga stolpar, offert direkt till föreningen.
 * Source: offertbeskrivning (docx, 2 p), materiallista 198 (1 p), produktblad Witty Pro (2 p) and Polebox 270 (1 p).
 * Hours only. The grant is quoted verbatim in anbud.sections[bidrag].quote, without amounts.
 * Quotes are checked against public/b/fageln/lines/<doc>.json with `bun src/projects/fageln/check.ts`.
 */
import type { FileEntry, Post, ProjectBundle, Ref } from '../../types/bundle'
import files from './gen/files.json'
import elOrd from './gen/el-ord.json'

// ---------- refs (verbatim quotes, after anonymisation) ----------
const B = (p: number, q: string, label?: string): Ref => ({ d: 'besk', p, q, ...(label ? { label } : {}) })
const M = (q: string): Ref => ({ d: 'mat', p: 1, q })
const W = (q: string, p = 1): Ref => ({ d: 'witty', p, q })
const PB = (q: string): Ref => ({ d: 'pole', p: 1, q })

const R = {
  // offertbeskrivning s. 1
  omfattar: B(1, 'Arbetet omfattar komplett installation av 14 st Hager Witty Pro laddboxar (11 kW, 3-fas)'),
  ersatts: B(1, 'De tidigare motorvärmaruttagen demonteras och ersätts av nya laddboxar'),
  kablageMojligt: B(1, 'tekniskt möjligt återanvänds befintligt kablage'),
  elsak: B(1, 'Installationen utförs enligt gällande Elsäkerhetsverkets föreskrifter (ELSÄK-FS)'),
  demontering: B(1, 'Demontering av befintliga motorvärmaruttag'),
  stolpar: B(1, 'Förberedelse och anpassning av befintliga stolpar för montage av Hager Witty Pro'),
  leverans: B(1, 'Leverans och installation av 14 st Hager Witty Pro 11 kW laddboxar'),
  aterbruk: B(1, 'Återanvändning av befintliga kablar där skick, dimensionering och isolationsvärden tillåter'),
  nyKabel: B(1, 'Vid behov ny kabeldragning'),
  inkoppling: B(1, 'Inkoppling i befintlig elcentral inklusive säkringar och jordfelsbrytare (typ B)'),
  typB: B(1, 'jordfelsbrytare (typ B)'),
  driftsattning: B(1, 'Funktionstest, driftsättning och dokumentation'),
  genomgang: B(1, 'Genomgång av anläggningen med kund efter färdigställande'),
  matLaddbox: B(1, 'Laddboxar: Hager Witty Pro 11 kW (3-fas)'),
  ingaStolpar: B(1, 'Stolpar: Befintliga stolpar återanvänds – inga nya ingår'),
  stolptoppar: B(1, 'Stolptoppar: Nya som är anpassade till laddboxarna'),
  kablage: B(1, 'Kablage: Befintligt kablage återanvänds där det är möjligt och uppfyller gällande krav'),
  ipklass: B(1, 'Allt nytt material är typgodkänt och anpassat för utomhusbruk (IP-klassat)'),
  behorig: B(1, 'Samtliga arbeten utförs av auktoriserad elinstallatör'),
  markning: B(1, 'Gruppförteckning och märkning av samtliga laddpunkter'),
  instruktioner: B(1, 'Drifts- och användarinstruktioner för Hager Witty Pro'),
  garanti: B(1, '2 års garanti på arbete samt tillverkarens garanti på material'),
  // offertbeskrivning s. 2
  kostnad: B(2, 'Arbetskostnad: (ink. moms)'),
  bidrag: B(2, 'Stödet uppgår normalt till 50 % av totalkostnaden för laddinfrastruktur'),
  stod: B(2, 'Projektet kan berättiga till investeringsstöd via Naturvårdsverket'),
  underlag: B(2, 'Projektet kan berättiga till investeringsstöd via Naturvårdsverket.'),
  klar: B(2, 'Anläggningen levereras färdig, testad och klar för användning'),
  // materiallista 198
  mWitty: M('Laddbox witty pro 11kW T2S LLM'),
  mRcd: M('PERSONSKYDDSBR C16A 30MA A 6KA4-POL'),
  m270S: M('LADDBOXHÅLLARE 270 S'),
  m270D: M('LADDBOXHÅLLARE 270 D'),
  mLlm: M('LLM 20 EVCS FÖRBEREDD FÖR CPOXEM520'),
  m5g10: M('ACEFLEX PURE 5G10 KAPAD'),
  mAvfall: M('Avfallshantering'),
  mProjekt: M('Installation av 14 st laddboxar på stolpe'),
  mForfallo: M('11.12.2026'),
  // produktblad Witty Pro
  wModell: W('XVL122CLM'),
  wText: W('Laddbox witty pro. 1x22kW. 6, 5m fast kabel. Kompatibel med LLM.'),
  wKrets: W('Nej'),
  wHojd: W('370 mm'),
  // produktblad Polebox 270
  pTitel: PB('NEXT GREEN – POLEBOX 270 S'),
  pRor: PB('montage på Ø 60 mm stolprör'),
  pWittyOne: PB('Hager Witty one'),
  pHalbild: PB('Passar laddboxar med maximal hålbild 270 mm bred samt 430 mm hög'),
  pGummi: PB('fördelningsplinten i Polebox ansluts sedan laddboxen med gummikabel'),
  pPlint: PB('Polebox har en monterad fördelningsplint för upp till 2 x 5G25'),
  pRorKabel: PB('är avsedd för matning av elkabel inuti stolpröret'),
  pDin: PB('RCCB/RCBO/MCB/ Överspänningsskydd (4 moduler)'),
}

// ---------- sections and posts (17 posts, 67,7 h) ----------
const sections = [
  { k: '1', name: 'Demontering, stolpar och hållare', scope: 'Demontering av motorvärmaruttagen, anpassning av 8 befintliga stolpar och montage av 2 enkla och 6 dubbla laddboxhållare Polebox 270.' },
  { k: '2', name: 'Laddboxar', scope: 'Montage av 14 laddboxar Hager Witty Pro 11 kW med Typ 2-uttag, anslutna med gummikabel från fördelningsplinten.' },
  { k: '3', name: 'Matning, skydd och lastbalansering', scope: '14 personskyddsbrytare, 50 m ny kabel 5G10, isolationsmätning av befintlig kabel, lastbalansering LLM 20 och inkoppling i befintlig elcentral.' },
  { k: '4', name: 'Driftsättning, dokumentation och bidrag', scope: 'Funktionstest och driftsättning per laddbox, gruppförteckning och märkning, instruktioner, genomgång med föreningen och underlag till bidragsansökan.' },
  { k: '5', name: 'Avfall', scope: 'Bortforsling av gamla motorvärmaruttag och emballage.' },
]

const posts: Post[] = [
  {
    nr: '1.1', sec: '1', name: 'Demontering av befintliga motorvärmaruttag', q: 14, unit: 'st', t: 0.3, lvl: 'A',
    basis: 'Antaget ett uttag per laddpunkt. Beskrivningen säger att uttagen demonteras men inte hur många de är. Tid bedömd: losstagning, säker frånkoppling och bortforsling till container.',
    ingar: 'Frånkoppling, demontering och isolering av kvarvarande ledare.',
    refs: [R.demontering, R.ersatts], noDrawing: true,
  },
  {
    nr: '1.2', sec: '1', name: 'Laddboxhållare Polebox 270 S, enkel, på befintlig stolpe', q: 2, unit: 'st', t: 1.25, lvl: 'B',
    basis: 'Tid bedömd: montage på stolprör, anslutning av matande kabel i fördelningsplinten och montage av DIN-skena.',
    note: 'Hållaren kräver stolprör Ø 60 mm. Stolparnas diameter står inte i underlaget.',
    refs: [R.m270S, R.pTitel, R.pRor], qtyRefs: [R.m270S],
  },
  {
    nr: '1.3', sec: '1', name: 'Laddboxhållare Polebox 270 D, dubbel, på befintlig stolpe', q: 6, unit: 'st', t: 1.75, lvl: 'B',
    basis: 'Tid bedömd som 270 S plus en extra laddbox att förbereda och ansluta i plinten.',
    note: 'Produktblad för 270 D saknas. Bladet i underlaget gäller bara 270 S.',
    refs: [R.m270D, R.pTitel], qtyRefs: [R.m270D],
  },
  {
    nr: '1.4', sec: '1', name: 'Anpassning av stolprör och kabelinföring', q: 8, unit: 'st', t: 0.5, lvl: 'R',
    basis: 'En per stolpe. 2 enkla och 6 dubbla hållare ger 8 stolpar. Tid bedömd: kapning av stolprör, kabelinföring och tätning.',
    refs: [R.stolpar, R.pRorKabel], qtyRefs: [R.m270S, R.m270D],
  },
  {
    nr: '2.1', sec: '2', name: 'Laddbox Hager Witty Pro 11 kW, Typ 2-uttag, LLM', q: 14, unit: 'st', t: 1.0, lvl: 'B',
    basis: 'Tid bedömd: montage i hållaren, anslutning och inställning av fas och effekt.',
    note: 'Produktbladet i underlaget gäller XVL122CLM, 22 kW med fast kabel, inte Witty Pro 11 kW.',
    refs: [R.mWitty, R.leverans, R.matLaddbox, R.wModell], qtyRefs: [R.mWitty],
  },
  {
    nr: '2.2', sec: '2', name: 'Gummikabel från fördelningsplint till laddbox', q: 14, unit: 'st', t: 0.15, lvl: 'R',
    basis: 'En per laddbox enligt Polebox-bladet. Tid bedömd för kapning, förläggning i hållaren och anslutning.',
    refs: [R.pGummi], qtyRefs: [R.mWitty],
  },
  {
    nr: '3.1', sec: '3', name: 'Personskyddsbrytare C16A 30 mA typ A, 4-pol', q: 14, unit: 'st', t: 0.25, lvl: 'B',
    basis: 'Tid bedömd: montage på DIN-skena och anslutning.',
    note: 'Materiallistan har typ A. Beskrivningen anger jordfelsbrytare typ B. Typ A räcker bara om laddboxen har inbyggt DC-skydd (6 mA).',
    refs: [R.mRcd, R.typB], qtyRefs: [R.mRcd],
  },
  {
    nr: '3.2', sec: '3', name: 'Ny kabel 5G10, indragning i befintligt rör', q: 50, unit: 'm', t: 0.12, lvl: 'B',
    basis: 'Tid bedömd: indragning av 5G10 i befintligt rör och anslutning i fördelningsplinten. Grävning ingår inte.',
    note: '50 m i materiallistan, kapad. Räcker till ett par stolpar. Övriga stolpar använder befintlig kabel om mätningen godkänns.',
    refs: [R.nyKabel, R.m5g10], qtyRefs: [R.m5g10],
  },
  {
    nr: '3.3', sec: '3', name: 'Isolationsmätning av befintlig kabel', q: 8, unit: 'st', t: 0.4, lvl: 'R',
    basis: 'Antaget en mätning per stolpe. 2 enkla och 6 dubbla hållare ger 8 stolpar. Tid bedömd för mätning och protokoll.',
    note: 'Kablarna återanvänds bara där isolationsvärdena tillåter. Mätprotokoll saknas.',
    refs: [R.aterbruk, R.kablage], qtyRefs: [R.m270S, R.m270D], noDrawing: true,
  },
  {
    nr: '3.4', sec: '3', name: 'Lastbalansering LLM 20 EVCS', q: 1, unit: 'st', t: 3, lvl: 'B',
    basis: 'Tid bedömd: montage i central, kommunikation till 14 laddboxar och inställning mot huvudsäkringen.',
    note: '14 × 11 kW = 154 kW, ungefär 222 A. Huvudsäkringen står inte i underlaget.',
    refs: [R.mLlm, R.omfattar], qtyRefs: [R.mLlm], noDrawing: true,
  },
  {
    nr: '3.5', sec: '3', name: 'Inkoppling i befintlig elcentral med säkringar', q: 1, unit: 'post', t: 5, lvl: 'A',
    basis: 'Bedömt. Centralens skick och lediga platser är okända. 14 fyrpoliga brytare tar 56 moduler.',
    refs: [R.inkoppling],
  },
  {
    nr: '4.1', sec: '4', name: 'Funktionstest och driftsättning per laddbox', q: 14, unit: 'st', t: 0.3, lvl: 'B',
    basis: 'Tid bedömd: provladdning, kontroll av lastbalansering och dokumentation per laddbox.',
    refs: [R.driftsattning, R.klar], qtyRefs: [R.mWitty], noDrawing: true,
  },
  {
    nr: '4.2', sec: '4', name: 'Gruppförteckning och märkning av laddpunkter', q: 1, unit: 'post', t: 1.5, lvl: 'B',
    basis: 'Tid bedömd för 14 laddpunkter och 14 nya grupper.',
    refs: [R.markning], noDrawing: true,
  },
  {
    nr: '4.3', sec: '4', name: 'Drift- och användarinstruktioner', q: 1, unit: 'post', t: 0.5, lvl: 'B',
    basis: 'Tid bedömd: sammanställning av tillverkarens instruktioner.',
    refs: [R.instruktioner], noDrawing: true,
  },
  {
    nr: '4.4', sec: '4', name: 'Genomgång av anläggningen med föreningen', q: 1, unit: 'post', t: 1, lvl: 'B',
    basis: 'Tid bedömd: en genomgång på plats efter färdigställande.',
    refs: [R.genomgang], noDrawing: true,
  },
  {
    nr: '4.5', sec: '4', name: 'Underlag till bidragsansökan, Naturvårdsverket', q: 1, unit: 'post', t: 2, lvl: 'A',
    basis: 'Ingår inte i beskrivningen. Tid bedömd för produktdata, egenkontroll och fakturaunderlag till ansökan.',
    note: 'Underlaget anger inte vem som söker bidraget.',
    refs: [R.underlag], noDrawing: true,
  },
  {
    nr: '5.1', sec: '5', name: 'Avfallshantering', q: 1, unit: 'post', t: 0.5, lvl: 'B',
    basis: 'Tid bedömd: sortering och bortforsling av gamla motorvärmaruttag och emballage.',
    refs: [R.mAvfall], noDrawing: true,
  },
]

// ---------- docs ----------
const docs: ProjectBundle['docs'] = [
  {
    id: 'besk', name: 'Offertbeskrivning', short: 'Beskrivning', group: 'Beskrivning', type: 'Beskrivning av arbetet',
    file: 'Offertbeskrivning laddboxar.docx', kind: 'docx', view: 'page', relevant: true,
    pages: [
      { status: 'read', summary: 'Projektbeskrivning, arbetets omfattning, material och utförande, dokumentation och garanti.' },
      { status: 'read', summary: 'Bidrag från Naturvårdsverket och sammanfattning av arbetet.' },
    ],
  },
  {
    id: 'mat', name: 'Materiallista 198', short: 'Materiallista', group: 'Beskrivning', type: 'Materiallista med artikelrader',
    file: 'Materiallista 198.pdf', kind: 'pdf', view: 'page', relevant: true,
    pages: [
      { status: 'read', summary: 'Artikelrader: 14 Witty Pro, 14 personskyddsbrytare typ A, 2 enkla och 6 dubbla hållare, LLM 20 och 50 m 5G10.' },
    ],
  },
  {
    id: 'witty', name: 'Produktblad Witty Pro', short: 'Witty Pro', group: 'Produktblad', type: 'Produktblad laddbox',
    file: 'Produktblad Witty Pro.pdf', kind: 'pdf', view: 'page', relevant: true,
    pages: [
      { status: 'read', summary: 'Tekniska data för XVL122CLM, 22 kW med fast kabel. Materiallistan anger Witty Pro 11 kW med Typ 2-uttag.' },
      { status: 'info', summary: 'Material: plast.' },
    ],
  },
  {
    id: 'pole', name: 'Produktblad Polebox 270', short: 'Polebox 270', group: 'Produktblad', type: 'Produktblad laddboxhållare',
    file: 'Produktblad Polebox 270.pdf', kind: 'pdf', view: 'page', relevant: true,
    pages: [
      { status: 'read', summary: 'Polebox 270 S för stolprör Ø 60 mm, fördelningsplint och DIN-skena. Listar passande laddboxar, men inte Witty Pro.' },
    ],
  },
]

// ---------- the bundle ----------
const bundle: ProjectBundle = {
  elOrd,
  kravSrc: 'i beskrivningen',
  meta: {
    id: 'fageln',
    name: 'BRF Fågeln – laddboxar',
    client: 'BRF Fågeln',
    kind: 'Laddinfrastruktur',
    deadline: '2026-12-11',
    contract: 'Direkt mot beställaren',
    role: 'Elentreprenör',
    status: 'Klar att skicka',
    kpi: { label: 'laddpunkter', count: 14 },
    addedAt: '2026-12-04T14:05:00',
  },
  files: files as FileEntry[],
  docs,
  sections,
  posts,
  settings: [
    { id: 'bem', label: 'Bemanning', items: [{ id: 'mont', label: 'Montörer', value: 2, unit: 'st', min: 1, max: 6, step: 1, help: '40 h per montör och vecka.' }] },
  ],
  crew: { mont: 2, hoursPerWeek: 40 },

  flags: [
    {
      id: 'f-rcd', kind: 'motstrid', title: 'Jordfelsbrytare typ B eller typ A',
      desc: 'Beskrivningen anger typ B, materiallistan har personskyddsbrytare typ A. Typ A räcker bara om laddboxen har inbyggt DC-skydd (6 mA), och det går inte att kontrollera eftersom produktbladet gäller en annan modell.',
      refs: [R.typB, R.mRcd, R.wModell], posts: ['3.1', '2.1'],
    },
    {
      id: 'f-blad', kind: 'motstrid', title: 'Produktbladet gäller en annan modell',
      desc: 'Bladet är för XVL122CLM, 22 kW med 6,5 m fast kabel. Beskrivningen och materiallistan anger Witty Pro 11 kW med Typ 2-uttag.',
      refs: [R.wText, R.mWitty, R.leverans], posts: ['2.1'],
    },
    {
      id: 'f-lista', kind: 'motstrid', title: 'Witty Pro saknas i hållarens lista',
      desc: 'Polebox 270 listar Hager Witty one men inte Witty Pro. Hålbilden får vara högst 270 × 430 mm.',
      refs: [R.pWittyOne, R.pHalbild, R.mWitty], posts: ['1.2', '1.3', '2.1'],
    },
    {
      id: 'f-last', kind: 'motstrid', title: '154 kW mot okänd huvudsäkring',
      desc: 'Beskrivningen lovar 11 kW per laddbox. 14 × 11 kW är 154 kW, ungefär 222 A. LLM 20 fördelar effekten, så varje laddbox får 11 kW bara om servisen räcker.',
      refs: [R.omfattar, R.mLlm], posts: ['3.4'],
    },
    {
      id: 'f-situation', kind: 'saknas', title: 'Situationsplan över parkeringen',
      desc: 'Stolparnas placering, avstånd till elcentralen och kabelvägar finns inte i underlaget. Kabellängder går inte att räkna.',
      refs: [R.nyKabel], posts: ['1.4', '3.2', '3.3'],
    },
    {
      id: 'f-isolation', kind: 'saknas', title: 'Isolationsprotokoll för befintlig kabel',
      desc: 'Kablarna ska återanvändas där isolationsvärdena tillåter, men inga värden finns.',
      refs: [R.aterbruk], posts: ['3.2', '3.3'],
    },
    {
      id: 'f-servis', kind: 'saknas', title: 'Servis och huvudsäkring',
      desc: 'Huvudsäkringen och servisens storlek anges inte. Lastbalanseringen ställs in mot dem.',
      refs: [R.mLlm], posts: ['3.4', '3.5'],
    },
    {
      id: 'f-270d', kind: 'saknas', title: 'Produktblad för Polebox 270 D',
      desc: 'Materiallistan har 6 dubbla hållare 270 D. Bladet i underlaget gäller bara 270 S.',
      refs: [R.m270D, R.pTitel], posts: ['1.3'],
    },
    {
      id: 'f-moms', kind: 'notering', title: 'Beloppen i beskrivningen är inklusive moms',
      desc: 'Arbets- och materialkostnad anges inklusive moms.',
      refs: [R.kostnad], posts: [],
    },
    {
      id: 'f-bidrag', kind: 'notering', title: 'Bidraget är inte garanterat',
      desc: 'Offerten anger att projektet kan ge stöd från Naturvårdsverket, normalt 50 %. Stödet är inte beviljat.',
      refs: [R.stod], posts: ['4.5'],
    },
  ],

  krav: [
    { id: 'k1', cat: 'Omfattning', status: 'kalkyl', text: 'Arbetet omfattar komplett installation av 14 st Hager Witty Pro laddboxar (11 kW, 3-fas) på befintliga stolpar.', refs: [R.omfattar], posts: ['2.1'] },
    { id: 'k2', cat: 'Omfattning', status: 'kalkyl', text: 'De tidigare motorvärmaruttagen demonteras och ersätts av nya laddboxar.', refs: [R.ersatts], posts: ['1.1'] },
    { id: 'k3', cat: 'Omfattning', status: 'fraga', text: 'Där det är tekniskt möjligt återanvänds befintligt kablage.', refs: [R.kablageMojligt], posts: ['3.2', '3.3'] },
    { id: 'k4', cat: 'Utförande', status: 'info', text: 'Installationen utförs enligt gällande Elsäkerhetsverkets föreskrifter (ELSÄK-FS) samt SS 436 40 00 – Elinstallationsreglerna.', refs: [R.elsak] },
    { id: 'k5', cat: 'Omfattning', status: 'kalkyl', text: 'Demontering av befintliga motorvärmaruttag.', refs: [R.demontering], posts: ['1.1'] },
    { id: 'k6', cat: 'Omfattning', status: 'kalkyl', text: 'Förberedelse och anpassning av befintliga stolpar för montage av Hager Witty Pro-laddboxar.', refs: [R.stolpar], posts: ['1.2', '1.3', '1.4'] },
    { id: 'k7', cat: 'Omfattning', status: 'kalkyl', text: 'Leverans och installation av 14 st Hager Witty Pro 11 kW laddboxar.', refs: [R.leverans], posts: ['2.1', '2.2'] },
    { id: 'k8', cat: 'Omfattning', status: 'fraga', text: 'Återanvändning av befintliga kablar där skick, dimensionering och isolationsvärden tillåter.', refs: [R.aterbruk], posts: ['3.3'] },
    { id: 'k9', cat: 'Omfattning', status: 'kalkyl', text: 'Vid behov ny kabeldragning.', refs: [R.nyKabel], posts: ['3.2'] },
    { id: 'k10', cat: 'Omfattning', status: 'fraga', text: 'Inkoppling i befintlig elcentral inklusive säkringar och jordfelsbrytare (typ B).', refs: [R.inkoppling], posts: ['3.1', '3.5'] },
    { id: 'k11', cat: 'Omfattning', status: 'kalkyl', text: 'Funktionstest, driftsättning och dokumentation.', refs: [R.driftsattning], posts: ['4.1'] },
    { id: 'k12', cat: 'Omfattning', status: 'kalkyl', text: 'Genomgång av anläggningen med kund efter färdigställande.', refs: [R.genomgang], posts: ['4.4'] },
    { id: 'k13', cat: 'Material', status: 'kalkyl', text: 'Laddboxar: Hager Witty Pro 11 kW (3-fas).', refs: [R.matLaddbox], posts: ['2.1'] },
    { id: 'k14', cat: 'Material', status: 'ej', text: 'Stolpar: Befintliga stolpar återanvänds – inga nya ingår.', refs: [R.ingaStolpar] },
    { id: 'k15', cat: 'Material', status: 'kalkyl', text: 'Stolptoppar: Nya som är anpassade till laddboxarna.', refs: [R.stolptoppar], posts: ['1.2', '1.3', '1.4'] },
    { id: 'k16', cat: 'Material', status: 'fraga', text: 'Kablage: Befintligt kablage återanvänds där det är möjligt och uppfyller gällande krav.', refs: [R.kablage], posts: ['3.3'] },
    { id: 'k17', cat: 'Material', status: 'info', text: 'Allt nytt material är typgodkänt och anpassat för utomhusbruk (IP-klassat).', refs: [R.ipklass] },
    { id: 'k18', cat: 'Utförande', status: 'info', text: 'Samtliga arbeten utförs av auktoriserad elinstallatör.', refs: [R.behorig] },
    { id: 'k19', cat: 'Dokumentation', status: 'kalkyl', text: 'Gruppförteckning och märkning av samtliga laddpunkter.', refs: [R.markning], posts: ['4.2'] },
    { id: 'k20', cat: 'Dokumentation', status: 'kalkyl', text: 'Drifts- och användarinstruktioner för Hager Witty Pro.', refs: [R.instruktioner], posts: ['4.3'] },
    { id: 'k21', cat: 'Garanti', status: 'info', text: '2 års garanti på arbete samt tillverkarens garanti på material.', refs: [R.garanti] },
    { id: 'k22', cat: 'Bidrag', status: 'kalkyl', text: 'Projektet kan ge investeringsstöd från Naturvårdsverket, normalt 50 % av totalkostnaden.', refs: [R.bidrag], posts: ['4.5'] },
    { id: 'k23', cat: 'Omfattning', status: 'kalkyl', text: 'Anläggningen levereras färdig, testad och klar för användning.', refs: [R.klar], posts: ['4.1'] },
  ],

  checklist: [
    { id: 'c1', label: 'Demontering av motorvärmaruttag', state: 'med', posts: ['1.1'], refs: [R.demontering] },
    { id: 'c2', label: 'Isolationsmätning av befintlig kabel', state: 'med', posts: ['3.3'], refs: [R.aterbruk] },
    { id: 'c3', label: 'Lastbalansering och driftsättning', state: 'med', posts: ['3.4', '4.1'], refs: [R.mLlm, R.driftsattning] },
    { id: 'c4', label: 'Gruppförteckning och märkning', state: 'med', posts: ['4.2'], refs: [R.markning] },
    { id: 'c5', label: 'Drift- och användarinstruktioner', state: 'med', posts: ['4.3'], refs: [R.instruktioner] },
    { id: 'c6', label: 'Genomgång med föreningen', state: 'med', posts: ['4.4'], refs: [R.genomgang] },
    { id: 'c7', label: 'Underlag till bidragsansökan', state: 'med', posts: ['4.5'], refs: [R.underlag] },
    { id: 'c8', label: 'Avfallshantering', state: 'med', posts: ['5.1'], refs: [R.mAvfall] },
    { id: 'c9', label: 'Ny laddcentral om brytarna inte ryms', state: 'utanfor', note: '+5–8 h', posts: ['3.5'], refs: [R.inkoppling] },
    { id: 'c10', label: 'Grävning och återställning av mark', state: 'ingarej', note: 'Nämns inte i beskrivningen. Ny kabeldragning vid behov ingår.', refs: [R.nyKabel] },
    { id: 'c11', label: 'Uppgradering av servis', state: 'ingarej', note: 'Servis och huvudsäkring nämns inte i underlaget. Inkoppling sker i befintlig elcentral.', refs: [R.inkoppling] },
    { id: 'c12', label: 'Avtal med laddoperatör (CPO)', state: 'ingarej', refs: [R.mLlm] },
  ],

  tables: [
    {
      id: 'mangder', title: 'Mängder i projektet', note: 'Ingen situationsplan. Placering och avstånd är antagna.',
      cols: [
        { k: 'what', label: 'Mängd' },
        { k: 'n', label: 'Antal', num: true, w: 90 },
        { k: 'unit', label: 'Enhet', w: 70 },
        { k: 'src', label: 'Källa' },
        { k: 'used', label: 'Används i', w: 140 },
      ],
      rows: [
        { id: 'laddpunkter', lvl: 'B', cells: { what: 'Laddpunkter', n: 14, unit: 'st', src: 'Beskrivningen och materiallistan', used: '2.1, 2.2, 3.1, 4.1' }, refs: [R.leverans, R.mWitty], posts: ['2.1', '2.2', '3.1', '4.1'] },
        { id: 'stolpar', lvl: 'R', cells: { what: 'Stolpar', n: 8, unit: 'st', src: '2 enkla och 6 dubbla hållare', used: '1.4, 3.3' }, refs: [R.m270S, R.m270D], posts: ['1.4', '3.3'] },
        { id: 'enkla', lvl: 'B', cells: { what: 'Hållare Polebox 270 S', n: 2, unit: 'st', src: 'Materiallistan', used: '1.2' }, refs: [R.m270S], posts: ['1.2'] },
        { id: 'dubbla', lvl: 'B', cells: { what: 'Hållare Polebox 270 D', n: 6, unit: 'st', src: 'Materiallistan', used: '1.3' }, refs: [R.m270D], posts: ['1.3'] },
        { id: 'mvu', lvl: 'A', cells: { what: 'Motorvärmaruttag', n: 14, unit: 'st', src: 'Antaget ett per laddpunkt', used: '1.1' }, refs: [R.demontering], posts: ['1.1'] },
        { id: 'kabel', lvl: 'B', cells: { what: 'Ny kabel 5G10', n: 50, unit: 'm', src: 'Materiallistan, kapad', used: '3.2' }, refs: [R.m5g10], posts: ['3.2'] },
        { id: 'effekt', lvl: 'R', cells: { what: 'Effekt, alla laddboxar samtidigt', n: 154, unit: 'kW', src: '14 × 11 kW', used: '3.4' }, refs: [R.omfattar], posts: ['3.4'] },
        { id: 'strom', lvl: 'R', cells: { what: 'Ström vid 400 V', n: 222, unit: 'A', src: '154 kW / (√3 × 400 V)', used: '3.4' }, refs: [R.omfattar], posts: ['3.4'] },
        { id: 'moduler', lvl: 'R', cells: { what: 'Moduler för personskyddsbrytare', n: 56, unit: 'st', src: '14 fyrpoliga brytare × 4', used: '3.1, 3.5' }, refs: [R.mRcd], posts: ['3.1', '3.5'] },
      ],
    },
    {
      id: 'stolplista', title: 'Stolpar och hållare', note: 'Antal hållare ur materiallistan. Vilken stolpe som får dubbel hållare framgår inte.',
      cols: [
        { k: 'stolpe', label: 'Stolpe', w: 80 },
        { k: 'hallare', label: 'Hållare' },
        { k: 'boxar', label: 'Laddboxar', num: true, w: 100 },
        { k: 'mvu', label: 'Motorvärmaruttag', num: true, w: 150 },
        { k: 'kabel', label: 'Kabel' },
      ],
      rows: Array.from({ length: 8 }, (_, i) => {
        const dbl = i < 6
        return {
          id: `s${i + 1}`, lvl: 'B' as const,
          cells: { stolpe: `S${i + 1}`, hallare: dbl ? 'Polebox 270 D, dubbel' : 'Polebox 270 S, enkel', boxar: dbl ? 2 : 1, mvu: dbl ? 2 : 1, kabel: 'Befintlig där möjligt, annars ny 5G10' },
          refs: [dbl ? R.m270D : R.m270S, R.kablage], posts: dbl ? ['1.3', '1.4', '3.3'] : ['1.2', '1.4', '3.3'],
        }
      }),
    },
  ],

  products: [
    {
      id: 'witty', code: '2701146', name: 'Laddbox Witty Pro 11 kW, Typ 2-uttag, LLM', maker: 'Hager', enr: '2701146', q: 14, unit: 'st', lvl: 'B',
      data: '11 kW · 3-fas · Typ 2-uttag · lastbalansering. Bladet i underlaget gäller XVL122CLM, 22 kW med fast kabel.',
      refs: [R.mWitty, R.wModell, R.wText], posts: ['2.1'],
    },
    {
      id: 'pole-s', code: '2480365', name: 'Laddboxhållare Polebox 270 S, enkel', maker: 'Next Green', enr: '2480365', q: 2, unit: 'st', lvl: 'B',
      data: 'Stolprör Ø 60 mm · IP44 · DIN-skena 4 moduler · fördelningsplint upp till 2 × 5G25',
      refs: [R.pTitel, R.pRor, R.pPlint, R.m270S], posts: ['1.2'],
    },
    {
      id: 'pole-d', code: '2700070', name: 'Laddboxhållare Polebox 270 D, dubbel', maker: 'Next Green', enr: '2700070', q: 6, unit: 'st', lvl: 'B',
      data: 'Två laddboxar per hållare. Produktblad saknas i underlaget.',
      refs: [R.m270D], posts: ['1.3'],
    },
  ],

  overview: {
    lead: '14 laddboxar Witty Pro på 8 befintliga stolpar, offert direkt till föreningen. Fyra uppgifter går isär, bland annat jordfelsbrytarens typ och produktbladet.',
    scopeIn: [
      'Demontering av motorvärmaruttagen',
      'Polebox 270 på 8 befintliga stolpar, 2 enkla och 6 dubbla',
      '14 Witty Pro 11 kW med lastbalansering LLM 20',
      'Personskyddsbrytare och inkoppling i befintlig central',
      '50 m ny kabel 5G10 och isolationsmätning av befintlig kabel',
      'Driftsättning, märkning, instruktioner och genomgång',
      'Underlag till bidragsansökan',
    ],
    scopeOut: [
      'Grävning, schakt och återställning av mark',
      'Uppgradering av servis och huvudsäkring',
      'Avtal med laddoperatör och betallösning',
      'Nya stolpar',
      'Bidragsansökan, som föreningen gör själv',
    ],
  },

  reading: {
    rows: [
      { label: 'Offertbeskrivning laddboxar.docx', pages: 2 },
      { label: 'Materiallista 198.pdf', pages: 1 },
      { label: 'Produktblad Witty Pro.pdf', pages: 2 },
      { label: 'Produktblad Polebox 270.pdf', pages: 1 },
    ],
    steps: [
      'Hittar projektuppgifter',
      'Läser offertbeskrivningen · 23 leveranskrav',
      'Jämför materiallistan med beskrivningen',
      'Kontrollerar produktbladen mot materiallistan',
      'Bygger kalkylen · 17 poster i 5 moment',
      'Kopplar varje post till sin källa',
    ],
    summary: [
      '4 filer · 6 sidor',
      '14 laddpunkter på 8 stolpar',
      '4 uppgifter går isär',
      '4 uppgifter saknas',
      '9 frågor till föreningen',
    ],
  },

  fill: [
    { k: 'name', label: 'Projekt', value: 'BRF Fågeln – laddboxar', src: R.mProjekt, srcLabel: 'Materiallista 198 · Märke' },
    { k: 'client', label: 'Beställare', value: 'BRF Fågeln', srcLabel: 'Mappens namn' },
    { k: 'kind', label: 'Arbete', value: 'Installation av 14 laddboxar på befintliga stolpar', src: R.omfattar, srcLabel: 'Offertbeskrivning s. 1' },
    { k: 'deadline', label: 'Offerten giltig till', value: '11 dec 2026', src: R.mForfallo, srcLabel: 'Materiallista 198 · Förfallodatum 11.12.2026' },
    { k: 'role', label: 'Er roll', value: 'Direkt mot beställaren', srcLabel: 'Bedömt: offerten ställs direkt till föreningen' },
  ],

  anbud: {
    title: 'Offert',
    docTitle: 'Offert laddboxar',
    recipient: 'BRF Fågeln',
    sections: [
      {
        id: 'pris', title: 'Pris', intro: 'Direkt mot beställaren. Fast pris inklusive moms.',
        fields: [
          { id: 'pris', label: 'Pris inkl. moms', kind: 'price', unit: 'kr', hours: 67.7, help: 'Föreningen betalar moms, så priset anges inklusive moms.' },
          { id: 'giltighet', label: 'Giltighet', kind: 'readonly', value: '30 dagar' },
        ],
      },
      {
        id: 'ingar', title: 'Ingår',
        lines: [
          'Demontering av befintliga motorvärmaruttag.',
          'Anpassning av 8 befintliga stolpar och montage av 2 enkla och 6 dubbla laddboxhållare Polebox 270.',
          'Leverans och montage av 14 laddboxar Hager Witty Pro 11 kW med Typ 2-uttag.',
          '14 personskyddsbrytare och inkoppling i befintlig elcentral.',
          'Lastbalansering LLM 20 för alla laddpunkter.',
          '50 m ny kabel 5G10 och isolationsmätning av befintlig kabel vid varje stolpe.',
          'Funktionstest, driftsättning, gruppförteckning och märkning.',
          'Drift- och användarinstruktioner och genomgång med föreningen.',
          'Underlag till föreningens bidragsansökan.',
          'Bortforsling av gamla uttag och emballage.',
        ],
      },
      {
        id: 'ingarej', title: 'Ingår ej',
        lines: [
          'Grävning, schakt och återställning av mark.',
          'Uppgradering av servis eller huvudsäkring hos nätägaren.',
          'Avtal med laddoperatör, abonnemang och betallösning.',
          'Nya stolpar.',
          'Ny kabel utöver 50 m 5G10. Regleras efter isolationsmätningen.',
        ],
      },
      {
        id: 'forbehall', title: 'Förbehåll',
        lines: [
          'Befintlig kabel återanvänds där isolationsmätningen godkänns.',
          'Jordfelsskydd typ A förutsätter att laddboxen har inbyggt DC-skydd (6 mA). Annars krävs typ B.',
          'Inkopplingen förutsätter att den befintliga centralen rymmer 14 fyrpoliga personskyddsbrytare.',
          'Laddeffekten begränsas av fastighetens huvudsäkring genom lastbalanseringen.',
          'Stolparna har stolprör Ø 60 mm.',
          'Priset gäller oavsett om bidraget beviljas.',
        ],
      },
      {
        id: 'bidrag', title: 'Bidrag från Naturvårdsverket',
        intro: 'Enligt offertbeskrivningen kan föreningen få bidrag från Naturvårdsverket. Föreningen söker bidraget själv, och det är inte garanterat.',
        quote: { text: R.bidrag.q!, ref: { ...R.bidrag, label: 'Offertbeskrivning s. 2' } },
      },
      {
        id: 'avsandare', title: 'Anbudsgivare',
        fields: [
          { id: 'foretag', label: 'Företag', kind: 'text' },
          { id: 'orgnr', label: 'Org.nr', kind: 'text' },
          { id: 'kontakt', label: 'Kontaktperson', kind: 'text' },
          { id: 'telefon', label: 'Telefon', kind: 'text' },
          { id: 'epost', label: 'E-post', kind: 'text' },
        ],
      },
    ],
    exports: ['xlsx-calc'],
  },

  copy: {
    kravTitle: 'leveranskrav i beskrivningen',
    perUnit: 'laddpunkt',
    perUnitPlural: 'laddpunkter',
    anbSub: 'BRF Fågeln · 14 laddpunkter på 8 befintliga stolpar',
    exportPdf: 'Offert (PDF)',
  },

  search: { suggest: ['laddbox', 'kabel', 'jordfelsbrytare', 'stolp', 'moms', 'bidrag', 'Witty', 'LLM'] },
}

export default bundle
