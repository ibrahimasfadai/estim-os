"""Read (model): a request carries the tender or pages of it; the answer is asked in bounded pieces, so no answer has
to fit a whole bundle inside the model's output limit. First the list of what the tender asks, alone, before any
calculation exists: requests side by side, each over whole documents, write its rows, the contract terms among them;
code checks each quote as an answer arrives, and one request groups the rows that are one demand, which code merges.
Then the frame (project facts, sections, quantity tables with the figures several sections share, the outline that
names every post and the entries of the list it takes, and each section's pages) from the whole tender, then the posts
of each section in parallel, each from its own pages, then the review as two parallel requests (flags; checklist and
products) and beside them the fields of the tender form, the documents with a summary per page, at most PAGES pages a
request, and the counts the calculation rests on. Code numbers the entries K1, K2 ... in the order of the list.

A request names each file of the tender by the sha256 of its bytes; the AI gateway keeps the files and puts each in
(ai_gateway/README.md). Each request leaves a record in calls/<nn>-<step>.json with the request as sent. A step is kept
when the request it would send now, to the same model, equals the one its record holds; otherwise it is asked again
and the record it replaces is moved aside to calls-<time>/. The model and the thinking level are the run's, and run.py
refuses other flags, unless a step names its own. A step's request carries the answers of the steps it takes, so a
changed answer makes each step that takes it ask again.
The model gives an answer in segments of at most 65,536 tokens: one that ends with the finish reason CONTINUATION
carries a token, and the same request with that token asks for the next. The reader asks until the answer ends and
keeps the segments as one answer, their text joined and their tokens summed, and asks no more once they reach the
step's limit, MAX_OUT unless the step names its own. An answer that is not whole is kept in
calls/<nn>-<step>.incomplete.json. One that ends with STOP but is not JSON is asked once more; a second such answer, or
one that ends with another finish reason, stops the run, and one that reached its limit stops it as cut.
The shared part of the requests (instructions, contract, and the whole tender in all but the list's and the posts')
comes first and is byte-identical, so Gemini's implicit cache can serve it; explicit caches are not offered for Gemini
4 models.
"""
import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from typing import NamedTuple

import pypdfium2 as pdfium

from pipeline import Refused, data_dir, event, load, save, step_events
from pipeline.check import place, unplaced
from pipeline.intake import READ

HERE = Path(__file__).resolve().parent
CONTRACT = HERE.parent / "app" / "src" / "types" / "bundle.ts"   # the result format, defined once in the app
MAX_OUT = 131072  # tokens of one answer, its thinking included, over all its segments: two of the model's segments
TRIES = 8
ANSWER_WAIT = 1860  # seconds a request waits for its answer: longer than the 1800 after which Cloud Run ends a request
                    # to the AI gateway (ai_gateway/golive.sh), so the reader never asks again while an answer is due
WAITING = 4 * 3600  # seconds a request waits in all while the AI gateway says requests under way hold the room: 15
                    # section requests side by side of at most 15 minutes each, ahead of it one at a time
PIECE = 16 * 2 ** 20  # bytes of a file handed over in one request: Cloud Run takes 32 MiB a request
# Pages summarised by one request. In the frame, the summaries of 400 pages were 62 % of an answer that reached the
# output limit; a request of 100 pages used at most 27 %.
PAGES = 100
# Characters of page text in one request of the list; a larger document is a request alone. On the tender of 402 pages
# that makes 14 requests, and the AF, the E-BSK and the fire safety description, which held most of its rows, are each
# a request alone or with one page more. Each of them, asked alone with the list's wording, ended in one segment in 95
# to 199 s (17 Dec 2026). At 60,000 the E-BSK and an appendix, which listed 142 and 57 rows alone, share a request.
SIZE = 50000
# The list's requests and its merge name their own model. Less thinking shortened the list on both models (17 Dec 2026).
BATCH_MODEL, MERGE_MODEL, LIST_THINKING = "gemini-4-hydrogen", "gemini-4-neon", "high"
# Requests of one step asked at once, the list's batches and the posts' sections alike: the AI gateway holds each
# request under way at its worst case against the day's limit (ai_gateway/README.md).
AT_ONCE = 16
FORMAT = "\nKONTRAKT (TypeScript)\n"   # in every request, the result format follows this line

TASK = """Du är en erfaren svensk elkalkylator. Nedan finns ett helt förfrågningsunderlag så som det kom in:
varje dokument med id (D1, D2 ...), text per sida, och PDF-filerna bifogade så att du också kan se sidorna.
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
# side each read whole documents and get the list of every file, so each knows what the others read: requests of 7
# pages wrote 407 to 659 rows of 87 pages where one request wrote 170 to 240, and one that saw only pages of the fire
# safety description listed 54 to 64 rows from it, where one request over the whole tender lists 5 to 12. One request a
# document with this wording, on gemini-4-hydrogen at thinking high, kept all 108 priced rows that three readings of the
# whole tender share (17 Dec 2026).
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
# with an AF and not on the next. No reading has yet asked a request over whole documents for them. A term the tender
# itself leaves open is a row that says so and quotes the sentence that leaves it open, and so is a term that needs an
# amount, percentage or date its document gives nowhere: on that tender the result named a security without saying its
# amount was not given. Asked to say so of any term whose amount, time or scope was not given, the request said it of
# general duties too: 17 to 26 of 26 to 33 such rows a reading were empty and up to 2 were false.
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
         "besked, som lämnar en uppgift tom eller som hänvisar till en handling som inte finns i underlaget: säg i "
         "text vad som är öppet och citera den meningen. Säg också i text när ett villkor behöver ett belopp, en "
         "procentsats eller ett datum för att kunna prissättas eller uppfyllas och dess dokument inte anger det "
         "någonstans. Skriv inte att något saknas om ett allmänt åtagande som aldrig anger sådant. För ett villkor är "
         "q hela den mening där just det villkoret står, kopierad exakt ur den sidans text, också när meningen går "
         "över flera rader.\n"
         "sidor har en rad för varje sida här: {\"d\": dokument-id, \"p\": sida, \"bild\": true när sidan måste ses "
         "som bild för att läsas rätt, false när dess text räcker}.\n"
         "Ta bara med det som står på sidorna här.")
# The merge gets every row, numbered, and the list of every file, but no part of the tender. It answers with groups of
# row numbers, each the same row written twice or two sources of one demand, and never yes or no of a pair. Code
# merges each group, so no row is written again: the time of a request follows the tokens it writes, on 17 Dec about
# 157 a second on gemini-4-neon at thinking high. In the stored result of the tender of 402 pages 63 of 271 rows quote
# more than one document, so a merged row keeps every ref of its group.
MERGE = (("groups",),
         "Svara nu ENDAST med {\"groups\": [...]}. Samma krav kan stå på flera rader i RADER: en läsare skrev samma "
         "rad två gånger, eller flera dokument ställer samma krav. Varje grupp är {\"rows\": [nr för raderna i "
         "gruppen], \"kind\": \"samma\" när raderna är samma rad skriven flera gånger, \"källor\" när raderna är "
         "flera källor till samma krav}. Raderna i en grupp blir en rad med alla deras citat, med texten och slaget "
         "från den rad som står först i gruppen, så skriv först den rad som bäst säger kravet. En rad som inte är "
         "samma krav som någon annan rad står inte i någon grupp och står kvar som den är. Ingen rad står i mer än "
         "en grupp. Rader som bara liknar varandra, till exempel samma arbete i två olika rum eller två villkor med "
         "var sitt belopp, är olika rader. En rad av slaget huvudentreprenör och en rad av slaget arbete med samma "
         "citat är olika rader: den ena är huvudentreprenörens åtagande, den andra elentreprenörens del av det.")
# The frame also decides the outline: every post of the calculation as {nr, sec, name, krav}. One request allocates
# the work and the entries, so the section requests that run in parallel cannot both write the same work.
# It writes the figures more than one section uses in the table shared: three tries of one section's posts assumed a
# length the tender does not state as 4,500, 4,800 and 3,800 m, each section alone (#198). And it names each section's
# pages, so a section's posts request carries those and not the whole tender of about 608,000 tokens.
FRAME = (("meta", "overview", "sections", "tables", "crew", "fill", "outline", "aside", "pages"),
         "Listan över vad underlaget kräver finns nedan (KRAV), varje rad med sitt id. Bygg kalkylen ur den. Svara nu "
         "ENDAST med nycklarna: meta, overview, sections, tables, crew, fill, outline, aside, pages. Sektionerna ska "
         "tillsammans täcka hela kalkylen. outline är dispositionen: en lista med alla kalkylens poster som "
         "{nr, sec, name, krav}, numrerade sektion.löpnummer (1.1, 1.2 ...), där krav är id för de rader i KRAV som "
         "posten tar. Varje arbete och varje material står i exakt en post, och allmänna poster (etablering, "
         "arbetsledning, dokumentation) står en gång. Varje rad i KRAV av slaget arbete eller material tas av en post, "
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
# Frame and posts ask a faster model for a shorter answer: on one try of the old requests at low thinking,
# gemini-4-hydrogen answered 2 to 4 times faster than gemini-4-neon, and the stored frame of a 402-page tender wrote
# 49,928 tokens with its thinking (#198). The list names its own models above, and the other steps ask the run's.
CALCULATION = {"model": "gemini-4-hydrogen", "thinking": "high", "max_out": 65536}
# The tender form gets a request of its own, given the tender alone: the requirement list holds what the tender puts on
# the electrical contractor, and a form's fields (a price, a name, a signature) are not obligations. Code checks the
# quote of each field's label and of each answer, and fills a field only with an answer whose quote checked.
FORM = (("form",),
        "Svara nu ENDAST med {\"form\": [...]}: fälten i anbudsformuläret. Ett anbudsformulär är en blankett i "
        "underlaget som anbudsgivaren ska fylla i och lämna med anbudet, till exempel ett anbudsformulär, en "
        "prisbilaga eller en à-prislista med tomma rutor. Har underlaget ingen sådan blankett, svara {\"form\": []}. "
        "Ett fält är en ruta eller rad där anbudsgivaren ska skriva något: ett belopp, ett antal, en uppgift, ett Ja "
        "eller en underskrift. Står flera ledtexter i samma ruta, till exempel namn, adress och telefon, är varje "
        "ledtext ett eget fält. Ta med varje fält i blanketten i den ordning det står, också fält för andra yrken än "
        "el. Text som bara förklarar eller ställer ett villkor, utan en ruta att fylla i, är inget fält.\n"
        "Varje fält är {\"section\": rubriken i blanketten som fältet står under, \"label\": fältets ledtext som "
        "den står, \"kind\": slag, \"unit\": enheten som blanketten skriver vid fältet (till exempel kr, kr/tim, %) "
        "eller \"\", \"refs\": [{\"d\": dokument-id, \"p\": sida, \"q\": fältets ledtext kopierad exakt ur den "
        "sidans text}], \"answer\": null eller {\"value\": svaret, \"refs\": [{\"d\": dokument-id, \"p\": sida, "
        "\"q\": ordagrant citat där underlaget anger svaret}]}}. Står samma ledtext flera gånger på sidan, citera "
        "också raden närmast före, så att citatet bara står en gång på sidan, och kopiera då varje tecken mellan "
        "raderna, också | mellan rutorna. kind är ett av:\n"
        "price: ett belopp eller ett pris i kronor.\n"
        "pct: en procentsats.\n"
        "number: ett antal, till exempel veckor.\n"
        "text: allt annat, till exempel en uppgift i ord, ett namn, ett datum, ett Ja eller en underskrift.\n"
        "answer sätts bara när underlaget självt anger det som ska stå i fältet, med ett citat där det står. Ett "
        "pris, en procentsats, anbudsgivarens egna uppgifter, ett intygande och en underskrift fyller anbudsgivaren "
        "i själv: då är answer null.")
# The documents and a summary per page, given the tender alone, at most PAGES pages a request: asked in the frame, the
# summaries grew with the tender's pages until the frame's answer reached the output limit.
DOCS = (("docs",),
        "Svara nu ENDAST med {{\"docs\": [...]}} för dessa sidor: {pages}. Ett objekt per dokument som har sidor här, "
        "med id, name, short, group, type och relevant enligt Doc i kontraktet, sheet för en ritning, och pages som "
        "[{{\"p\": sidnummer, \"summary\": vad sidan innehåller}}] med en rad för varje sida som listas här och inga "
        "andra. Övriga sidor sammanfattas parallellt av andra.")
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
    """The step a record's file name, <nn>-<step>.json, names."""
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


def tender_parts(intake: dict, run: Path, choice: Choice | None = None, keep: bool = True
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


def tokens(out: dict) -> dict[str, int]:
    """The tokens of one generateContent answer: the prompt, the part of it cached, and the output, which is the answer
    and the thinking together, and the thinking alone."""
    usage = out.get("usageMetadata") or {}
    prompt, thoughts = int(usage.get("promptTokenCount") or 0), int(usage.get("thoughtsTokenCount") or 0)
    return {"prompt": prompt, "cached": int(usage.get("cachedContentTokenCount") or 0),
            "output": max(int(usage.get("candidatesTokenCount") or 0) + thoughts,
                          int(usage.get("totalTokenCount") or 0) - prompt),
            "thoughts": thoughts}


class Vertex:
    """The way to the model is the AI gateway (ai_gateway/README.md): it counts each request against the owner's limits
    and asks Vertex AI as its own identity. Its address and this caller's token are AI_GATEWAY_URL and AI_GATEWAY_TOKEN,
    each from the environment or $ESTIM_DATA/.env. Each request names its run and step in the headers X-Run and X-Step.
    The AI gateway's own refusal, a 429 with the header X-AI-Gateway, stops the run at once, and so does Google's
    refusal of the AI gateway's account or its permission, which the AI gateway passes on. Its 429 with Retry-After
    says that requests under way hold what is left of a limit: the request waits for them and does not count it as a
    try. A request names the model in its address, and files of `files` by their sha256; when the AI gateway answers
    that it lacks one, the reader hands over the files the request names and asks again, once."""

    def __init__(self, run: str, files: dict[str, Path] | None = None, events: Path | None = None):
        self.root = setting("AI_GATEWAY_URL").rstrip("/")
        self.run, self.files, self.events = run, files or {}, events
        self.lock = threading.Lock()

    def waits(self, step: str, reason: str, why: str) -> None:
        """Tell the run's events that step waits before it asks again, why, and its reason: held (requests under way
        hold the room), retry (the AI gateway answered with an error, or the model's answer is not JSON) or no-answer
        (it did not answer)."""
        if self.events:
            event(self.events, step, "wait", why=why, reason=reason)

    def token(self) -> str:
        """AI_GATEWAY_TOKEN, read again after a 401 in case it was changed."""
        return setting("AI_GATEWAY_TOKEN")

    def post(self, body: dict, step: str, model: str) -> dict:
        """One generateContent call to model. A 401 fetches a new token. Each request is tried TRIES times in all; HTTP
        429/5xx and network errors wait before the next try, the delay Google's answer names, else 15 s doubled per try
        up to 300 s, about 18 minutes in all. The last failure stops the run."""
        data, token, failed, handed = json.dumps(body).encode(), self.token(), "", False
        for attempt in range(TRIES):
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "X-Run": self.run,
                       "X-Step": step}
            req = urllib.request.Request(f"{self.root}/generate/{model}", data=data, headers=headers)
            try:
                return self.answer(req, step)
            except urllib.error.HTTPError as e:
                if e.headers.get("X-AI-Gateway") == "refused":    # never tried again: it says to stop
                    raise Stop("gateway", e.read().decode(errors="ignore")) from None
                answer = e.read().decode(errors="ignore").replace(token, "***")
                failed, named = f"HTTP {e.code}: {answer[:400]}", retry_delay(answer)
                if e.headers.get("X-AI-Gateway") == "missing" and not handed:
                    self.hand_over(token, [p["inline_data"]["sha256"] for p in body["contents"][0]["parts"]
                                           if "inline_data" in p])
                    handed = True
                    continue
                if provider_refused(e.code, answer):
                    raise Stop("provider", f"Google refused the AI gateway's account: {failed}") from None
                if e.code == 401 and (fresh := self.token()) != token:
                    token = fresh
                    continue
                if e.code not in (429, 500, 502, 503, 504):
                    raise Stop("request", failed) from None
                reason, why = "retry", f"the AI gateway answered HTTP {e.code}; the request is tried again"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                failed, named = f"network: {str(e).replace(token, '***')}", None
                reason, why = "no-answer", "the AI gateway did not answer; the request is tried again"
            if attempt < TRIES - 1:
                self.waits(step, reason, why)
                time.sleep(named or min(15 * 2 ** attempt, 300))
        raise Stop("tries", failed)

    def hand_over(self, token: str, shas: list[str]) -> None:
        """Hands the AI gateway each of the files shas names that it does not have, asking first, one thread at a time,
        so a file is handed over once. A file larger than PIECE goes in pieces, each kept under its own sha256, and the
        AI gateway joins them."""
        with self.lock:
            for sha in shas:
                if self.call("GET", sha, token) == 200:
                    continue
                raw = self.files[sha].read_bytes()
                pieces = [raw[i:i + PIECE] for i in range(0, len(raw), PIECE)] or [raw]
                names = [hashlib.sha256(piece).hexdigest() for piece in pieces]
                for name, piece in zip(names, pieces, strict=True):
                    self.call("PUT", name, token, piece)
                if len(pieces) > 1:
                    self.call("POST", sha, token, json.dumps({"pieces": names}).encode())

    def call(self, method: str, sha: str, token: str, data: bytes | None = None) -> int:
        """One request to the AI gateway's /files/<sha>, and its status. Any failure but a GET's 404 stops the run."""
        req = urllib.request.Request(f"{self.root}/files/{sha}", data=data, method=method,
                                     headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if method == "GET" and e.code == 404:
                return 404
            answer = e.read().decode(errors="ignore").replace(token, "***")
            raise Stop("handover", f"handing over the file {sha}: HTTP {e.code}: {answer[:400]}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise Stop("handover", f"handing over the file {sha}: network: {str(e).replace(token, '***')}") from None

    def answer(self, req: urllib.request.Request, step: str) -> dict:
        """The answer to req, after waiting out the AI gateway's Retry-After, WAITING seconds at most in all."""
        waited = 0.0
        while True:
            try:
                with urllib.request.urlopen(req, timeout=ANSWER_WAIT) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if e.code != 429 or not (after := float(e.headers.get("Retry-After") or 0)):
                    raise
                if waited >= WAITING:
                    raise Stop("held", f"The AI gateway kept this request waiting {WAITING // 60} minutes for "
                               "requests under way, so a hold may be stuck. Report it: the owner sees what is held on "
                               "the AI gateway's page. A reading continues later with --run-id.") from None
            if not waited:
                self.waits(step, "held", "requests under way hold what is left of the AI gateway's limit")
            time.sleep(after)
            waited += after


class Reader:
    """Asks each step whose request differs from the one its record holds. With plan it asks nothing and keeps no cut
    of a PDF: it notes each such step and the first part of its request that differs, and goes on with the stored
    answers. With only it gives every other step its stored answer, asks that one step when its request differs, and
    stops the reading there. With stored it asks nothing and gives every step the answer its record holds, also when
    its request differs."""

    def __init__(self, run: Path, intake: dict, model: str, thinking: str, plan: bool = False,
                 only: str | None = None, stored: bool = False):
        self.run, self.model, self.thinking, self.plan, self.only = run, model, thinking, plan, only
        self.stored, self.intake = stored, intake
        self.head = [{"text": TASK + FORMAT + CONTRACT.read_text()}]
        self.tender, self.files = tender_parts(intake, run)
        self.pages = [(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages") or []]
        self.found = {step_of(name): run / "calls" / name for name in records(run)}
        self.used: set[Path] = set()           # the records this reading keeps or writes
        self.planned: list[tuple[int, str]] = []
        self.changing: set[str] = set()        # with plan: the steps whose answer would be asked again
        self.moved: Path | None = None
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
            return kept()
        model, thinking = model or self.model, thinking or self.thinking
        gen = {"responseMimeType": "application/json", "maxOutputTokens": max_out,
               "thinkingConfig": {"thinkingLevel": thinking}}
        tail = [*extra, {"text": label}]
        request = {"contents": [{"role": "user", "parts": head + self.chosen(tender) + tail}],
                   "generationConfig": gen}
        differs = self.differs(record, request, model, head, len(extra))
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
        path = self.run / "calls" / f"{nn:02d}-{step}.json"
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
            parts, named = tender_parts(self.intake, self.run, tender, keep=not self.plan)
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
        whole is kept in <nn>-<step>.incomplete.json beside path, and one kept there before is moved aside. One that
        ends with STOP but is not JSON is asked once more, and the events say so: on a tender of 402 pages one batch of
        14 wrote an invalid escape in a quote, and the same request asked again answered whole (18 Dec 2026). A second
        such answer, or one that ends for another reason, stops the run."""
        with self.lock:
            gateway = self.gateway = self.gateway or Vertex(f"{self.run.parent.name}/{self.run.name}", self.files,
                                                            self.run)
        bad = path.with_name(f"{nn:02d}-{step}.incomplete.json")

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
        started, t0 = datetime.now(UTC).isoformat(timespec="seconds"), time.time()
        with self.lock:
            self.live += 1
        most = request["generationConfig"]["maxOutputTokens"]
        outs = [gateway.post(request, step, model)]
        while ((last := candidate(outs[-1])).get("finishReason") == "CONTINUATION" and last.get("continuationToken")
               and sum(tokens(out)["output"] for out in outs) < most):
            outs.append(gateway.post(request | {"continuationToken": last["continuationToken"]}, step, model))
        parts = [p for out in outs for p in (candidate(out).get("content") or {}).get("parts") or []]
        text = "".join(p.get("text") or "" for p in parts if not p.get("thought"))
        counts = [tokens(out) for out in outs]
        usage = {k: sum(c[k] for c in counts) for k in counts[0]}
        finish = last.get("finishReason") or f"none ({outs[-1].get('promptFeedback')})"
        record = {"step": step, "model": model, "version": outs[-1].get("modelVersion"),
                  "thinking": thinking, "started": started, "seconds": round(time.time() - t0, 1),
                  "finish": finish, "segments": len(outs), "usage": usage, "answer": text, "request": request}
        try:
            answer = json.loads(text) if finish == "STOP" else None
        except json.JSONDecodeError:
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


def pieces(pages: list) -> list[str]:
    """Every page of the tender once, at most PAGES a piece, each piece as the text that names its pages."""
    return [named(pages[i:i + PAGES]) for i in range(0, len(pages), PAGES)]


Batch = tuple[Page, ...]    # the pages of whole documents that one request of the list reads, in intake's order
Row = dict                  # a row of the list as a request writes it: {"text", "cat", "refs": [{"d", "p", "q"}]}
# The merge's answer is {"groups": [{"rows": [the number of each row of the group, from 1], "kind": "samma" or
# "källor"}]}: the same row written twice, or two sources of one demand. A row in no group is a row of its own.


def batches(intake: dict) -> list[Batch]:
    """Every page of the tender once, in intake's order, each document whole, packed into batches of at most SIZE
    characters of page text; a document larger than that is a batch alone. A page shown as a copy of another counts
    no characters."""
    out: list[list[Page]] = []
    held = 0
    for f in intake["files"]:
        if "id" not in f or not f.get("pages"):
            continue
        size = sum(len(p["text"]) for p in f["pages"] if not p.get("duplicate_of"))
        if not out or held + size > SIZE:
            out.append([])
            held = 0
        out[-1] += [(f["id"], p["p"]) for p in f["pages"]]
        held += size
    return [tuple(b) for b in out]


def contents(intake: dict) -> str:
    """Every document of the tender on a line of its own: its id, its name and its number of pages."""
    return "\n".join(f"{f['id']} | {f['name']} | {len(f.get('pages') or [])} sidor" for f in intake["files"]
                     if "id" in f)


def batch_head(intake: dict, batch: Batch) -> list[dict]:
    """The instructions of the request that reads batch: the pages it carries, every document of the tender, and the
    rules of TASK without its first paragraph, which says that the whole tender follows."""
    return [{"text": "Du är en erfaren svensk elkalkylator. Nedan finns sidor ur ett förfrågningsunderlag, text per "
             f"sida: {named(batch)}. Hela underlaget består av dessa dokument:\n{contents(intake)}\nÖvriga sidor och "
             "dokument läses parallellt av andra. Svara med ett enda JSON-objekt. All text på svenska.\n\n"
             + TASK.split("\n\n", 1)[1]}]


def merge_head(intake: dict) -> list[dict]:
    """The instructions of the merge: what the rows are, and every document of the tender."""
    return [{"text": "Du är en erfaren svensk elkalkylator. Flera läsare har läst var sin del av ett "
             "förfrågningsunderlag och listat vad det kräver av elentreprenören. Deras rader finns nedan (RADER), "
             f"var och en med sitt nummer, nr. Hela underlaget består av dessa dokument:\n{contents(intake)}\n"}]


def tender_lines(run: Path, intake: dict) -> dict:
    """The printed lines of every page of each document intake read, b/lines/<doc>.json in run, by document id."""
    return {f["id"]: load(run / "b" / "lines" / f"{f['id']}.json") for f in intake["files"] if f["kind"] in READ}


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


def merged(rows: list[Row], answer: dict) -> list[Row]:
    """rows with each group of the merge's answer made one row, where its first row stood, with that row's text and
    kind and every ref of the group's rows, a ref held twice once. A group that names a row rows lacks, or a row that
    another group holds, is not applied, and its rows stay as they are, as does a row in no group."""
    groups = [list(dict.fromkeys(g["rows"])) for g in answer.get("groups") or []
              if isinstance(g, dict) and isinstance(g.get("rows"), list) and g["rows"]
              and all(type(n) is int for n in g["rows"])]
    held = Counter(n for g in groups for n in g)
    applied = {g[0]: g for g in groups if all(1 <= n <= len(rows) and held[n] == 1 for n in g)}
    gone = {n for g in applied.values() for n in g[1:]}
    out = []
    for n, row in enumerate(rows, 1):
        if n in applied:
            refs = [r for m in applied[n] for r in rows[m - 1]["refs"]]
            row = {**row, "refs": list({json.dumps(r, sort_keys=True): r for r in refs}.values())}
        if n not in gone:
            out.append(row)
    return out


def refs_of(rows: list[Row]) -> set[str]:
    """Every ref of rows, each once."""
    return {json.dumps(r, sort_keys=True) for row in rows for r in row["refs"]}


def guarded(rows: list[Row], answer: dict) -> dict:
    """The rows merged by the merge's answer, as the list passed on. A merge that loses a ref of rows is a fault in
    this code, and stops the step."""
    after = merged(rows, answer)
    if lost := refs_of(rows) - refs_of(after):
        raise RuntimeError(f"the merge lost {len(lost)} refs of the list, as {sorted(lost)[0]}")
    return {"krav": after}


def listing(reader: Reader, dropped: list[dict] | None = None) -> tuple[list[Row], frozenset[Page]]:
    """The list of what the tender asks, before it is numbered, and the pages that must be seen as a picture to be
    read right, as (document id, page number). The batches are asked side by side, at most AT_ONCE at once, list-1,
    list-2 ..., each with the text of its pages, no file and the list of every document, and each answer's quotes are
    checked as it arrives; each ref the check removed is added to dropped, as report.json lists it. Then list-merge,
    given every row numbered and the list of every document but no part of the tender, groups the rows that are one
    demand, and code merges each group. A tender of one batch is not merged."""
    lines = tender_lines(reader.run, reader.intake)
    parts = batches(reader.intake)
    steps = [f"list-{i}" for i in range(1, len(parts) + 1)]

    def ask(i: int) -> dict:
        return reader.ask(i + 1, steps[i], [], BATCH, tender=Choice(frozenset(parts[i]), frozenset()),
                          model=BATCH_MODEL, thinking=LIST_THINKING, head=batch_head(reader.intake, parts[i]),
                          check=lambda answer: checked(answer, lines, steps[i]))

    with ThreadPoolExecutor(AT_ONCE) as pool:
        answers = list(pool.map(ask, range(len(parts))))
    if dropped is not None:
        dropped += [d for a in answers for d in a["dropped"]]
    rows = [row for a in answers for row in a["krav"]]
    seen = frozenset(p for batch, a in zip(parts, answers, strict=True) for p in pictures(batch, a))
    if len(parts) < 2:
        return rows, seen
    numbered = [{"nr": n, **row} for n, row in enumerate(rows, 1)]
    merge = reader.ask(len(parts) + 1, "list-merge", [{"text": "RADER\n" + json.dumps(numbered, ensure_ascii=False)}],
                       MERGE, tuple(steps), tender=Choice(frozenset(), frozenset()), model=MERGE_MODEL,
                       thinking=LIST_THINKING, head=merge_head(reader.intake),
                       check=lambda answer: guarded(rows, answer))
    return merge["krav"], seen


def listed(krav: list[dict]) -> list[dict]:
    """The list numbered K1, K2 ... in the order answered, as a request part."""
    for n, k in enumerate(krav, 1):
        k["id"] = f"K{n}"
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
    secs = [s for s in frame.get("sections") or [] if isinstance(s, dict)]
    steps = ["posts-" + re.sub(r"[^\w.-]+", "_", str(s.get("k"))) for s in secs]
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


def read(reader: Reader) -> dict:
    """The model's draft: the list, the frame built from it, posts per section, review, the tender form's fields, the
    documents with their page summaries, and the counts the calculation rests on; and under dropped each ref of the
    list that its check removed, which no request carries."""
    dropped: list[dict] = []
    krav, _ = listing(reader, dropped)
    lists = (*(f"list-{i}" for i in range(1, len(batches(reader.intake)) + 1)), "list-merge")
    # Each ask names, last, the steps whose answers its request carries.
    draft, steps = calculation(reader, krav, lists)
    kalkyl = [{"text": "KALKYL\n" + json.dumps(draft, ensure_ascii=False)}]
    last = [(step, kalkyl, spec, (*lists, "frame", *steps)) for step, spec in REVIEW.items()]
    last += [("form", [], FORM, ())]
    last += [(f"docs-{i}", [], (DOCS[0], DOCS[1].format(pages=piece)), ())
             for i, piece in enumerate(pieces(reader.pages), 1)]
    last += [("antal", kalkyl, TALLY, (*lists, "frame", *steps))]
    n = len(lists) + 2 + len(steps)
    draft["docs"] = []
    with ThreadPoolExecutor(len(last)) as pool:
        jobs = [pool.submit(reader.ask, n + i, *job) for i, job in enumerate(last)]
        for j in jobs:
            got = j.result()
            draft["docs"] += got.pop("docs", None) or []
            draft.update(got)
    return draft | {"dropped": dropped}
