"""Read (model): a request carries the tender or pages of it; the answer is asked in bounded pieces, so no answer has
to fit a whole bundle inside the model's output limit. First the list of what the tender asks, alone, before any
calculation exists: requests side by side, each over at most LIST_PAGES pages of one document, write its rows, the
contract terms among them, and code checks each quote as an answer arrives; no request merges them. Then the frame
(project facts, sections, quantity tables with the figures several sections share, the outline that names every post
and the entries of the list it takes, and each section's pages) from the whole tender, which puts the rows that state
one demand in one post, then the posts of each section in parallel, each from its own pages, then the review as two
parallel requests (flags; checklist and products) and beside them the fields of the tender form, the documents with a
summary per page, at most PAGES pages a request, and the counts the calculation rests on. Code numbers the entries
K1, K2 ... in the order of the list.

A request names each file of the tender by the sha256 of its bytes; the AI gateway keeps the files and puts each in
(ai_gateway/README.md). Each request leaves a record in calls/<nnn>-<step>.json with the request as sent. A step is kept
when the request it would send now, to the same model, equals the one its record holds; otherwise it is asked again
and the record it replaces is moved aside to calls-<time>/. The model and the thinking level are the run's, and run.py
refuses other flags, unless a step names its own. A step's request carries the answers of the steps it takes, so a
changed answer makes each step that takes it ask again.
The model gives an answer in segments of at most 65,536 tokens: one that ends with the finish reason CONTINUATION
carries a token, and the same request with that token asks for the next. The reader asks until the answer ends and
keeps the segments as one answer, their text joined and their tokens summed, and asks no more once they reach the
step's limit, MAX_OUT unless the step names its own. An answer that is not whole is kept in
calls/<nnn>-<step>.incomplete.json. One that ends with STOP but is not JSON is asked once more; a second such answer, or
one that ends with another finish reason, stops the run, and one that reached its limit stops it as cut.
The shared part of the requests (instructions and contract, where shared)
comes first and is byte-identical, so Gemini's implicit cache can serve it; explicit caches are not offered for Gemini
4 models.
"""
import hashlib
import io
import json
import math
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPException, IncompleteRead
from itertools import groupby
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

import pypdfium2 as pdfium

from ai_gateway import serve
from pipeline import Refused, data_dir, event, load, preview, save, step_events
from pipeline.check import place, unplaced
from pipeline.intake import READ
from pipeline.workbook import indexed_lines

HERE = Path(__file__).resolve().parent
CONTRACT = HERE.parent / "app" / "src" / "types" / "bundle.ts"   # the result format, defined once in the app
MAX_OUT = 131072  # tokens of one answer, its thinking included, over all its segments: two of the model's segments
EXPERIMENT = "reading-200-v1"
FAST_MODEL = "gemini-3.8-flash"
FAST_OUT = 65536
FAST_LIMIT = 15.50
FAST_TRANSFERS = 4
ROUTES = {"gemini-decision-2": "decisions", "gemini-embedding-2": "embed"}
TRIES = 8
ANSWER_WAIT = 1860  # seconds a request waits for its answer: longer than the 1800 after which Cloud Run ends a request
                    # to the AI gateway (deploy/managed/infra/services.tf), so it never asks again while one is due
WAITING = 4 * 3600  # seconds a request waits in all while the AI gateway says requests under way hold the room: 15
                    # section requests side by side of at most 15 minutes each, ahead of it one at a time
PIECE = 16 * 2 ** 20  # bytes of a file handed over in one request: Cloud Run takes 32 MiB a request
# Pages one docs request carries at most: a document of no more goes whole, a longer one is cut every PAGES pages. In
# the frame, the summaries of 400 pages were 62 % of an answer that reached the output limit; a request of 100 pages
# used at most 27 %.
PAGES = 50
# Pages of one document in one request of the list, each document cut in near-equal runs: the tender of 402 pages makes
# 142 requests. Hydrogen now uses low thinking. In the earlier minimal trial, 28 requests over 87 pages answered in
# one segment each, the largest with 8,288 tokens and in 63 s at most (17 Dec 2026), so an answer limit of 24,576 leaves
# three times the room. The old gateway then held 0.19 to 0.20 dollars per request.
LIST_PAGES = 7
LIST = {"model": "gemini-4-hydrogen", "thinking": "low", "max_out": 24576}
# The AI gateway holds each request under way at its worst case against the day's limit (ai_gateway/README.md). The
# list's requests are asked LIST_AT_ONCE at once. In that earlier trial they held at most 6.15 dollars. Based on
# the 28 measured times, the
# 142 requests would take about 254 s at 16 at once and 150 s at 32, and the list and the frame together must end in
# 461 s, of which the frame took 221 s at worst (#198). The posts' sections are asked AT_ONCE at once.
LIST_AT_ONCE = 32
AT_ONCE = 16
FORMAT = "\nKONTRAKT (TypeScript)\n"   # in every request, the result format follows this line

# What the shared instructions say a request holds: the whole tender. A request that carries less says instead what it
# holds, SOME or CALCULATED.
WHOLE = ("Nedan finns ett helt förfrågningsunderlag så som det kom in:\n"
         "varje dokument med id (D1, D2 ...), text per sida, och PDF-filerna bifogade så att du också kan se sidorna.")
SOME = ("Nedan finns sidor ur ett förfrågningsunderlag så som det kom in:\n"
        "varje dokument med id (D1, D2 ...), text per sida, och PDF-filerna bifogade så att du också kan se sidorna.")
CALCULATED = ("Nedan finns kalkylen som har byggts ur ett förfrågningsunderlag (KALKYL), men ingen sida ur "
              "underlaget.\nEtt citat i en ref måste därför vara ett som redan står i kalkylen, kopierat exakt med "
              "samma d och p.")
TASK = "Du är en erfaren svensk elkalkylator. " + WHOLE + """
Ta fram kalkylunderlaget för elentreprenören. Svara med ett enda JSON-objekt enligt TypeScript-kontraktet
(ProjectBundle) längre ned. All text på svenska.

Regler:
- Endast timmar. Inga priser någonstans.
- Varje post, flagga och krav som bygger på handlingarna har refs: d = dokument-id, p = sida, q = ordagrant
  citat kopierat exakt ur den sidans text (inom en rad). Hitta aldrig på ett citat. En post som kommer ur din
  erfarenhet och inte ur texten har refs [], lvl 'A' och en basis som säger varför den behövs.
- Varje ref har q. Koden visar bara citat: en ref utan q (bara sym, r eller sida) tas bort. På en ritning,
  citera texten som står där, till exempel en beteckning eller en rumstext.
- Mängder: angivna mängder som angivna (lvl 'B'). Räknade ur ritning eller tabell: lvl 'R'. Allt du antar får
  lvl 'A', estimate {q, lo, hi, basis} och en note om vad platsbesök eller beställaren måste bekräfta.
- Ritningar: för varje ritningssida finns en etikettlista (etikett: antal, och varje träffs läge i procent av
  sidan, x från vänster och y uppifrån). Koden har bara räknat identiska textsträngar. Du avgör vilka etiketter
  som är beteckningar, vilka träffar som hör till en teckenförklaring eller rubrik (de ligger samlade på ett
  ställe), och om samma rum är ritat på två blad. Redovisa antal per beteckning och blad i tables, med både
  rått och korrigerat antal när du har justerat, och säg hur du fick fram antalet.
- Om två källor ger olika uppgift: behåll båda och flagga det (kind 'motstrid') med en ref för varje sida.
- Timmar per enhet (t): din bästa yrkesmässiga bedömning med basis. Ange ATL- eller Sektionsdata-kod bara
  om du är säker; hitta inte på koder.
- Flaggor: det som saknas, går isär eller är en risk, inom ett dokument eller mellan dokument.
- Material: poster och products ska täcka det installatören måste köpa, med mängd.
- Dokument markerade 'ej läst' (t.ex. DWG) har du inte sett. Säg det där det påverkar.
"""

# step -> (the keys its answer may set, the closing instruction)
# The list comes first and alone, so what the tender asks is written before any calculation exists. Requests side by
# side each read at most 7 pages of one document at low thinking, and their instructions name only their own pages.
# Over 87 pages of four documents, 14 earlier minimal requests kept all 108 priced rows that three full readings
# share, on both of two tries, for 0.45 and 0.46 dollars in 63 and 36 s; their priced rows were 290 and 306, 5 % apart.
# One request a document at thinking high gave 255 and 288, 12 % apart, and with no thinking lacked 11 and 27 of the 108
# (17 Dec 2026). Small requests write a demand more than once, and the frame puts those rows in one post: a request
# that merged the rows of a reading of 402 pages joined 53 of 771 for 0.83 dollars in 249 s, and left about 50 doubles
# in four documents (18 Dec 2026).
# Its kinds are a fixed list, and two of them name text that only looks like an obligation, so the model can say what
# an entry is.
# The main contractor has a kind of its own: on a total contract every stored list typed some duties of TE (BAS-P, the
# site manager, notices to residents) as another party's, as annans was all there was for a party other than the
# electrical contractor. Three wordings that made them villkor took priced work out of the calculation with them.
# A duty TE carries for the whole contract (cleaning, waste, setting out) also gets the electrician's own share as
# arbete: without that sentence, the kind alone took setting out from 3 of 5 lists to 0 of 5, and cleaning and waste
# on another total contract from 2 of 3 to 0 of 2; a rebuilt result had 391 h against 418 h.
# Work and condition part where a sentence fits both: in 25 pairs of stored lists of one request, 183 rows were work or
# material in one and a condition in the other: 95 of them a unit price the tender asks for, 26 a demand on how the
# work is done, such as which wiring system to install. Both are work; a condition is what is not itself work or a
# delivery.
# The same request asks for the contract terms, as rows of kind villkor that no post has to take. Over the whole
# tender they had a request of their own, given the list: asked inside it, they came out on one reading of a tender
# with an AF and not on the next. Asked in requests of whole documents at thinking high, the terms held 99 of the 111 of
# the stored reading (18 Dec 2026); requests of 7 pages have not been asked for them. A term the tender itself leaves
# open on the page is a row that says so and quotes the sentence that leaves it open. A request of 7 pages sees neither
# the rest of its document nor the other documents, so it is not asked whether a term's amount is given anywhere or
# whether a document a term names is in the tender.
# It also says of each of its pages whether the page must be seen as a picture to be read right.
BATCH = (("krav", "sidor"),
         "Svara nu ENDAST med {\"krav\": [...], \"sidor\": [...]} och inte med kalkylen; kalkylen byggs i nästa steg "
         "ur listan. krav är varje åtagande som förfrågningsunderlaget lägger på elentreprenören. Gå igenom varje "
         "dokument och varje sida. Varje rad i listan är ett enda åtagande: en sak att utföra, att leverera eller att "
         "iaktta. En mening eller en uppräkning som kräver tre saker ger tre rader. Står samma åtagande på flera "
         "ställen blir det en rad, med en ref per ställe. Ta också med det som underlaget lägger på någon annan "
         "(beställaren, byggentreprenören, en annan installatör) där det gränsar mot elarbetet.\n"
         "Varje rad är {\"text\": kort vad som krävs, \"cat\": slag, \"refs\": [{\"d\": dokument-id, \"p\": sida, "
         "\"q\": ordagrant citat kopierat exakt ur den sidans text (inom en rad)}]}. cat är ett av:\n"
         "arbete: något elentreprenören ska utföra, också när underlaget skriver det som ett krav på hur det ska "
         "utföras eller som ett à-pris att lämna.\n"
         "material: något elentreprenören ska leverera, eller ett krav på det som levereras.\n"
         "villkor: något elentreprenören ska iaktta som inte självt är ett arbete eller en leverans, till exempel en "
         "tid, ett ansvar eller en regel för anbudet.\n"
         "huvudentreprenör: något som underlaget lägger på huvudentreprenören (totalentreprenören, "
         "generalentreprenören, TE, GE) när den är en annan part än elentreprenören, och som varken är elarbete, "
         "elmaterial eller en annan disciplins arbete. Gäller ett sådant åtagande hela entreprenaden, till exempel "
         "städning, avfall, utsättning eller provisorier, är elentreprenörens del för sitt eget arbete dessutom en "
         "egen rad av slaget arbete med samma citat.\n"
         "annans: något som någon annan än elentreprenören och huvudentreprenören ska göra eller leverera, och en "
         "annan disciplins arbete.\n"
         "produktdata: det ett produktblad eller en tillverkare anger om en produkt, till exempel en egenskap, ett "
         "mått eller en monteringsanvisning. Det lägger inget på elentreprenören utöver att leverera produkten.\n"
         "ritningsnot: en anteckning på en annan disciplins ritning (arkitekt, bygg, VVS) som inte lägger något på "
         "elentreprenören.\n"
         "Text som liknar ett krav men bara är produktdata eller en ritningsnot får det slaget, aldrig arbete eller "
         "material.\n"
         "Ta också med, som rader av slaget villkor, varje avtalsvillkor som inte redan står som en egen rad. Ett "
         "avtalsvillkor är något som avtalet eller de administrativa föreskrifterna bestämmer och som kan kosta "
         "entreprenören pengar eller tid eller lägga en risk på den, också när underlaget riktar det till "
         "entreprenören i allmänhet, totalentreprenören eller underentreprenörer. Gå igenom varje sida av avtalet, "
         "de administrativa föreskrifterna och anbudsformuläret, och varje annat ställe där ett villkor står. Ett "
         "villkor med eget belopp, egen tid eller eget ansvar är en egen rad. Ta också med ett villkor som underlaget "
         "självt lämnar öppet, med en mening som säger att det bestäms senare, enligt överenskommelse eller senare "
         "besked, eller som lämnar en uppgift tom: säg i text vad som är öppet och citera den meningen. För ett "
         "villkor är q hela den mening där just det villkoret står, kopierad exakt ur den sidans text, också när "
         "meningen går över flera rader.\n"
         "sidor har en rad för varje sida här: {\"d\": dokument-id, \"p\": sida, \"bild\": true när sidan måste ses "
         "som bild för att läsas rätt, false när dess text räcker}.\n"
         "Ta bara med det som står på sidorna här.")
# The frame also decides the outline: every post of the calculation as {nr, sec, name, krav}. One request allocates
# the work and the entries, so the section requests that run in parallel cannot both write the same work. The list's
# requests each see a few pages, so one demand can be several rows, and the frame puts them in one post.
# It writes the figures more than one section uses in the table shared: three tries of one section's posts assumed a
# length the tender does not state as 4,500, 4,800 and 3,800 m, each section alone (#198). And it names each section's
# pages, so a section's posts request carries those and not the whole tender of about 608,000 tokens.
FRAME = (("meta", "overview", "sections", "tables", "crew", "fill", "outline", "aside", "pages"),
         "Listan över vad underlaget kräver finns nedan (KRAV), varje rad med sitt id. Bygg kalkylen ur den. Svara nu "
         "ENDAST med nycklarna: meta, overview, sections, tables, crew, fill, outline, aside, pages. Sektionerna ska "
         "tillsammans täcka hela kalkylen. outline är dispositionen: en lista med alla kalkylens poster som "
         "{nr, sec, name, krav}, numrerade sektion.löpnummer (1.1, 1.2 ...), där krav är id för de rader i KRAV som "
         "posten tar. Varje arbete och varje material står i exakt en post, och allmänna poster (etablering, "
         "arbetsledning, dokumentation) står en gång. Rader i KRAV som ställer samma krav, också när de citerar olika "
         "sidor eller dokument, tas av samma post. Varje rad i KRAV av slaget arbete eller material tas av en post, "
         "eller står i aside som {id, why}, där why säger varför ingen post i kalkylen tar den. Posternas mängder, "
         "tider och källor skrivs i nästa steg. "
         "En av tabellerna i tables har id \"shared\" och kolumnerna uppgift, värde (ett tal), enhet och grund: de "
         "uppgifter som fler än en sektion använder, och de som underlaget inte anger och som en post annars skulle "
         "gissa, till exempel en längd. Varje rad har lvl B när underlaget anger uppgiften, R när du har räknat fram "
         "den och A när du antar den, refs till källorna och posts med nr för de poster som använder den. En antagen "
         "uppgift säger i grund vad den är framräknad ur. "
         "pages är {\"all\": [...], \"sections\": {sektionens k: [...]}}, där varje lista är [{\"d\": dokument-id, "
         "\"p\": [sidnummer]}]. Under sections står för varje sektion de sidor som dess poster bygger på, och under "
         "all de sidor som varje sektion behöver, till exempel tidplanen, allmänna bestämmelser och "
         "teckenförklaringar. I nästa steg ser en sektion bara sina sidor, sidorna under all och de sidor som tables "
         "och raderna i KRAV som dess poster tar citerar.")
POSTS = (("posts",),
         "Ramen från förra steget finns nedan (RAM), med listan över vad underlaget kräver (krav). Svara nu ENDAST med "
         "{{\"posts\": [...]}} för sektion {k}: {name}. Skriv exakt de poster som outline listar för sektionen, med "
         "samma nr, name och krav, och låt varje post täcka det som raderna den tar kräver. Lägg inte till och ta inte "
         "bort poster; övriga sektioner skrivs parallellt av andra efter samma outline. Ge varje post en mängd (q) och "
         "en tid per enhet (t). En uppgift som står i tabellen shared i RAM tar du som tabellen anger den.")
# Frame, posts and the closing steps ask a faster model for a shorter answer: on one try of the old requests at low
# thinking, gemini-4-hydrogen answered 2 to 4 times faster than gemini-4-neon, and the stored frame of a 402-page tender
# wrote 49,928 tokens with its thinking (#198). List requests use LIST.
CALCULATION = {"model": "gemini-4-hydrogen", "thinking": "high", "max_out": 65536}
# The counts ask at medium thinking. On the tender of 402 pages they were the one closing request over 3 minutes: one
# try at high took 201.7 s and wrote 44,814 tokens, one at medium 131.5 s and 25,576, with 73 counts against 79 and no
# quote dropped (#199).
COUNTING = {**CALCULATION, "thinking": "medium"}
# The documents with a summary per page, and the fields of the tender form on those pages, given those pages alone:
# asked in the frame, the summaries grew with the tender's pages until the frame's answer reached the output limit. A
# docs request ends with DOCS and then FORM.
DOCS = (("docs", "form"),
        "Svara nu ENDAST med {{\"docs\": [...], \"form\": [...]}} för dessa sidor: {pages}. Ett objekt per dokument "
        "som har sidor här, med id, name, short, group, type och relevant enligt Doc i kontraktet, sheet för en "
        "ritning, och pages som [{{\"p\": sidnummer, \"summary\": vad sidan innehåller}}] med en rad för varje sida "
        "som listas här och inga andra. Övriga sidor sammanfattas parallellt av andra.\n")
# The tender form is not in the list: the list holds what the tender puts on the electrical contractor, and a form's
# fields (a price, a name, a signature) are not obligations. Code checks the quote of each field's label and of each
# answer, and fills a field only with an answer whose quote checked. On a table each cell to fill in is a field, as an
# estimator prices each area (the user, #199): asked for "en ruta eller rad", three asks gave a price table of 17 rows
# with up to 7 areas a row 17, 12 and 24 fields. check keeps a cell's first checked quote, its row's, as its source.
FORM_SCOPE = (
    "form är fälten i anbudsformuläret som står på dessa sidor. Ett anbudsformulär är en blankett i "
    "underlaget som anbudsgivaren ska fylla i och lämna med anbudet, till exempel ett anbudsformulär, en "
    "prisbilaga eller en à-prislista med tomma rutor. Har dessa sidor ingen sådan blankett, är form []. "
    "Ett fält är en ruta eller linje där anbudsgivaren ska skriva något: ett belopp, ett antal, en uppgift, ett "
    "Ja eller en underskrift. I en tabell är varje ruta som anbudsgivaren ska fylla i ett eget fält: en rad med "
    "flera sådana rutor är ett fält per ruta, inte ett fält. Står flera ledtexter i samma ruta, till exempel "
    "namn, adress och telefon, är varje ledtext ett eget fält. Ta med varje fält i blanketten i den ordning det "
    "står, också fält för andra yrken än el. Text som bara förklarar eller ställer ett villkor, utan en ruta att "
    "fylla i, är inget fält.\n"
)
FORM_LABELS = (
    "Varje fält är {\"section\": rubriken i blanketten som fältet står under, \"label\": fältets ledtext som "
    "den står, \"kind\": slag, \"unit\": enheten som blanketten skriver vid fältet (till exempel kr, kr/tim, %) "
    "eller \"\", \"refs\": [{\"d\": dokument-id, \"p\": sida, \"q\": fältets ledtext kopierad exakt ur den "
    "sidans text}], \"answer\": null eller {\"value\": svaret, \"refs\": [{\"d\": dokument-id, \"p\": sida, "
    "\"q\": ordagrant citat där underlaget anger svaret}]}}. En ruta på en tabellrad med flera rutor att fylla "
    "i har label \"radens ledtext – kolumnens ledtext\", var och en som den står, och i refs två citat, först "
    "radens ledtext och sedan kolumnens, kopierade exakt ur den sidans text. Står samma ledtext flera gånger på "
    "sidan, citera också raden närmast före, så att citatet bara står en gång på sidan, och kopiera då varje "
    "tecken mellan raderna, också | mellan rutorna. kind är ett av:\n"
)
FORM_KINDS = (
    "price: ett belopp eller ett pris i kronor.\n"
    "pct: en procentsats.\n"
    "number: ett antal, till exempel veckor.\n"
    "text: allt annat, till exempel en uppgift i ord, ett namn, ett datum, ett Ja eller en underskrift.\n"
    "answer sätts bara när underlaget självt anger det som ska stå i fältet, med ett citat där det står. Ett "
    "pris, en procentsats, anbudsgivarens egna uppgifter, ett intygande och en underskrift fyller anbudsgivaren "
    "i själv: då är answer null."
)
FORM = FORM_SCOPE + FORM_LABELS + FORM_KINDS
REVIEW = {"review-a": (("flags",),
                       "Ramen och alla poster finns nedan (KALKYL). Svara nu ENDAST med nyckeln: flags. Hänvisa till "
                       "posterna med deras nr. Checklista och inköpslista skrivs parallellt av en annan."),
          "review-b": (("checklist", "products"),
                       "Ramen och alla poster finns nedan (KALKYL). Svara nu ENDAST med nycklarna: checklist, "
                       "products. Hänvisa till posterna med deras nr. Flaggor skrivs parallellt av en annan. products "
                       "är inköpslistan: en produkt per artikel som elentreprenören köper, med antal. Trycker "
                       "handlingarna ett E-nummer för artikeln står det i enr, och raden som trycker det citeras i "
                       "refs.")}
# The counts the calculation rests on get a request of their own, given the calculation, beside the review. On a tender
# with an AF the readings stated 2 or 3 of the 20 counts an auditor listed wrong with nothing to say so, and left out
# 1 or 2: a riser count from a sketch as counted, a laundry count only in prose, the WCs of the premises nowhere. Code
# marks each count by the one line the reading says states it (check.py count_table): any quote that held the digits
# was too weak, as a count of risers quoted the risers' labels and a count of option rooms a label holding its digit.
# The line may state it in words: asked for the line that prints the digits, the reading left 10 of 20 right counts
# assumed, such as one floor heating per bathroom; asked for a line "in digits or in words" with null for a count it
# worked out, it named a line for 8 of 48 counts, and left null one that its own how called stated in the singular.
# 3: on the school the frame description calls the plans a guide, and four of six sensor counts read as counted with
# nothing saying so. guide names that line; code shows a count from a drawing as a guide count when it checks. On the
# fifth test tender the first wording gave the design stage printed in a drawing's title block as the guide.
TALLY = (("tallies",),
         "Ramen och alla poster finns nedan (KALKYL). Svara nu ENDAST med {\"tallies\": [...]}: antalen som kalkylen "
         "bygger på. Ta med antalet av varje sak som underlaget nämner för arbetet, till exempel lägenheter, lokaler, "
         "allmänna utrymmen, rum av varje slag, stammar, etapper, apparater och uppsättningar av handlingar, också "
         "när underlaget inte anger antalet. Varje rad är {\"what\": vad som räknas, \"n\": antalet som ett tal, "
         "eller null när det inte går att få fram, \"how\": hur antalet fås fram, \"src\": raden där underlaget "
         "anger just detta antal, eller null, \"refs\": [det du räknade eller det antalet bygger på], "
         "\"posts\": nr för posterna som bygger på antalet, \"guide\": raden där underlaget i ord säger att ritningen "
         "som du räknade antalet på bara är en vägledning, eller null; ritningens skede eller status i ritningshuvudet "
         "säger inte det}. src, guide och varje ref är {\"d\": dokument-id, "
         "\"p\": sida, \"q\": ordagrant citat kopierat exakt ur den sidans text (inom en rad)}. Har du räknat, säg i "
         "how vad du räknade och på vilka sidor. Säg i how om du har lämnat något som står där utanför räkningen och "
         "varför, och om två ställen ger olika antal, med båda. Underlaget anger ett antal också med ord: i singular "
         "(\"en lägenhet\", \"nytt elskåp\", ett rum som rumsbeskrivningen tar upp en gång) och som ett per rum "
         "eller lägenhet (\"1 st per badrum\") när antalet rum eller lägenheter står i underlaget; ge då den raden som "
         "src. src är null bara när du räknade antalet på en ritning, när du antog det och när två ställen ger olika "
         "antal. Koden visar ett antal som angivet när src anger det, som räknat när koden själv räknar etiketterna "
         "som refs citerar på ritningen och får samma antal, och annars som antaget, för beställaren eller "
         "platsbesöket att bekräfta.")


class Stop(Exception):
    """The run cannot go on; the message says why and what was kept. reason names why in one word an app can name:
    setting (no address or token for the AI gateway), gateway (the AI gateway refused), provider (Google refused the AI
    gateway's account or its permission), held (it kept the request waiting too long), request (it answered with an
    error that is not tried again), tries (every try failed), handover (a file could not be handed over), cut (the
    answer reached the model's answer limit), incomplete (the answer ended for another reason, or was no JSON when
    asked twice), only (--only met a step with no record) or record (a rebuild met a step with no record)."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.partial: dict | None = None


class SiblingStopped(Stop):
    """A concurrent request halted this one. Its own failure explains the stop."""

    def __init__(self):
        super().__init__("gateway", "the AI gateway has stopped this reading")


class InvalidReply(Stop):
    """The pilot gateway rejected a provider success. Only a verified receipt permits a structured retry."""

    def __init__(self, usage: dict | None):
        super().__init__("incomplete", "the gateway rejected an invalid model reply")
        self.usage = usage


def valid_usage(value) -> bool:
    return (isinstance(value, dict) and value.keys() == {"prompt", "cached", "output", "thoughts"}
            and all(type(n) is int and n >= 0 for n in value.values())
            and value["prompt"] >= value["cached"] and value["output"] >= value["thoughts"])


def setting(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env = data_dir() / ".env"
    for line in env.read_text().splitlines() if env.is_file() else []:
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise Stop("setting", f"no {name} in the environment or {env}")


class Only(Exception):
    """The step --only names was handled and the reading stops there; the message says what was done."""


def records(run: Path) -> dict:
    """{file name: sha256 of its bytes} of each record in run's calls/, an incomplete answer left out. report.json keeps
    this for the records its result was built from."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((run / "calls").glob("*.json"))
            if not p.name.endswith(".incomplete.json")}


def step_of(name: str) -> str:
    """The step a record's file name, <nnn>-<step>.json, names."""
    return name.split("-", 1)[1].removesuffix(".json")


def first_difference(a, b) -> int:
    """The first index where the sequences a and b differ, or the length of the shorter when one begins the other."""
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))


def aside(run: Path) -> Path:
    """A new folder calls-<time> in run, where records that are replaced or no longer used are moved."""
    return run / f"calls-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S-%f')}"


Page = tuple[str, int]     # (document id, page number)


class Choice(NamedTuple):
    """The part of the tender one request carries: the pages whose text it carries, and the pages it shows as files
    beside the text, a PDF's as a PDF of them and a picture as itself. A choice of no page carries no part of it."""
    text: frozenset[Page]
    seen: frozenset[Page]


def spans(pages: list[int]) -> str:
    """Page numbers in rising order as runs, as "2–4, 7"."""
    runs: list[list[int]] = []
    for p in pages:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ", ".join(f"{a}–{b}" if b > a else str(a) for a, b in runs)


def cut(path: Path, pages: list[int]) -> bytes:
    """A new PDF of these pages of the PDF at path. Two cuts of the same pages differ in their bytes."""
    whole, part = pdfium.PdfDocument(path), pdfium.PdfDocument.new()
    try:
        part.import_pages(whole, [p - 1 for p in pages])
        out = io.BytesIO()
        part.save(out)
        return out.getvalue()
    finally:
        part.close()
        whole.close()


def tender_parts(intake: dict, run: Path, choice: Choice | None = None, keep: bool = True,
                 *, verify: bool = False, save_cut: Callable[[Path, Path, bytes], None] | None = None
                 ) -> tuple[list[dict], dict[str, Path]]:
    """The part of the tender that choice names, the whole tender without one, as request parts: its text, then a
    label and a file for each file shown, each file by the sha256 of its bytes; and the file each sha256 names. A
    document is shown with its pages whose text is chosen, and its header names them when they are not all; a file with
    no page, as one that cannot be read, is named beside any text. A PDF whose every page is seen goes whole, from the
    path intake.json holds. One of which only some are goes as a PDF of those pages, cut once and kept in run's cuts/
    (with keep false, as in --plan, cut and not kept), so a continued run names the same file. A picture goes as the
    page intake drew of it in run's b/pages/. A PDF that is no longer at its path refuses the run before anything is
    asked."""
    docs = [f for f in intake["files"] if "id" in f]
    if choice is None:
        every = frozenset((f["id"], p["p"]) for f in docs for p in f["pages"])
        choice = Choice(every, every)
    if not (choice.text or choice.seen):
        return [], {}
    text = []
    for f in docs:
        shown = [p for p in f["pages"] if (f["id"], p["p"]) in choice.text]
        if f["pages"] and not shown:
            continue
        if f["kind"] == "unread":
            text.append(f"\n=== {f['id']} | {f['name']} | ej läst (formatet kan inte läsas) ===")
            continue
        fresh = [p for p in f["pages"] if not p.get("duplicate_of")]
        if not fresh:
            dup = f["pages"][0]["duplicate_of"] if f["pages"] else "?"
            text.append(f"\n=== {f['id']} | {f['name']} | samma innehåll som {dup}, visas inte igen ===")
            continue
        some = "" if len(shown) == len(f["pages"]) else f", här visas sidorna {spans([p['p'] for p in shown])}"
        text.append(f"\n=== {f['id']} | {f['name']} | {f['kind']} | {len(f['pages'])} sidor{some} ===")
        for p in shown:
            if p.get("duplicate_of"):
                text.append(f"\n--- {f['id']} sida {p['p']}: samma innehåll som {p['duplicate_of']} ---")
                continue
            text.append(f"\n--- {f['id']} sida {p['p']}" + (" (ritning)" if p.get("drawing") else "") + " ---")
            text.append(p["text"])
            if p.get("labels"):
                text.append(f"\n[etikettlista {f['id']} sida {p['p']}]")
                for tok, pos in sorted(p["labels"].items()):
                    text.append(f"{tok}: {len(pos)} st @ " + " ".join(f"{x},{y}" for x, y in pos))
    parts, named = [{"text": "FÖRFRÅGNINGSUNDERLAG\n" + "\n".join(text)}], {}
    for f in docs:
        seen = [p["p"] for p in f["pages"] if (f["id"], p["p"]) in choice.seen]
        if f["kind"] not in ("pdf", "image") or not seen or all(p.get("duplicate_of") for p in f["pages"]):
            continue
        pdf = f["kind"] == "pdf"
        path = Path(f["path"]) if pdf else run / "b" / "pages" / f"{f['id']}-1.webp"
        if pdf and not path.is_file():
            raise Refused("missing", f"refused: {f['name']} is no longer at {path}, where this run's intake.json has "
                          "it: put it back there, or read the tender again with --fresh")
        with path.open("rb") as fh:
            sha = hashlib.file_digest(fh, "sha256").hexdigest()
        if verify and pdf and sha != f["sha256"]:
            raise Stop("record", f"{f['id']}: PDF differs from intake, read again with --fresh")
        label = f"{f['id']} | {f['name']}"
        if len(seen) < len(f["pages"]):     # a picture is one page, so only a PDF is cut
            key = hashlib.sha256(f"{sha} {seen}".encode()).hexdigest()[:16]
            whole, path = path, run / "cuts" / f"{f['id']}-{key}.pdf"
            if path.is_file():
                raw = path.read_bytes()
            else:
                raw = cut(whole, seen)
                if keep:
                    save(path, raw)
                    if save_cut:
                        save_cut(whole, path, raw)
            sha, label = hashlib.sha256(raw).hexdigest(), f"{label} | sidorna {spans(seen)} av {len(f['pages'])}"
        parts += [{"text": f"[bifogad {'PDF' if pdf else 'bild'}: {label}]"},
                  {"inline_data": {"mime_type": "application/pdf" if pdf else "image/webp", "sha256": sha}}]
        named[sha] = path
    return parts, named


def retry_delay(answer: str) -> float | None:
    """The delay a Google error answer names in its RetryInfo, in seconds."""
    try:
        return next(float(d["retryDelay"].rstrip("s")) for d in json.loads(answer)["error"]["details"]
                    if "retryDelay" in d)
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None


def hold_after(error: urllib.error.HTTPError) -> float:
    """A temporary hold has a positive delay. An explicit refusal always wins."""
    if error.code != 429 or error.headers.get("X-AI-Gateway") == "refused":
        return 0
    try:
        after = float(error.headers.get("Retry-After") or 0)
    except ValueError:
        return 0
    return after if math.isfinite(after) and after > 0 else 0


def provider_refused(code: int, answer: str) -> bool:
    """Whether Google refused the AI gateway's account or its permission: a 401 or 403 that the AI gateway passed on,
    carrying Google's error object. The AI gateway's own 401 is plain text."""
    try:
        body = json.loads(answer)
    except ValueError:
        return False
    return code in (401, 403) and isinstance(body, dict) and "error" in body


def candidate(out: dict) -> dict:
    """The first candidate of a generateContent answer, or {} when it has none."""
    return (out.get("candidates") or [{}])[0]


def answer_text(out: dict) -> str:
    parts = (candidate(out).get("content") or {}).get("parts") or []
    return "".join(p.get("text") or "" for p in parts if not p.get("thought"))


def distinct_keys(pairs: list) -> dict:
    """Do not let JSON overwrite a repeated field or decision ID before validation."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def tokens(out: dict) -> dict[str, int]:
    """The tokens of one generateContent answer: the prompt, the part of it cached, and the output, which is the answer
    and the thinking together, and the thinking alone."""
    usage = out.get("usageMetadata") or {}
    prompt, thoughts = int(usage.get("promptTokenCount") or 0), int(usage.get("thoughtsTokenCount") or 0)
    return {"prompt": prompt, "cached": int(usage.get("cachedContentTokenCount") or 0),
            "output": max(int(usage.get("candidatesTokenCount") or 0) + thoughts,
                          int(usage.get("totalTokenCount") or 0) - prompt),
            "thoughts": thoughts}


class FastHolds:
    """Avoid sending a burst that would leave some requests waiting on the gateway's 30 s hold timer.

    Start from the shared balance, reserve the same full windows locally, then return the unused portion
    of each receipt. The gateway still checks every dispatch, including other readers and day/month limits.
    """

    def __init__(self, state: dict):
        self.prices = load(serve.HERE / "model_prices.json")["prices"]
        self.room = round((state["limit_usd"] - state["spent_usd"] - state["held_usd"]) * serve.UNITS)
        self.active = 0
        self.changed = threading.Condition()

    def dispatch(self, model: str, body: dict, stopped: threading.Event, send: Callable[[], dict]) -> dict:
        price = serve.price(self.prices, model, datetime.now(serve.ZONE).date().isoformat())
        if not price:
            raise Stop("setting", f"no current price for {model}")
        prompt = serve.INPUT_LIMIT.get(model, serve.CONTEXT)
        limit = body.get("generationConfig", {}).get("maxOutputTokens", 0)
        hold = round(serve.reservation(price, prompt, limit) * serve.UNITS)
        with self.changed:
            # With no local request left to release room, only the gateway can resolve an external hold.
            self.changed.wait_for(lambda: self.active == 0 or self.room >= hold or stopped.is_set())
            if stopped.is_set():
                raise SiblingStopped
            self.room -= hold
            self.active += 1
        usage = None
        try:
            response = send()
            usage = response.get("usage") if model in ROUTES else tokens(response)
            return response
        except InvalidReply as error:
            usage = error.usage
            raise
        finally:
            paid = 0
            if usage is not None and valid_usage(usage):
                _, cost = serve.cost(price, {"promptTokenCount": usage["prompt"],
                                             "cachedContentTokenCount": usage["cached"],
                                             "candidatesTokenCount": usage["output"]})
                paid = round(cost * serve.UNITS)
            with self.changed:
                self.room += hold - paid
                self.active -= 1
                self.changed.notify_all()


class Direct(NamedTuple):
    """The live reader's connection to the model, given by its caller. No HTTP, environment or file service.
    prepare takes a request (step, retry, segment, route, model, body and the files its sha256s name) and gives the
    answer, or a function that pays for one: the reader calls it once balance says there is room within limit_usd."""
    balance: Callable[[], bytes]
    prepare: Callable[[str, int, int, str, str, dict, dict[str, Path]], bytes | Callable[[], bytes]]
    save_cut: Callable[[Path, Path, bytes], None]    # each PDF cut to the pages a request shows
    checkpoint: Callable[[], None]    # after intake and after each group of pages
    limit_usd: float = 10
    extra: Mapping[str, int] = MappingProxyType({})    # how many answers beyond two each step may ask for


class Vertex:
    """The way to the model is the AI gateway (ai_gateway/README.md): it counts each request against the owner's limits
    and asks Vertex AI as its own identity. Its address and this caller's token are AI_GATEWAY_URL and AI_GATEWAY_TOKEN,
    each from the environment or $ESTIM_DATA/.env. Each request names its run and step in the headers X-Run and X-Step.
    The AI gateway's own refusal, a 429 with the header X-AI-Gateway, stops the run at once, and so does Google's
    refusal of the AI gateway's account or its permission, which the AI gateway passes on. Its 429 with Retry-After
    says that requests under way hold what is left of a limit: the request waits for them and does not count it as a
    try. A request names the model in its address, and files of `files` by their sha256; when the AI gateway answers
    that it lacks one, the reader hands over the files the request names and asks again, once."""

    def __init__(self, run: str, files: dict[str, Path] | None = None, events: Path | None = None,
                 *, pilot: bool = False, fast: bool = False, direct: Direct | None = None):
        if fast and not pilot:
            raise Stop("setting", "fast reading requires the development experiment")
        if direct is not None and not fast:
            raise Stop("setting", "direct transport requires fast reading")
        self.direct = direct
        self.root = "" if direct else setting("AI_GATEWAY_URL").rstrip("/")
        self.run, self.files, self.events = run, files if files is not None else {}, events
        self.lock = threading.Lock()
        self.pilot = pilot
        self.fast = fast
        self.holds: FastHolds | None = None
        if fast:
            self.transfers = threading.BoundedSemaphore(FAST_TRANSFERS)
            self.file_locks: dict[str, threading.Lock] = {}
            self.uploaded: set[str] = set()
        self.stopped = threading.Event()
        self.refused = False
        if pilot:
            self.identity = {"run": run, "run_id": run.rsplit("/", 1)[-1], "invocation": uuid.uuid4().hex}
            self.trace = threading.local()
            self.ledger_lock = threading.Lock()
            if not direct:
                self.budget("before")

    def begin(self, retry: int, inputs_sha256: str | None = None) -> dict:
        """One worker keeps one answer's ordered dispatch IDs through all its continuations and HTTP retries."""
        self.trace.ids = []
        if self.fast:
            self.trace.answer_digest = hashlib.sha256()
        self.trace.inputs_sha256 = inputs_sha256
        self.trace.retry, self.trace.segment = retry, 0
        return {**self.identity, "retry": retry, "attempt_ids": self.trace.ids}

    def ledger(self, action: str, **fields) -> None:
        """One append per attempt boundary. A start without an end is an outstanding or interrupted request."""
        if self.pilot and self.events:
            attempt = {} if action == "experiment" else self.trace.attempt
            with self.ledger_lock, (self.events / "attempts.jsonl").open("ab", buffering=0) as f:
                # The timestamps in the ledger are the endpoints of this duration, including lock contention.
                at = datetime.now(UTC)
                if action == "start":
                    self.trace.started = at
                elif action == "end":
                    fields["seconds"] = round((at - self.trace.started).total_seconds(), 4)
                entry = {"at": at.isoformat(), "event": action, **self.identity, **attempt, **fields}
                f.write(json.dumps(entry).encode() + b"\n")

    def budget(self, phase: str) -> None:
        """Validate the experiment cap before admitting requests. A direct worker supplies its own balance."""
        experiment = serve.MANAGED if self.direct else EXPERIMENT

        def get(route: str) -> bytes:
            req = urllib.request.Request(f"{self.root}/{route}", headers={"Authorization": f"Bearer {self.token()}"})
            with urllib.request.urlopen(req, timeout=15) as response:
                return response.read()

        try:
            if not self.direct and phase == "before" and get("name").strip() != b"ai-gateway-dev":
                raise Stop("gateway", "the integrated reader needs the development AI gateway")
            raw = self.direct.balance() if self.direct else get(f"experiment/{EXPERIMENT}")
            state = json.loads(raw, object_pairs_hook=distinct_keys)
            limit = self.direct.limit_usd if self.direct else (FAST_LIMIT if self.fast else 10)
            if not isinstance(state, dict) or state.get("limit_usd") != limit or any(
                    not isinstance(n, int | float) or isinstance(n, bool) or not math.isfinite(n) or n < 0
                    for n in (state.get("limit_usd"), state.get("spent_usd"), state.get("held_usd"))):
                raise ValueError
            if self.fast and round(state["spent_usd"] + state["held_usd"], 10) > limit:
                raise ValueError
        except (OSError, HTTPException, ValueError, OverflowError):
            self.ledger("experiment", phase=phase, unavailable=True)
            raise Stop("gateway", f"could not verify the {experiment} budget") from None
        self.ledger("experiment", phase=phase, experiment=experiment, spent_usd=state["spent_usd"],
                    held_usd=state["held_usd"], limit_usd=state["limit_usd"])
        if phase == "before" and state["spent_usd"] >= state["limit_usd"]:
            raise Stop("gateway", "the reading experiment budget is exhausted")
        if phase == "before" and self.fast:
            self.holds = FastHolds(state)

    def waits(self, step: str, reason: str, why: str) -> None:
        """Tell the run's events that step waits before it asks again, why, and its reason: held (requests under way
        hold the room), retry (the AI gateway answered with an error, or the model's answer is not JSON) or no-answer
        (it did not answer)."""
        if self.events:
            info = {"attempt_id": self.trace.attempt["id"]} if self.pilot else {}
            event(self.events, step, "wait", why=why, reason=reason, **info)

    def token(self) -> str:
        """AI_GATEWAY_TOKEN, read again after a 401 in case it was changed."""
        return setting("AI_GATEWAY_TOKEN")

    def post(self, body: dict, step: str, model: str) -> dict:
        """One generation, embedding or decision request. A 401 fetches a new token. HTTP 429/5xx and network
        errors wait before the next try, the delay Google's answer names, else 15 s doubled per try up to
        300 s, about 18 minutes in all. Fast readings retry throttles but stop on ambiguous server or
        transport errors because the gateway may already have paid for an answer."""
        if self.pilot:
            if not hasattr(self.trace, "ids") or (self.trace.ids and "continuationToken" not in body):
                self.begin(0)
            self.trace.segment += 1
        route = ROUTES.get(model, "generate")
        direct = self.direct
        if direct:
            self.trace.post_try = 1

            prepared = direct.prepare(step, self.trace.retry, self.trace.segment, route, model, body, self.files)
            if isinstance(prepared, bytes):
                return self.exchange(step, route, model, lambda _: prepared)
            # Replay has already been paid for. Only new requests need a budget and a local hold.
            with self.lock:
                if not self.holds:
                    self.budget("before")
                assert self.holds
            return self.holds.dispatch(model, body, self.stopped, lambda: self.exchange(
                step, route, model, lambda _: prepared()))
        data, token, failed, handed = json.dumps(body).encode(), self.token(), "", False
        for attempt in range(TRIES):
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "X-Run": self.run,
                       "X-Step": step}
            if self.pilot:
                headers["X-Experiment"] = EXPERIMENT
                self.trace.post_try = attempt + 1
            req = urllib.request.Request(f"{self.root}/{route}/{model}", data=data, headers=headers)
            try:
                if self.holds:
                    return self.holds.dispatch(model, body, self.stopped, partial(self.answer, req, step))
                return self.answer(req, step)
            except urllib.error.HTTPError as e:
                refused = e.headers.get("X-AI-Gateway") == "refused"
                if refused:
                    self.refused = True
                    self.stopped.set()
                try:
                    answer = e.read().decode(errors="ignore").replace(token, "***")
                except (OSError, HTTPException):
                    answer = "incomplete gateway error response"
                if refused:
                    raise Stop("gateway", answer) from None
                failed, named = f"HTTP {e.code}: {answer[:400]}", retry_delay(answer)
                if e.headers.get("X-AI-Gateway") == "missing" and route == "generate" and not handed:
                    self.hand_over(token, [p["inline_data"]["sha256"] for p in body["contents"][0]["parts"]
                                           if "inline_data" in p])
                    handed = True
                    continue
                if provider_refused(e.code, answer):
                    raise Stop("provider", f"Google refused the AI gateway's account: {failed}") from None
                if e.code == 401 and (fresh := self.token()) != token:
                    token = fresh
                    continue
                if e.code not in (429, 500, 502, 503, 504) or (self.fast and e.code >= 500):
                    raise Stop("request", failed) from None
                reason, why = "retry", f"the AI gateway answered HTTP {e.code}; the request is tried again"
            except (urllib.error.URLError, TimeoutError, ConnectionError, IncompleteRead) as e:
                failed, named = f"network: {str(e).replace(token, '***')}", None
                if self.fast:
                    # The gateway may have paid for an answer that never reached us.
                    raise Stop("request", failed) from None
                reason, why = "no-answer", "the AI gateway did not answer; the request is tried again"
            if attempt < TRIES - 1:
                self.waits(step, reason, why)
                delay = named or min(15 * 2 ** attempt, 300)
                self.ledger("wait", step=step, reason=reason, seconds=delay)
                self.pause(delay)
        raise Stop("tries", failed)

    def hand_over(self, token: str, shas: list[str]) -> None:
        """Only send missing files. Fast workers can transfer distinct digests concurrently."""
        with nullcontext() if self.fast else self.lock:
            for sha in shas:
                with self.file_lock(sha) if self.fast else nullcontext():
                    if self.fast and sha in self.uploaded:
                        continue
                    if self.call("GET", sha, token) != 200:
                        self.upload(sha, token)
                    if self.fast:
                        self.uploaded.add(sha)

    def file_lock(self, sha: str):
        with self.lock:
            return self.file_locks.setdefault(sha, threading.Lock())

    def upload(self, sha: str, token: str) -> None:
        raw = self.files[sha].read_bytes()
        if self.pilot and hashlib.sha256(raw).hexdigest() != sha:
            raise Stop("handover", "a requested file changed during the reading")
        pieces = [raw[i:i + PIECE] for i in range(0, len(raw), PIECE)] or [raw]
        names = [hashlib.sha256(piece).hexdigest() for piece in pieces]
        for name, piece in zip(names, pieces, strict=True):
            # Two large files can share a piece. A single piece already owns the whole-file lock.
            with self.file_lock(name) if self.fast and name != sha else nullcontext():
                if self.fast and name in self.uploaded:
                    continue
                self.call("PUT", name, token, piece)
                if self.fast:
                    self.uploaded.add(name)
        if len(pieces) > 1:
            self.call("POST", sha, token, json.dumps({"pieces": names}).encode())

    def call(self, method: str, sha: str, token: str, data: bytes | None = None) -> int:
        """One request to the AI gateway's /files/<sha>, and its status. Any failure but a GET's 404 stops the run."""
        req = urllib.request.Request(f"{self.root}/files/{sha}", data=data, method=method,
                                     headers={"Authorization": f"Bearer {token}"})
        try:
            with self.transfers if self.fast else nullcontext():
                if self.fast and self.stopped.is_set():
                    raise SiblingStopped
                with urllib.request.urlopen(req, timeout=600) as r:
                    return r.status
        except urllib.error.HTTPError as e:
            if method == "GET" and e.code == 404:
                return 404
            answer = e.read().decode(errors="ignore").replace(token, "***")
            raise Stop("handover", f"handing over the file {sha}: HTTP {e.code}: {answer[:400]}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise Stop("handover", f"handing over the file {sha}: network: {str(e).replace(token, '***')}") from None

    def pause(self, seconds: float) -> None:
        if self.pilot:
            if self.stopped.wait(seconds):
                raise SiblingStopped
        else:
            time.sleep(seconds)

    def attempt(self, req: urllib.request.Request, step: str) -> dict:
        _, kind, model = req.full_url.rsplit("/", 2)

        def fetch(outcome):
            with urllib.request.urlopen(req, timeout=ANSWER_WAIT) as response:
                outcome["response_status"] = 200
                return response.read()

        return self.exchange(step, kind, model, fetch)

    def exchange(self, step: str, kind: str, model: str, send: Callable[[dict], bytes]) -> dict:
        if self.pilot and self.stopped.is_set():
            raise SiblingStopped
        if self.pilot:
            key = uuid.uuid4().hex
            self.trace.ids.append(key)
            self.trace.attempt = {"id": key, "step": step, "kind": kind, "model": model, "retry": self.trace.retry,
                                  "segment": self.trace.segment, "post_try": self.trace.post_try}
            if self.trace.inputs_sha256:
                self.trace.attempt["inputs_sha256"] = self.trace.inputs_sha256
            self.ledger("start")
        outcome: dict = {"status": 0}
        try:
            body = send(outcome)
            outcome = {"status": 200}
            out = json.loads(body, object_pairs_hook=distinct_keys if self.pilot else None)
            if not isinstance(out, dict):
                raise ValueError
            if kind == "generate" and isinstance(out.get("usageMetadata"), dict):
                outcome["usage"] = tokens(out)
            elif isinstance(out.get("usage"), dict):
                outcome["usage"] = out["usage"]
            if self.fast and self.pilot:
                # Bind the raw response to this attempt before validation can discard or expand it.
                text = answer_text(out) if kind == "generate" else json.dumps(out)
                self.trace.answer_digest.update(text.encode())
                outcome["answer_sha256"] = self.trace.answer_digest.hexdigest()
            return out
        except urllib.error.HTTPError as error:
            outcome.update(status=error.code, gateway=error.headers.get("X-AI-Gateway"))
            if self.fast and outcome["gateway"] == "refused":
                self.refused = True
                self.stopped.set()
            if self.pilot and error.code == 502 and outcome["gateway"] == "invalid":
                try:
                    receipt = json.loads(error.read(), object_pairs_hook=distinct_keys)
                except (ValueError, OSError, HTTPException):
                    receipt = None
                if (isinstance(receipt, dict) and receipt.get("error") == "invalid"
                        and valid_usage(receipt.get("usage")) and receipt["usage"]["prompt"] > 0
                        and (kind == "generate" or not (receipt["usage"]["cached"] or receipt["usage"]["output"]))):
                    outcome["usage"] = receipt["usage"]
                raise InvalidReply(outcome.get("usage")) from None
            if error.code == 429:
                outcome["held"] = bool(hold_after(error))
            raise
        except (ValueError, TypeError, OverflowError):
            raise Stop("request", "invalid AI gateway response") from None
        finally:
            self.ledger("end", **outcome)

    def answer(self, req: urllib.request.Request, step: str) -> dict:
        """The answer after waiting out temporary holds. A refusal always wins over a Retry-After header."""
        waited = 0.0
        limit = min(WAITING, 180) if self.pilot else WAITING
        while True:
            try:
                return self.attempt(req, step)
            except urllib.error.HTTPError as e:
                if not (after := hold_after(e)):
                    raise
                if self.pilot:
                    after = max(1.0, after)
                if waited >= limit or (self.pilot and waited + after > limit):
                    raise Stop("held", f"The AI gateway kept this request waiting {limit // 60} minutes for "
                               "requests under way, so a hold may be stuck. Report it: the owner sees what is held on "
                               "the AI gateway's page. A reading continues later with --run-id.") from None
            if not waited:
                self.waits(step, "held", "requests under way hold what is left of the AI gateway's limit")
            self.ledger("wait", step=step, reason="held", seconds=after)
            self.pause(after)
            waited += after


def prompt_contract() -> str:
    """Keep the quality pass's output fields out of the model's instructions."""
    return CONTRACT.read_text().partition("\n// End of reader prompt")[0]


class Reader:
    """Asks each step whose request differs from the one its record holds. With plan it asks nothing and keeps no cut
    of a PDF: it notes each such step and the first part of its request that differs, and goes on with the stored
    answers. With only it gives every other step its stored answer, asks that one step when its request differs, and
    stops the reading there. With stored it asks nothing and gives every step the answer its record holds, also when
    its request differs."""

    def __init__(self, run: Path, intake: dict, model: str, thinking: str, plan: bool = False,
                 only: str | None = None, stored: bool = False, integrated: dict | None = None):
        self.run, self.model, self.thinking, self.plan, self.only = run, model, thinking, plan, only
        self.stored, self.intake, self.integrated = stored, intake, integrated
        self.fast = bool(integrated and integrated.get("fast"))
        self.head = [{"text": TASK + FORMAT + prompt_contract()}]
        self.tender, self.files = tender_parts(intake, run) if not integrated else ([], {})
        self.pages = [(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages") or []]
        self.found = {step_of(name): run / "calls" / name for name in records(run)}
        self.legacy = stored and not integrated and {"krav", "villkor", "form"} <= self.found.keys()
        self.used: set[Path] = set()           # the records this reading keeps or writes
        self.planned: list[tuple[int, str]] = []
        self.changing: set[str] = set()        # with plan: the steps whose answer would be asked again
        self.moved: Path | None = None
        self.direct: Direct | None = None
        self.draw: dict[tuple[str, int], Callable[[], None]] = {}
        self.gateway: Vertex | None = None
        self.live = 0
        self.lock = threading.Lock()

    def ask(self, nn: int, step: str, extra: list, spec, takes: tuple = (), section: str | None = None,
            tender: Choice | None = None, model: str | None = None, thinking: str | None = None,
            head: list[dict] | None = None, check: Callable[[dict], dict] | None = None,
            max_out: int = MAX_OUT) -> dict:
        """The answer of step, whose request starts with head, by default the shared instructions and the result
        format, carries the part of the tender that tender chooses, by default all of it, and ends with extra, the parts
        that carry the answers of the steps in takes, and the closing instruction of spec. It asks model at thinking, by
        default the run's, for an answer of at most max_out tokens. check, when given, makes every answer, asked or
        kept, into the answer passed on. A step that is asked tells its events the name of its section, if it has one,
        and its end the length of each list in the answer passed on."""
        keys, label = spec
        head = self.head if head is None else head
        given = check or (lambda answer: answer)
        old = self.found.get(step)
        record = load(old) if old else None

        def kept() -> dict:
            """The answer record holds, as it is passed on; {} with no record, as in --plan."""
            return given(self._keys(json.loads(record["answer"]), keys) if record else {})

        if self.stored and record is None:
            raise Stop("record", f"step {step} has no record to give its answer")
        if self.stored or self.only not in (None, step):
            if record is None:
                raise Stop("only", f"--only {self.only}: step {step} before it has no record to give its answer")
            assert old
            with self.lock:
                self.used.add(old)
            return kept()
        model, thinking = model or self.model, thinking or self.thinking
        gen = {"responseMimeType": "application/json", "maxOutputTokens": max_out,
               "thinkingConfig": {"thinkingLevel": thinking}}
        tail = [*extra, {"text": label}]
        request = {"contents": [{"role": "user", "parts": head + self.chosen(tender) + tail}],
                   "generationConfig": gen}
        differs = self.differs(record, request, model, head, len(extra))
        # Older lists used a level the gateway no longer accepts. Reuse an otherwise identical record without
        # changing it. Never send that old setting when a document, instruction, model or output limit changes.
        if (record and step.startswith("list-") and spec is BATCH and model == record["model"] == LIST["model"]
                and thinking == "low" and record.get("thinking") == "minimal"):
            legacy = {**gen, "thinkingConfig": {"thinkingLevel": "minimal"}}
            if record["request"] == {**request, "generationConfig": legacy}:
                differs = ""
        if self.plan:
            with self.lock:
                after = next((s for s in takes if s in self.changing), None)
                if differs or after:
                    self.changing.add(step)
                    self.planned.append((nn, f"{step}: asked, {differs}" if differs else
                                         f"{step}: asked when the new answer of {after} differs from the stored one"))
            return kept()
        if not differs:
            assert old and record
            if self.only:
                raise Only(f"{step}: its request is the one its record holds, so nothing was asked")
            with self.lock:
                self.used.add(old)
            return kept()
        path = self.run / "calls" / f"{nn:03d}-{step}.json"
        with step_events(self.run, step, **({"section": section} if section else {})) as end:
            answer = given(self._keys(self._post(nn, step, request, path, old, model, thinking), keys))
            end["found"] = {k: len(v) for k, v in answer.items() if isinstance(v, list)}
        if self.only:
            raise Only(f"{step}: asked, {differs}; the new answer is in {path}"
                       + (f", the one it replaced in {self.moved}" if old else ""))
        return answer

    def chosen(self, tender: Choice | None) -> list[dict]:
        """The parts of the tender that tender chooses, all of them without it. The files they name join the ones the
        AI gateway may be handed."""
        if tender is None:
            return self.tender
        with self.lock:     # one cut of the same pages at a time, so every request names the one that is kept
            parts, named = tender_parts(self.intake, self.run, tender, keep=not (self.plan or self.stored),
                                        verify=bool(self.integrated),
                                        save_cut=self.direct.save_cut if self.direct else None)
            self.files.update(named)
        return parts

    def differs(self, record: dict | None, request: dict, model: str, head: list, extra: int) -> str:
        """Whether request, to model, differs from the one record holds: the model, or the first part that differs,
        in words, or "" when nothing does. A request is read as its head, the part of the tender it carries, the extra
        parts that carry the answers of the steps before it, and the closing instruction; the stored one is read so
        too, with as many parts of head and extra parts."""
        if record is None:
            return "no record"
        if record["model"] != model:
            return f"the model: stored {record['model']}, now {model}"
        old, new = record["request"]["contents"][0]["parts"], request["contents"][0]["parts"]
        if old == new:
            return "" if record["request"] == request else "the output settings (thinking level, output limit)"
        h = len(head)

        def split(parts: list) -> list[list]:
            end = len(parts) - 1
            return [parts[:h], parts[h:end - extra], parts[end - extra:end], parts[end:]]

        k, a, b = next((k, a, b) for k, (a, b) in enumerate(zip(split(old), split(new), strict=True)) if a != b)
        i = first_difference(a, b)
        named = b if i < len(b) else a     # the part as it is now, or as stored when the request no longer carries it
        part = (("the instructions and the result format" if head is self.head else "the instructions") if k == 0 else
                "the tender text" if k == 1 and i == 0 else
                f"the tender part {named[i - 1]['text']}" if k == 1 and "inline_data" in named[i] else
                f"the tender part {named[i]['text']}" if k == 1 else
                f"the part {named[i]['text'].split("\n", 1)[0]}, which carries the answers of the steps before it"
                if k == 2 else "the closing instruction")
        if i == len(a):
            return f"{part}, which the stored request does not carry"
        if i == len(b):
            return f"{part}, which the request no longer carries"
        x, y = a[i].get("text"), b[i].get("text")
        if x is None or y is None:
            return f"{part}, its file"
        c = first_difference(x, y)
        return (f"{part} from character {c}: stored {json.dumps(x[max(0, c - 20):c + 40], ensure_ascii=False)}, now "
                f"{json.dumps(y[max(0, c - 20):c + 40], ensure_ascii=False)}")

    def _post(self, nn: int, step: str, request: dict, path: Path, old: Path | None, model: str, thinking: str):
        """Ask model, then keep the record in path and move the one it replaces, old, aside. An answer that is not
        whole is kept in <nnn>-<step>.incomplete.json beside path, and one kept there before is moved aside. One that
        ends with STOP but is not JSON is asked once more, and the events say so: on a tender of 402 pages one batch of
        14 wrote an invalid escape in a quote, and the same request asked again answered whole (18 Dec 2026). A second
        such answer, or one that ends for another reason, stops the run."""
        with self.lock:
            gateway = self.gateway = self.gateway or Vertex(f"{self.run.parent.name}/{self.run.name}", self.files,
                                                            self.run, direct=self.direct)
        bad = path.with_name(f"{nn:03d}-{step}.incomplete.json")

        def keep(record: dict) -> str:
            """Keep an answer that is not whole in bad, and say where."""
            if bad.exists():
                self.put_aside(bad)
            save(bad, record)
            return f"{step}: the answer is not complete ({record['finish']}); its raw text is kept in {bad}"

        record, answer = self._answer(gateway, step, request, model, thinking)
        if answer is None and record["finish"].startswith("STOP"):
            gateway.waits(step, "retry", keep(record) + "; the same request is asked again")
            record, answer = self._answer(gateway, step, request, model, thinking)
        if answer is None:
            most = request["generationConfig"]["maxOutputTokens"]
            raise Stop("cut" if record["finish"] == "MAX_TOKENS" or record["usage"]["output"] >= most else
                       "incomplete", keep(record))
        if old:
            self.put_aside(old)
        save(path, record)
        with self.lock:
            self.used.add(path)
        return answer

    def _answer(self, gateway: Vertex, step: str, request: dict, model: str, thinking: str
                ) -> tuple[dict, dict | list | None]:
        """Ask model once, in segments until the answer ends or reaches the request's answer limit: the record of the
        answer, and the answer, or None when it ends with another finish reason than STOP or is not JSON."""
        print(f"{step}: asking {model}", flush=True)
        t0 = datetime.now(UTC)
        started = t0.isoformat(timespec="microseconds" if self.integrated else "seconds")
        with self.lock:
            self.live += 1
        most = request["generationConfig"]["maxOutputTokens"]
        outs = [gateway.post(request, step, model)]
        continued = set()
        interrupted = None
        while ((last := candidate(outs[-1])).get("finishReason") == "CONTINUATION" and last.get("continuationToken")
               and sum(tokens(out)["output"] for out in outs) < most):
            if self.integrated:
                token = last["continuationToken"]
                if not isinstance(token, str) or token in continued or tokens(outs[-1])["output"] <= 0:
                    break
                continued.add(token)
            try:
                outs.append(gateway.post(request | {"continuationToken": last["continuationToken"]}, step, model))
            except Stop as error:
                if not self.integrated:
                    raise
                interrupted = error
                break
        text = "".join(answer_text(out) for out in outs)
        counts = [tokens(out) for out in outs]
        usage = {k: sum(c[k] for c in counts) for k in counts[0]}
        finish = last.get("finishReason") or f"none ({outs[-1].get('promptFeedback')})"
        if self.integrated and usage["output"] > most and not interrupted:
            finish = "MAX_TOKENS"
        seconds = round((datetime.now(UTC) - t0).total_seconds(), 4 if self.integrated else 1)
        record = {"step": step, "model": model, "version": outs[-1].get("modelVersion"),
                  "thinking": thinking, "started": started, "seconds": seconds,
                  "finish": finish, "segments": len(outs), "usage": usage, "answer": text, "request": request}
        if interrupted:
            interrupted.partial = record
            raise interrupted
        try:
            hook = distinct_keys if self.integrated else None
            answer = json.loads(text, object_pairs_hook=hook) if finish == "STOP" else None
        except ValueError:
            joined = f" joined from {len(outs)} segments" if len(outs) > 1 else ""
            answer, record["finish"] = None, f"STOP, but the answer{joined} is not JSON"
        print(f"  {step}: {record['seconds']} s, {record['finish']}, prompt {usage['prompt']} (cached "
              f"{usage['cached']}), output {usage['output']}", flush=True)
        return record, answer

    def put_aside(self, record: Path) -> None:
        """Move a record to this invocation's calls-<time>/."""
        with self.lock:
            self.moved = self.moved or aside(self.run)
            self.moved.mkdir(parents=True, exist_ok=True)
            shutil.move(record, self.moved / record.name)

    def put_aside_unused(self) -> None:
        """Move aside each record in calls/ that this reading neither kept nor wrote, so its result is built from
        every record there."""
        for name in records(self.run):
            if self.run / "calls" / name not in self.used:
                self.put_aside(self.run / "calls" / name)

    @staticmethod
    def _keys(answer, keys) -> dict:
        if len(keys) == 1 and isinstance(answer, list):
            answer = {keys[0]: answer}
        return {k: answer[k] for k in keys if isinstance(answer, dict) and k in answer}


def named(pages) -> str:
    """Pages, each document's in a run from its first to its last, as the text that names them: "D1 sida 1–3, D2 sida
    1"."""
    out = []
    for d, run in groupby(pages, key=lambda dp: dp[0]):
        ps = [p for _, p in run]
        out.append(f"{d} sida {ps[0]}" + (f"–{ps[-1]}" if len(ps) > 1 else ""))
    return ", ".join(out)


Batch = tuple[Page, ...]    # the pages of one document that one request of the list reads, in intake's order
Row = dict                  # a row of the list as a request writes it: {"text", "cat", "refs": [{"d", "p", "q"}]}


def batches(intake: dict) -> list[Batch]:
    """Every page of the tender once, in intake's order, each document cut in near-equal runs of at most LIST_PAGES
    pages, as many as it takes. A file with no page is in no batch."""
    out: list[Batch] = []
    for f in intake["files"]:
        pages = [(f["id"], p["p"]) for p in f.get("pages") or []] if "id" in f else []
        if not pages:
            continue
        size = -(-len(pages) // -(-len(pages) // LIST_PAGES))
        out += [tuple(pages[i:i + size]) for i in range(0, len(pages), size)]
    return out


def batch_head(batch: Batch) -> list[dict]:
    """The instructions of the request that reads batch: the pages it carries, and the rules of TASK without its first
    paragraph, which says that the whole tender follows."""
    return [{"text": "Du är en erfaren svensk elkalkylator. Nedan finns sidor ur ett förfrågningsunderlag, text per "
             f"sida: {named(batch)}. Övriga sidor och dokument läses parallellt av andra. Svara med ett enda "
             "JSON-objekt. All text på svenska.\n\n" + TASK.split("\n\n", 1)[1]}]


def tender_lines(run: Path, intake: dict) -> dict:
    """The printed lines of every page of each document intake read, b/lines/<doc>.json in run, by document id."""
    return {f["id"]: indexed_lines(f, load(run / "b" / "lines" / f"{f['id']}.json"))
            for f in intake["files"] if f["kind"] in READ}


def checked(answer: dict, lines: dict, step: str) -> dict:
    """The answer of the batch step with each ref removed whose quote check.py finds on no page of its document, each
    kept ref as the model wrote it, and a row whose every ref is removed kept; and under dropped each ref removed, as
    report.json lists a dropped ref, with step as its item."""
    rows, dropped = [], []
    for row in answer.get("krav") or []:
        if not isinstance(row, dict):
            continue
        refs = row["refs"] if isinstance(row.get("refs"), list) else []
        kept = [r for r in refs if place(r, lines)]
        dropped += [unplaced("krav", step, r) for r in refs if r not in kept]
        rows.append({**row, "refs": kept})
    return {**answer, "krav": rows, "dropped": dropped}


def pictures(batch: Batch, answer: dict) -> set[Page]:
    """The pages of batch that must be seen as a picture to be read right: each one its answer does not say its text
    is enough for."""
    said = [s for s in answer.get("sidor") or [] if isinstance(s, dict)]
    return set(batch) - {(s.get("d"), s.get("p")) for s in said if s.get("bild") is False}


def listing(reader: Reader, dropped: list[dict] | None = None, *, progress: preview.Ordinary | None = None
            ) -> tuple[list[Row], frozenset[Page]]:
    """The list of what the tender asks, before it is numbered, and the pages that must be seen as a picture to be
    read right, as (document id, page number). The batches are asked side by side, at most LIST_AT_ONCE at once,
    list-1, list-2 ..., each with the text of its pages and no file, and each answer's quotes are checked as it
    arrives; each ref the check removed is added to dropped, as report.json lists it. The rows are the batches' rows in
    the batches' order, and no request merges them."""
    lines = tender_lines(reader.run, reader.intake)
    parts = batches(reader.intake)

    def ask(i: int) -> dict:
        step = f"list-{i + 1}"

        def verify(answer):
            result = checked(answer, lines, step)
            if progress:
                progress.add(i, parts[i], answer, lines)
            return result

        return reader.ask(i + 1, step, [], BATCH, tender=Choice(frozenset(parts[i]), frozenset()),
                          head=batch_head(parts[i]), check=verify, **LIST)

    with ThreadPoolExecutor(LIST_AT_ONCE) as pool:
        answers = list(pool.map(ask, range(len(parts))))
    if dropped is not None:
        dropped += [d for a in answers for d in a["dropped"]]
    rows = [row for a in answers for row in a["krav"]]
    return rows, frozenset(p for batch, a in zip(parts, answers, strict=True) for p in pictures(batch, a))


def number_rows(krav: list[dict]) -> None:
    """Assign K1, K2 ... in the order answered, before linking the frame and posts."""
    for n, k in enumerate(krav, 1):
        k["id"] = f"K{n}"


def listed(krav: list[dict]) -> list[dict]:
    """The numbered list as a request part."""
    number_rows(krav)
    return [{"text": "KRAV\n" + json.dumps(krav, ensure_ascii=False)}]


def pages_of(items) -> frozenset[Page]:
    """The pages items name, each item {"d": a document id, "p": a page number or a list of them}, as a ref names its
    page and the frame its sections' pages."""
    out = set()
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and isinstance(it.get("d"), str):
            ps = p if isinstance(p := it.get("p"), list) else [p]
            out |= {(it["d"], n) for n in ps if isinstance(n, int)}
    return frozenset(out)


def quoted(items: list) -> frozenset[Page]:
    """The pages the refs of items quote."""
    return pages_of([r for it in items if isinstance(it, dict) for r in it.get("refs") or []])


def section_steps(frame: dict) -> tuple[list[dict], list[str]]:
    secs = [s for s in frame.get("sections") or [] if isinstance(s, dict)]
    return secs, ["posts-" + re.sub(r"[^\w.-]+", "_", str(s.get("k"))) for s in secs]


def calculation(reader: Reader, krav: list[dict], lists: tuple[str, ...]) -> tuple[dict, list[str]]:
    """The draft of the calculation, given the list krav that the steps lists wrote: the list numbered K1, K2 ..., the
    frame built from it, and the posts of each section asked in parallel, at most AT_ONCE at once; and the steps that
    wrote the posts. The frame's record follows the list's. The frame's request carries the whole tender. A section's
    posts request carries the frame, the rows of the list its posts take, and the text and the PDFs of its pages. Its
    pages are those the frame names for it and for every section, those its rows and the frame's tables quote, and the
    page each copy among them repeats. A page the tender does not have is left out."""
    every = frozenset(reader.pages)
    # A copy goes as a pointer to the page it repeats, with no text and, when its whole file is copies, no PDF.
    original = {(f["id"], p["p"]): (d, int(n)) for f in reader.intake["files"] if "id" in f
                for p in f.get("pages") or [] if p.get("duplicate_of")
                for d, _, n in [p["duplicate_of"].rpartition(" p")]}
    n = len(lists) + 1
    frame = reader.ask(n, "frame", listed(krav), FRAME, lists, **CALCULATION)
    secs, steps = section_steps(frame)
    pages = given if isinstance(given := frame.get("pages"), dict) else {}
    own = by if isinstance(by := pages.get("sections"), dict) else {}
    common = pages_of(pages.get("all")) | quoted([r for t in frame.get("tables") or [] if isinstance(t, dict)
                                                  for r in t.get("rows") or []])

    def posts(i):
        k, name = secs[i].get("k"), secs[i].get("name")
        takes = {str(n) for o in frame.get("outline") or [] if isinstance(o, dict) and str(o.get("sec")) == str(k)
                 for n in o.get("krav") or []}
        rows = [r for r in krav if r["id"] in takes]
        shown = every & (pages_of(own.get(str(k))) | common | quoted(rows))
        shown |= {original[p] for p in shown if p in original}
        ram = [{"text": "RAM\n" + json.dumps({"krav": rows, **frame}, ensure_ascii=False)}]
        spec = (POSTS[0], POSTS[1].format(k=k, name=name))
        return reader.ask(n + 1 + i, steps[i], ram, spec, (*lists, "frame"),
                          name if isinstance(name, str) else None, tender=Choice(shown, shown), **CALCULATION)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        written = [p for a in pool.map(posts, range(len(secs))) for p in a.get("posts") or []]
    return {"krav": krav, **frame, "posts": written}, steps


def piles(pages: list[Page]) -> list[list[Page]]:
    """Every page of the tender once, in intake's order, in piles of at most PAGES pages: each document whole, and one
    longer than PAGES cut every PAGES pages, each part of it as a document of its own."""
    out: list[list[Page]] = []
    for _, run in groupby(pages, key=lambda dp: dp[0]):
        doc = list(run)
        for part in (doc[i:i + PAGES] for i in range(0, len(doc), PAGES)):
            if not out or len(out[-1]) + len(part) > PAGES:
                out.append([])
            out[-1] += part
    return out


def closing(reader: Reader, draft: dict, steps: list[str], lists: tuple[str, ...]) -> dict:
    """The draft with the answers of the closing requests, asked side by side once the posts, steps, are written: the
    flags, the checklist and the products, and the counts, each given the calculation and no part of the tender; and
    for each pile of pages the documents with their page summaries and the fields of the tender form on those pages,
    given the text and the PDFs of those pages alone. The form's fields are joined in the order of the piles, which is
    the tender's."""
    contract = FORMAT + prompt_contract()
    calculated = [{"text": TASK.replace(WHOLE, CALCULATED) + contract}]
    some = [{"text": TASK.replace(WHOLE, SOME) + contract}]
    kalkyl = [{"text": "KALKYL\n" + json.dumps(draft, ensure_ascii=False)}]
    judges = [*((step, spec, CALCULATION) for step, spec in REVIEW.items()), ("antal", TALLY, COUNTING)]
    piled = piles(reader.pages)
    n = len(lists) + 2 + len(steps)

    def judge(i: int) -> dict:
        step, spec, settings = judges[i]
        return reader.ask(n + i, step, kalkyl, spec, (*lists, "frame", *steps),
                          tender=Choice(frozenset(), frozenset()), head=calculated, **settings)

    def summarise(i: int) -> dict:
        pile = piled[i]
        pages = ", ".join(f"{d} sida {spans([p for _, p in run])}" for d, run in groupby(pile, key=lambda dp: dp[0]))
        return reader.ask(n + len(judges) + i, f"docs-{i + 1}", [], (DOCS[0], DOCS[1].format(pages=pages) + FORM),
                          tender=Choice(frozenset(pile), frozenset(pile)), head=some, **CALCULATION)

    out = {**draft, "docs": [], "form": []}
    with ThreadPoolExecutor(len(judges) + len(piled)) as pool:
        jobs = [pool.submit(judge, i) for i in range(len(judges))] + [pool.submit(summarise, i)
                                                                      for i in range(len(piled))]
        for job in jobs:
            got = job.result()
            out["docs"] += got.pop("docs", None) or []
            out["form"] += got.pop("form", None) or []
            out.update(got)
    return out


def legacy_draft(reader: Reader) -> dict:
    """Replay the ordinary reading before list batches. Only stored answers enter this path. Its form
    was separate, and each docs answer covered the next 100 pages across document boundaries."""
    def take(step: str, keys: tuple[str, ...]) -> dict:
        path = reader.found.get(step)
        if not path:
            raise Stop("record", f"step {step} has no record to give its answer")
        try:
            record = load(path)
            # A reused answer keeps its original number as sections are added or removed.
            # Match the named step and its recorded hash, allowing different steps to share a number.
            number = int(path.name.partition("-")[0])
            if (number < 1 or path.name != f"{number:02d}-{step}.json" or path in reader.used
                    or not isinstance(record, dict)
                    or record.get("step") != step or record.get("finish") != "STOP"):
                raise Stop("record", f"step {step} has a mismatched or incomplete record")
            answer = reader._keys(json.loads(record["answer"]), keys)
        except (KeyError, TypeError, ValueError):
            raise Stop("record", f"step {step} has no readable recorded answer") from None
        if not answer:
            raise Stop("record", f"step {step} has none of the expected fields in its recorded answer")
        reader.used.add(path)
        return answer

    krav = [row for step in ("krav", "villkor") for row in take(step, (step,))[step] or [] if isinstance(row, dict)]
    number_rows(krav)
    frame = take("frame", FRAME[0])
    _, steps = section_steps(frame)
    posts = [p for step in steps for p in take(step, POSTS[0])["posts"] or []]
    draft = {"krav": krav, **frame, "posts": posts, "docs": []}
    for step, (keys, _) in REVIEW.items():
        draft.update(take(step, keys))
    draft.update(take("form", ("form",)))
    for i in range(1, math.ceil(len(reader.pages) / 100) + 1):
        draft["docs"] += take(f"docs-{i}", ("docs",))["docs"] or []
    draft.update(take("antal", TALLY[0]))
    return draft


def read(reader: Reader, *, progress: preview.Ordinary | None = None) -> dict:
    """The model's draft: the list, the frame built from it, posts per section, review, the tender form's fields, the
    documents with their page summaries, and the counts the calculation rests on; and under dropped each ref of the
    list that its check removed, which no request carries."""
    if reader.integrated:
        from pipeline.integrated import whole
        return whole(reader, reader.integrated)
    if reader.legacy:
        return legacy_draft(reader)
    dropped: list[dict] = []
    krav, _ = listing(reader, dropped, progress=progress)
    lists = tuple(f"list-{i}" for i in range(1, len(batches(reader.intake)) + 1))
    return closing(reader, *calculation(reader, krav, lists), lists) | {"dropped": dropped}
