/**
 * Kolven: flags, requirements and the checklist "Poster utan ritning".
 * Quotes are verbatim from the anonymised text layer and checked by check.ts.
 */
import type { CheckItem, Flag, Krav, Post, Ref } from '../../types/bundle'

const F11 = 'e-63f-01-1100'
const F10 = 'e-63f-01-1110'
const K11 = 'e-63-01-1100'
const C11 = 'e-61-01-1100'
const FORM: Ref = { d: 'form', p: 1, label: 'Anbudsformulär rad 10–16' }

export const flags: Flag[] = [
  // Saknas (6)
  { id: 'fs1', kind: 'saknas', title: 'Detalj E-60-6-01', desc: 'Kanalisationsplanen hänvisar till detaljen för rör till VPS. Den finns inte i underlaget.', posts: ['5.7', '9.3'],
    refs: [{ d: C11, p: 1, q: 'DETALJ E-60-6-01' }] },
  { id: 'fs2', kind: 'saknas', title: 'Kontrakt', desc: 'AF anger kontraktet som ej framtaget. Arvoden och timpriser hänvisas dit.', posts: [],
    refs: [{ d: 'af', p: 4, q: 'Kontrakt – ej framtaget' }, { d: 'af', p: 20, q: 'Se kontrakt för entreprenörsarvode och timpriser.' }] },
  { id: 'fs3', kind: 'saknas', title: 'Rörhandlingar', desc: 'Formulärets optioner för kyla och fläktluftsvärmare hänvisar till rörhandlingar som inte finns i underlaget.', posts: [],
    refs: [FORM, { d: 'bsk', p: 6, q: 'Ytterligare installationer utöver nedan sammanställning kan förekomma i övriga' }] },
  { id: 'fs4', kind: 'saknas', title: 'SÖE-handlingar', desc: 'Strömförsörjning till SÖE och undermätning ingår, men styrentreprenadens handlingar finns inte.', posts: ['9.11'],
    refs: [{ d: 'bsk', p: 6, q: 'Strömförsörjning av transformatorer ingående i SÖE.' }, { d: 'bsk', p: 21, q: 'Omfattning av undermätning ska fastställas i detaljprojekteringsskedet' }] },
  { id: 'fs5', kind: 'saknas', title: 'Riskutredning brandfarlig vara', desc: 'Brandskyddsbeskrivningen kräver EX-klassad utrustning om inte en riskutredning anger annat. Utredningen finns inte.', posts: ['9.10', '6.9'],
    refs: [{ d: 'bsb', p: 8, q: 'ska vara EX-klassade om inte riskutredning anger annat' }, { d: 'bsk', p: 12, q: 'I EX-klassade utrymmen ska apparater i erforderlig EX-klass monteras' }] },
  { id: 'fs6', kind: 'saknas', title: 'Läsbart enlinjeschema för A1J', desc: 'Bilaga 2 blad 2–9 är vektorgrafik utan text. Schemat går att se men inte söka i.', posts: ['4.1', '1.3'],
    refs: [{ d: 'bsk', p: 12, q: 'Ett Preliminärt enlinjeschema för central A1J finns upprättat' }, { d: 'bil2', p: 2, label: 'Bilaga 2 s. 2' }] },
  // Motstrid (11)
  { id: 'fm1', kind: 'motstrid', title: 'Nödbelysning och hänvisning: grundomfattning eller option', desc: 'Samma sida räknar hänvisningsskyltar till entreprenaden och begär hänvisningsarmaturer som option.', posts: ['8.1', '8.2', 'B'],
    refs: [{ d: 'bsk', p: 5, q: 'Nödbelysning & hänvisningsskyltar' }, { d: 'bsk', p: 5, q: 'kostnad för hänvisningsarmaturer redovisas' }] },
  { id: 'fm2', kind: 'motstrid', title: 'AF anger fel datum på EL och brandskyddsbeskrivning', desc: 'AF daterar EL-handlingarna 2025-04-29 och brandskyddsbeskrivningen 2025-04-25. Handlingarna själva är daterade tvärtom.', posts: [],
    refs: [{ d: 'af', p: 4, q: 'c. EL enl. HF, dat 2025-04-29' }, { d: 'hf', p: 1, q: '2025-04-25' }, { d: 'af', p: 4, q: 'b. Brandskyddsbeskrivning, dat 2025-04-25' }, { d: 'bsb', p: 1, q: '2025-04-29' }] },
  { id: 'fm3', kind: 'motstrid', title: 'Ny elservice eller befintlig servis 400 A', desc: 'AF har ny elservice som sidoentreprenad. E-BSK säger att befintlig servis används.', posts: ['11.4'],
    refs: [{ d: 'af', p: 7, q: 'Ny elservice' }, { d: 'bsk', p: 8, q: 'Befintlig servis om 400A nyttjas.' }] },
  { id: 'fm4', kind: 'motstrid', title: 'Armaturer byts, men demontering ligger i annan entreprenad', desc: 'E-BSK s. 16 säger att entreprenaden byter armaturerna. s. 22 lägger demonteringen i annan entreprenad.', posts: ['3.2'],
    refs: [{ d: 'bsk', p: 16, q: 'byta ut befintliga armaturer till nya' }, { d: 'bsk', p: 22, q: '(ingår i annan entreprenad)' }] },
  { id: 'fm5', kind: 'motstrid', title: 'Restaurangen ingår inte, men 8 L3k är ritade där', desc: 'E-BSK undantar restaurangdelen. På E-63F-01-1110 står 8 spotlights i restaurangen, och Bilaga 1 nämner restaurang. De är inte medräknade.', posts: ['6.3'],
    refs: [{ d: 'bsk', p: 3, q: 'fördelat på restaurangdelen, Carspect samt Leveransverkstad tillhör' }, { d: F10, p: 1, sym: { codes: ['L3k'] }, label: 'E-63F-01-1110 · 8 L3k' }, { d: 'bil1', p: 3, q: 'restaurang.' }, { d: 'bsb', p: 5, q: 'Källarplan, restaurangen, lackeringen samt Carspect/Sverulls' }] },
  { id: 'fm6', kind: 'motstrid', title: 'E-61-01-1100 har fel titelblock', desc: 'Bladet visar kanalisation för bottenplanet men titelblocket anger E-61-01-1110, överplan.', posts: [],
    refs: [{ d: C11, p: 1, q: 'E-61-01-1110' }, { d: 'hf', p: 1, q: 'Kanalisation bottenplan plan 10' }] },
  { id: 'fm7', kind: 'motstrid', title: 'Kostnad per central och två optioner, men formuläret har en rad', desc: 'E-BSK begär kostnad per central och två optioner. Formuläret har en El-rad under Riktpris, en kolumn per område, och en rad Optioner i elhandling.', posts: ['4.1', '4.2', '4.3', '4.6', 'A', 'B'],
    refs: [{ d: 'bsk', p: 13, q: 'I anbud ska kostnad för respektive central redovisas separat.' }, { d: 'bsk', p: 5, q: 'redovisas separat som optioner' }, { d: 'form', p: 1, rows: ['Anbudsformulär!10'], label: 'Anbudsformulär rad 10' }, { d: 'form', p: 1, rows: ['Riktpris!21'], label: 'Riktpris rad 21, El' }] },
  { id: 'fm8', kind: 'motstrid', title: 'Kat6 i el eller datanät som sidoentreprenad', desc: 'E-BSK lägger ledningsnätet i Kat6 i elentreprenaden. AF listar datanät som sidoentreprenad.', posts: ['10.2'],
    refs: [{ d: 'bsk', p: 20, q: 'Ledningsnät av ska utgöras av Kat6' }, { d: 'af', p: 7, q: 'Datanät' }] },
  { id: 'fm9', kind: 'motstrid', title: 'VPS-central i BE eller från beställaren', desc: 'E-BSK säger att elcentralen i VPS-stationen ingår i BE. Förklaringen på kraftplanen säger att beställaren tillhandahåller den.', posts: ['9.2', '9.3'],
    refs: [{ d: 'bsk', p: 12, q: 'Elcentral i VPS-stationer ingår i BE.' }, { d: K11, p: 1, q: 'VPS - TILLHANDAHÅLLS AV' }] },
  { id: 'fm10', kind: 'motstrid', title: 'Apparatskåp LB02/03/05 i grundtexten men option på s. 5', desc: 'Matning av apparatskåpen på entresolen står som omfattning på s. 13 och är ritad, men s. 5 begär den som option.', posts: ['A'],
    refs: [{ d: 'bsk', p: 13, q: 'Aggregaten för LB02, LB03 och LB05 ska matas från nya apparatskåp' }, { d: 'bsk', p: 5, q: 'strömförsörjning av apparatskåp tillhörande VVS på' }] },
  { id: 'fm11', kind: 'motstrid', title: '196 befintliga mot 1 554 nya: underlag för demontering', desc: 'Miljöinventeringen räknar 196 armaturer, men den omfattar bara verkstadsdelen. Belysningsritningarna E-63F-01-1090, -1100 och -1110 har tillsammans 1 554 nya armaturer (egen räkning). Antalet att demontera är okänt.', posts: ['3.2', '6.1'],
    refs: [{ d: 'miljo', p: 5, q: '196 st' }, { d: 'miljo', p: 3, q: 'Verkstadsdel (enligt markering på ritning)' }, { d: F11, p: 1, sym: { codes: ['L1i'] } }] },
  // Noteringar
  { id: 'fn1', kind: 'notering', title: 'Definition av områden är en bild', desc: 'Planen är en bild utan textlager och visar sex områden på bottenplanen. Plan 2 finns bara i riktprisbladet i anbudsformuläret. Timmarna per område är fördelade efter rumsnamnen och markerade som antagna.', posts: [],
    refs: [{ d: 'omr', p: 1, label: 'Definition av områden' }] },
  { id: 'fn2', kind: 'notering', title: 'Platsbesök krävs före anbud', desc: 'E-BSK kräver att anbudsgivaren har gjort platsbesök.', posts: [],
    refs: [{ d: 'bsk', p: 4, q: 'Innan anbudsgivning ska anbudsgivare ha utfört platsbesök' }] },
]

export const krav: Krav[] = [
  { id: 'k1', cat: 'Omfattning', text: 'Projektering ingår, i Magicad med dimensionering i Febdok eller ELVIS.', status: 'kalkyl', posts: ['1.1', '1.2'], refs: [{ d: 'bsk', p: 3, q: 'I entreprenaden ingår att projektera och utföra kompletta' }, { d: 'bsk', p: 4, q: 'ska utföras i Febdok eller' }] },
  { id: 'k2', cat: 'Omfattning', text: 'Alla armaturer på plan 1 och 2, elrum och UC byts till LED.', status: 'kalkyl', posts: ['6.1', '6.7'], refs: [{ d: 'bsk', p: 4, q: 'Samtliga armaturer i ytor som tillhör' }] },
  { id: 'k3', cat: 'Omfattning', text: 'Restaurang, Carspect och leveransverkstad ingår inte.', status: 'ej', refs: [{ d: 'bsk', p: 3, q: 'fördelat på restaurangdelen, Carspect samt Leveransverkstad tillhör' }] },
  { id: 'k4', cat: 'Omfattning', text: 'Platsbesök före anbud.', status: 'info', refs: [{ d: 'bsk', p: 4, q: 'Innan anbudsgivning ska anbudsgivare ha utfört platsbesök' }] },
  { id: 'k5', cat: 'Omfattning', text: 'Matning av apparatskåp på entresolen och hänvisningsarmaturer redovisas som optioner.', status: 'kalkyl', posts: ['A', 'B'], refs: [{ d: 'bsk', p: 5, q: 'redovisas separat som optioner' }] },
  { id: 'k6', cat: 'Gränsdragning', text: 'Håltagning upp till 30 mm med brandtätning ingår. Större håltagning och spårning ingår i BE.', status: 'kalkyl', posts: ['3.4', '3.5'], refs: [{ d: 'bsk', p: 6, q: 'Håltagning upp till 30mm samt brandtätning' }, { d: 'bsk', p: 10, q: 'Spårning ingår i BE' }] },
  { id: 'k7', cat: 'Gränsdragning', text: 'Förberedande matningar till dörrautomatik, aggregat, avgasrullar, VPS, portar, nätverk, larm, SÖE och värmare.', status: 'kalkyl', posts: ['9.9', '9.11'], refs: [{ d: 'bsk', p: 6, q: 'Följande förberedande installationer för andra entreprenörer ingår i EE.' }] },
  { id: 'k8', cat: 'Gränsdragning', text: 'Demontering av installationer som inte återanvänds ligger i annan entreprenad.', status: 'fraga', posts: ['3.2'], refs: [{ d: 'bsk', p: 22, q: '(ingår i annan entreprenad)' }] },
  { id: 'k9', cat: 'Gränsdragning', text: 'Elcentral i VPS-stationer ingår i BE.', status: 'fraga', posts: ['9.2'], refs: [{ d: 'bsk', p: 12, q: 'Elcentral i VPS-stationer ingår i BE.' }] },
  { id: 'k10', cat: 'Kanalisation', text: 'Golvboxar med ingjutningsdetaljer. 20 % reservkapacitet.', status: 'kalkyl', posts: ['5.5'], refs: [{ d: 'bsk', p: 10, q: 'I entreprenaden ska golvboxar redovisade på ritningar ingå' }, { d: 'bsk', p: 10, q: 'Kanalisationen ska dimensioneras för 20% reservkapacitet.' }] },
  { id: 'k11', cat: 'Kanalisation', text: 'Kabelkanaler och uttagsstavar i aluminium, halogenfritt material.', status: 'info', refs: [{ d: 'bsk', p: 7, q: 'Kabelkanaler, uttagsstavar m.m. ska vara i aluminium' }] },
  { id: 'k12', cat: 'Kraft', text: 'Tanka-datorn får aldrig bli spänningslös. Tillfällig matning vid centralbyte.', status: 'kalkyl', posts: ['2.4'], refs: [{ d: 'bsk', p: 12, q: 'får ej under några omständigheter göras spänningslös' }] },
  { id: 'k13', cat: 'Kraft', text: 'Strömförsörjning av 4 elbilsladdare 11 kW. Laddboxarna levereras av verksamheten.', status: 'kalkyl', posts: ['9.1'], refs: [{ d: 'bsk', p: 12, q: 'strömförsörjning av 4st elbilsladdare 11kW ingå' }] },
  { id: 'k14', cat: 'Kraft', text: 'Omläggning av befintliga grupper som måste förlängas och flyttas.', status: 'kalkyl', posts: ['4.5'], refs: [{ d: 'bsk', p: 12, q: 'I anbud ingår omläggning av befintliga grupper som måste förlängas och flyttas' }] },
  { id: 'k15', cat: 'Kraft', text: 'Uttag i verkstad lägst IP44.', status: 'info', refs: [{ d: 'bsk', p: 15, q: 'Lägst kapslingsklass IP44.' }] },
  { id: 'k16', cat: 'Centraler', text: '20 timmar för inventering av befintliga gruppcentraler.', status: 'kalkyl', posts: ['1.4'], refs: [{ d: 'bsk', p: 13, q: '20 timmar för inventering av samtliga' }] },
  { id: 'k17', cat: 'Centraler', text: 'Kostnad för respektive central redovisas separat.', status: 'fraga', posts: ['4.1', '4.2', '4.3', '4.6'], refs: [{ d: 'bsk', p: 13, q: 'I anbud ska kostnad för respektive central redovisas separat.' }] },
  { id: 'k18', cat: 'Centraler', text: 'A1D och dess huvudledning säkras upp från 50 A till 63 A.', status: 'kalkyl', posts: ['4.6'], refs: [{ d: 'bsk', p: 13, q: 'Central A1D och dess huvudledning bör säkras upp från 50A till 63A' }] },
  { id: 'k19', cat: 'Centraler', text: 'Centraler med 30 % reservutrymme och 10 % reservgrupper.', status: 'info', refs: [{ d: 'bsk', p: 13, q: 'ska enkelt kunna kompletteras och ha 30%' }, { d: 'bsk', p: 14, q: 'procent reservutrymme ska centraler ha 10% reservgrupper.' }] },
  { id: 'k20', cat: 'Belysning', text: 'All programmering av belysningssystem ingår.', status: 'kalkyl', posts: ['7.5'], refs: [{ d: 'bsk', p: 17, q: 'I entreprenaden ska all programmering av belysningssystem ingå.' }] },
  { id: 'k21', cat: 'Belysning', text: 'Belysningen på plan 1 förreglas mot inbrottslarmet i flera zoner.', status: 'kalkyl', posts: ['7.4'], refs: [{ d: 'bsk', p: 17, q: 'På plan 1 ska belysningen förreglas över inbrottslarm.' }] },
  { id: 'k22', cat: 'Belysning', text: 'Hänvisningsskyltar med batteri 60 minuter, omfattning enligt brandskisser.', status: 'fraga', posts: ['B'], refs: [{ d: 'bsk', p: 20, q: 'Hänvisningsskyltar ska utföras med integrerat batteri 60 minuter' }] },
  { id: 'k23', cat: 'Kontroll och dokumentation', text: 'Nödbelysning provas i skarpt läge en timme.', status: 'kalkyl', posts: ['8.2'], refs: [{ d: 'bsk', p: 25, q: 'Utrymnings- och nödbelysning ska provas i skarpt läge i en timme' }] },
  { id: 'k24', cat: 'Kontroll och dokumentation', text: 'Gruppförteckningar på svenska och engelska, huvudledningsschema uppdateras.', status: 'kalkyl', posts: ['1.6'], refs: [{ d: 'bsk', p: 27, q: 'Gruppförteckningar ska vara på svenska och engelska' }] },
  { id: 'k25', cat: 'Kontroll och dokumentation', text: 'Driftgenomgång 4 timmar.', status: 'kalkyl', posts: ['11.5'], refs: [{ d: 'bsk', p: 28, q: 'Tidsåtgången för genomgång beräknas till 4 timmar.' }] },
  { id: 'k26', cat: 'Kontroll och dokumentation', text: '4 servicebesök under garantitiden, termografering vid det fjärde.', status: 'kalkyl', posts: ['11.6'], refs: [{ d: 'bsk', p: 28, q: 'göra 4 servicebesök' }] },
  { id: 'k27', cat: 'AF', text: 'Samordningsansvar för sidoentreprenörer utan ersättning.', status: 'kalkyl', posts: ['12.5'], refs: [{ d: 'af', p: 7, q: 'överta samordningsansvar utan ersättning' }] },
  { id: 'k28', cat: 'AF', text: 'Verksamheten pågår i byggnaden under hela projektet.', status: 'kalkyl', posts: ['12.2', '2.5'], refs: [{ d: 'af', p: 8, q: 'verksamhet kommer pågå i byggnaden under hela projektet' }] },
  { id: 'k29', cat: 'AF', text: 'Befintliga inbrotts- och brandlarm ska fungera under entreprenadtiden.', status: 'kalkyl', posts: ['2.6'], refs: [{ d: 'af', p: 24, q: 'befintliga inbrottslarm och brandlarm fungerar under' }] },
  { id: 'k30', cat: 'AF', text: 'Relationshandlingar och DoU senast 2 veckor före slutbesiktning.', status: 'kalkyl', posts: ['1.6'], refs: [{ d: 'af', p: 14, q: 'senast 2 veckor före slutbesiktning' }] },
  { id: 'k31', cat: 'AF', text: 'Båda flikarna i anbudsformuläret fylls i. Huvudtidplan, CV, APD och PIP-tidplan bifogas.', status: 'info', refs: [{ d: 'af', p: 5, q: 'flikarna ska fyllas i.' }] },
]

/** "Poster utan ritning": the 24 posts that never show on a drawing, plus two items outside the hours. */
export function checklist(posts: Post[]): CheckItem[] {
  const med: CheckItem[] = posts.filter((p) => p.noDrawing).map((p) => ({ id: `c${p.nr}`, label: p.name, state: 'med' as const, posts: [p.nr], refs: p.refs.slice(0, 1) }))
  return [
    ...med,
    { id: 'c-lift', label: 'Lifthyra för arbete över 3,5 m', state: 'utanfor', note: 'Ligger i ert pris. Arbetstiden finns i 12.3.', posts: ['12.3'], refs: [{ d: C11, p: 1, q: 'UK= 5100 ÖFG' }] },
    { id: 'c-resor', label: 'Resor och traktamente', state: 'utanfor', note: 'Ersätts inte enligt AFD.613.', refs: [{ d: 'af', p: 20, q: 'Rese- och traktamentskostnader ersätts inte.' }] },
  ]
}
