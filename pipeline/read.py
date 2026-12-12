"""Read (model): every request carries the whole tender; the answer is asked for in bounded pieces, so no answer has
to fit a whole bundle inside the model's output limit. First the list of what the tender asks (krav), alone, before
any calculation exists. Then, given the list, the contract terms it lacks, which join it as kind villkor. Then the
frame (project facts, documents, sections, quantity tables, and the outline that names every post and the entries of
the list it takes), then the posts of each section in parallel, then the review as two parallel requests (flags;
checklist and products) and beside them the fields of the tender form and the counts the calculation rests on. Code
numbers the entries K1, K2 ... in the order answered.

Each request leaves a record in calls/<nn>-<step>.json. A step whose record exists is not asked again unless the
run is fresh. An answer that ends with a finish reason other than STOP, or is not JSON, is kept in
calls/<nn>-<step>.incomplete.json and stops the run. The shared part of every request (instructions, contract,
tender) comes first and is byte-identical, so Gemini's implicit cache can serve it; explicit caches are not
offered for Gemini 4 models.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from pipeline import data_dir, load, save

HERE = Path(__file__).resolve().parent
CONTRACT = HERE.parent / "app" / "src" / "types" / "bundle.ts"   # the result format, defined once in the app
MAX_OUT = 65536
TRIES = 8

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
# The list comes first and alone, so what the tender asks is written before any calculation exists. Its kinds are a
# fixed list, and two of them name text that only looks like an obligation, so the model can say what an entry is.
LIST = (("krav",),
        "Svara nu ENDAST med {\"krav\": [...]} och inte med kalkylen; kalkylen byggs i nästa steg ur listan. krav är "
        "varje åtagande som förfrågningsunderlaget lägger på elentreprenören. Gå igenom varje dokument och varje sida. "
        "Varje rad i listan är ett enda åtagande: en sak att utföra, att leverera eller att iaktta. En mening eller en "
        "uppräkning som kräver tre saker ger tre rader. Står samma åtagande på flera ställen blir det en rad, med en "
        "ref per ställe. Ta också med det som underlaget lägger på någon annan (beställaren, byggentreprenören, en "
        "annan installatör) där det gränsar mot elarbetet.\n"
        "Varje rad är {\"text\": kort vad som krävs, \"cat\": slag, \"refs\": [{\"d\": dokument-id, \"p\": sida, "
        "\"q\": ordagrant citat kopierat exakt ur den sidans text (inom en rad)}]}. cat är ett av:\n"
        "arbete: något elentreprenören ska utföra.\n"
        "material: något elentreprenören ska leverera, eller ett krav på det som levereras.\n"
        "villkor: något elentreprenören ska iaktta, till exempel en regel, en tid eller ett ansvar.\n"
        "annans: något som någon annan än elentreprenören ska göra eller leverera.\n"
        "produktdata: det ett produktblad eller en tillverkare anger om en produkt, till exempel en egenskap, ett mått "
        "eller en monteringsanvisning. Det lägger inget på elentreprenören utöver att leverera produkten.\n"
        "ritningsnot: en anteckning på en annan disciplins ritning (arkitekt, bygg, VVS) som inte lägger något på "
        "elentreprenören.\n"
        "Text som liknar ett krav men bara är produktdata eller en ritningsnot får det slaget, aldrig arbete eller "
        "material.")
# The contract terms get a request of their own, given the list: asked inside the list, they came out on one reading
# of a tender with an AF and not on the next. Its rows join the list as kind villkor; no post has to take them. A term
# the tender itself leaves open is a row that says so and quotes the sentence that leaves it open, and so is a term
# that needs an amount, percentage or date the tender gives nowhere: on that tender the result named a security
# without saying its amount was not given. Asked to say so of any term whose amount, time or scope was not given, the
# request said it of general duties too: 17 to 26 of 26 to 33 such rows a reading were empty and up to 2 were false.
TERMS = (("villkor",),
         "Listan över vad underlaget kräver finns nedan (KRAV), varje rad med sitt id. Svara nu ENDAST med "
         "{\"villkor\": [...]}: varje avtalsvillkor i underlaget som inte redan står som en egen rad i KRAV. Ett "
         "avtalsvillkor är något som avtalet eller de administrativa föreskrifterna bestämmer och som kan kosta "
         "entreprenören pengar eller tid eller lägga en risk på den, också när underlaget riktar det till "
         "entreprenören i allmänhet, totalentreprenören eller underentreprenörer. Gå igenom varje sida av avtalet, "
         "de administrativa föreskrifterna och anbudsformuläret, och varje annat ställe där ett villkor står. Ett "
         "villkor med eget belopp, egen tid eller eget ansvar är en egen rad. Ta också med ett villkor som underlaget "
         "självt lämnar öppet, med en mening som säger att det bestäms senare, enligt överenskommelse eller senare "
         "besked, som lämnar en uppgift tom eller som hänvisar till en handling som inte finns i underlaget: säg i "
         "text vad som är öppet och citera den meningen. Säg också i text när ett villkor behöver ett belopp, en "
         "procentsats eller ett datum för att kunna prissättas eller uppfyllas och underlaget inte anger det "
         "någonstans. Skriv inte att något saknas om ett allmänt åtagande som aldrig anger sådant. Varje rad är "
         "{\"text\": kort vad "
         "villkoret säger, \"cat\": \"villkor\", \"refs\": [{\"d\": dokument-id, \"p\": sida, \"q\": hela den mening "
         "där just det villkoret står, kopierad exakt ur den sidans text, också när meningen går över flera rader}]}.")
# The frame also decides the outline: every post of the calculation as {nr, sec, name, krav}. One request allocates
# the work and the entries, so the section requests that run in parallel cannot both write the same work.
FRAME = (("meta", "docs", "overview", "sections", "tables", "crew", "fill", "outline", "aside"),
         "Listan över vad underlaget kräver finns nedan (KRAV), varje rad med sitt id. Bygg kalkylen ur den. Svara nu "
         "ENDAST med nycklarna: meta, docs, overview, sections, tables, crew, fill, outline, aside. Sektionerna ska "
         "tillsammans täcka hela kalkylen. outline är dispositionen: en lista med alla kalkylens poster som "
         "{nr, sec, name, krav}, numrerade sektion.löpnummer (1.1, 1.2 ...), där krav är id för de rader i KRAV som "
         "posten tar. Varje arbete och varje material står i exakt en post, och allmänna poster (etablering, "
         "arbetsledning, dokumentation) står en gång. Varje rad i KRAV av slaget arbete eller material tas av en post, "
         "eller står i aside som {id, why}, där why säger varför ingen post i kalkylen tar den. Posternas mängder, "
         "tider och källor skrivs i nästa steg.")
POSTS = (("posts",),
         "Ramen från förra steget finns nedan (RAM), med listan över vad underlaget kräver (krav). Svara nu ENDAST med "
         "{{\"posts\": [...]}} för sektion {k}: {name}. Skriv exakt de poster som outline listar för sektionen, med "
         "samma nr, name och krav, och låt varje post täcka det som raderna den tar kräver. Lägg inte till och ta inte "
         "bort poster; övriga sektioner skrivs parallellt av andra efter samma outline.")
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
# marks each count by the one line the reading says prints it (check.py count_table): any quote that held the digits
# was too weak, as a count of risers quoted the risers' labels and a count of option rooms a label holding its digit.
TALLY = (("tallies",),
         "Ramen och alla poster finns nedan (KALKYL). Svara nu ENDAST med {\"tallies\": [...]}: antalen som kalkylen "
         "bygger på. Ta med antalet av varje sak som underlaget nämner för arbetet, till exempel lägenheter, lokaler, "
         "allmänna utrymmen, rum av varje slag, stammar, etapper, apparater och uppsättningar av handlingar, också "
         "när underlaget inte anger antalet. Varje rad är {\"what\": vad som räknas, \"n\": antalet som ett tal, "
         "eller null när det inte går att få fram, \"how\": hur antalet fås fram, \"src\": raden där underlaget "
         "trycker just detta antal med siffror, eller null, \"refs\": [det du räknade eller det antalet bygger på], "
         "\"posts\": nr för posterna som bygger på antalet}. src och varje ref är {\"d\": dokument-id, \"p\": sida, "
         "\"q\": ordagrant citat kopierat exakt ur den sidans text (inom en rad)}. Har du räknat, säg i how vad du "
         "räknade och på vilka sidor. Säg i how om du har lämnat något som står där utanför räkningen och varför, och "
         "om två ställen ger olika antal, med båda. Koden visar ett antal som angivet bara när src trycker siffran; "
         "varje annat antal visas som antaget, för beställaren eller platsbesöket att bekräfta.")


class Stop(Exception):
    """The run cannot go on; the message says why and what was kept."""


def setting(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env = data_dir() / ".env"
    for line in env.read_text().splitlines() if env.is_file() else []:
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise Stop(f"no {name} in the environment or {env}")


def price(model: str) -> dict:
    today = datetime.now(UTC).date().isoformat()
    rows = [r for r in load(HERE / "model_prices.json")["prices"] if r["model"] == model and r["starts_on"] <= today]
    if not rows:
        raise Stop(f"no price for {model} in model_prices.json")
    return max(rows, key=lambda r: r["starts_on"])


def tender_parts(intake: dict, pages: Path):
    """The tender as request parts, twice: as sent, and as recorded (each file by its sha256 instead of its bytes).
    Each PDF goes whole, and each picture as the page intake drew of it in `pages`."""
    text, files = [], []
    for f in intake["files"]:
        if "id" not in f:
            continue
        if f["kind"] == "unread":
            text.append(f"\n=== {f['id']} | {f['name']} | ej läst (formatet kan inte läsas) ===")
            continue
        fresh = [p for p in f["pages"] if not p.get("duplicate_of")]
        if not fresh:
            dup = f["pages"][0]["duplicate_of"] if f["pages"] else "?"
            text.append(f"\n=== {f['id']} | {f['name']} | samma innehåll som {dup}, visas inte igen ===")
            continue
        text.append(f"\n=== {f['id']} | {f['name']} | {f['kind']} | {len(f['pages'])} sidor ===")
        for p in f["pages"]:
            if p.get("duplicate_of"):
                text.append(f"\n--- {f['id']} sida {p['p']}: samma innehåll som {p['duplicate_of']} ---")
                continue
            text.append(f"\n--- {f['id']} sida {p['p']}" + (" (ritning)" if p.get("drawing") else "") + " ---")
            text.append(p["text"])
            if p.get("labels"):
                text.append(f"\n[etikettlista {f['id']} sida {p['p']}]")
                for tok, pos in sorted(p["labels"].items()):
                    text.append(f"{tok}: {len(pos)} st @ " + " ".join(f"{x},{y}" for x, y in pos))
        if f["kind"] in ("pdf", "image"):
            files.append(f)
    sent = [{"text": "FÖRFRÅGNINGSUNDERLAG\n" + "\n".join(text)}]
    kept = list(sent)
    for f in files:
        pdf = f["kind"] == "pdf"
        raw = Path(f["path"]).read_bytes() if pdf else (pages / f"{f['id']}-1.webp").read_bytes()
        mime = "application/pdf" if pdf else "image/webp"
        marker = {"text": f"[bifogad {'PDF' if pdf else 'bild'}: {f['id']} | {f['name']}]"}
        sent += [marker, {"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode()}}]
        kept += [marker, {"inline_data": {"mime_type": mime, "sha256": hashlib.sha256(raw).hexdigest()}}]
    return sent, kept


def retry_delay(answer: str) -> float | None:
    """The delay a Google error answer names in its RetryInfo, in seconds."""
    try:
        return next(float(d["retryDelay"].rstrip("s")) for d in json.loads(answer)["error"]["details"]
                    if "retryDelay" in d)
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None


class Vertex:
    """The door to the model: Vertex AI generateContent, as the account gcloud is signed in with. The access token
    stays in the process and is fetched again when a request returns 401."""

    def __init__(self, model: str):
        project, location = setting("GOOGLE_CLOUD_PROJECT"), setting("GOOGLE_CLOUD_LOCATION")
        host = "aiplatform.googleapis.com" if location == "global" else f"aiplatform.{location}.rep.googleapis.com"
        self.url = (f"https://{host}/v1/projects/{project}/locations/{location}/publishers/google/models/"
                    f"{model}:generateContent")
        self.bearer = ""
        self.lock = threading.Lock()

    def token(self, stale: str = "") -> str:
        with self.lock:
            if self.bearer in ("", stale):
                try:
                    out = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True,
                                         stdin=subprocess.DEVNULL)
                except FileNotFoundError:
                    raise Stop("gcloud is not installed: install the Google Cloud CLI, then run "
                               "`gcloud auth login`") from None
                if out.returncode or not out.stdout.strip():
                    raise Stop("gcloud gave no access token: run `gcloud auth login`")
                self.bearer = out.stdout.strip()
            return self.bearer

    def post(self, body: dict) -> dict:  # pyright: ignore[reportReturnType]
        """One generateContent call. A 401 fetches a new token. HTTP 429/5xx and network errors are tried TRIES times.
        Each wait is the delay Google's answer names, else 15 s doubled per try up to 300 s, about 18 minutes in all."""
        data, token = json.dumps(body).encode(), self.token()
        for attempt in range(TRIES):
            req = urllib.request.Request(self.url, data=data, headers={"Authorization": f"Bearer {token}",
                                                                       "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                answer = e.read().decode(errors="ignore").replace(token, "***")
                if e.code == 401 and (fresh := self.token(stale=token)) != token:
                    token = fresh
                    continue
                if e.code not in (429, 500, 502, 503, 504) or attempt == TRIES - 1:
                    raise Stop(f"HTTP {e.code}: {answer[:400]}") from None
                named = retry_delay(answer)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                named = None
                if attempt == TRIES - 1:
                    raise Stop(f"network: {str(e).replace(token, '***')}") from None
            time.sleep(named or min(15 * 2 ** attempt, 300))


class Reader:
    def __init__(self, run: Path, intake: dict, model: str, thinking: str, fresh: bool, ledger: Path, budget: float):
        self.run, self.model, self.thinking, self.fresh = run, model, thinking, fresh
        self.ledger, self.budget = ledger, budget
        self.head = [{"text": TASK + "\nKONTRAKT (TypeScript)\n" + CONTRACT.read_text()}]
        self.sent, self.kept = tender_parts(intake, run / "b" / "pages")
        self.door: Vertex | None = None
        self.live = 0
        self.lock = threading.Lock()

    def _spend(self, step: str, usd: float) -> None:
        with self.lock, self.ledger.open("a") as f:
            f.write(json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"),
                                "run": str(self.run), "step": step, "usd": usd}) + "\n")

    def spent(self) -> float:
        lines = self.ledger.read_text().splitlines() if self.ledger.is_file() else []
        return sum(json.loads(x)["usd"] for x in lines)

    def ask(self, nn: int, step: str, extra: list, spec) -> dict:
        keys, label = spec
        path = self.run / "calls" / f"{nn:02d}-{step}.json"
        if path.is_file() and not self.fresh:
            return self._keys(json.loads(load(path)["answer"]), keys)
        if self.spent() >= self.budget:
            raise Stop(f"budget reached: {self.spent():.2f} USD of {self.budget:.2f} in {self.ledger}")
        with self.lock:
            door = self.door = self.door or Vertex(self.model)
        gen = {"responseMimeType": "application/json", "maxOutputTokens": MAX_OUT,
               "thinkingConfig": {"thinkingLevel": self.thinking}}
        tail = [*extra, {"text": label}]
        body = {"contents": [{"role": "user", "parts": self.head + self.sent + tail}], "generationConfig": gen}
        print(f"{step}: asking {self.model}", flush=True)
        started, t0 = datetime.now(UTC).isoformat(timespec="seconds"), time.time()
        with self.lock:
            self.live += 1
        out = door.post(body)
        usage = out.get("usageMetadata") or {}
        cand = (out.get("candidates") or [{}])[0]
        text = "".join(p.get("text") or "" for p in (cand.get("content") or {}).get("parts") or []
                       if not p.get("thought"))
        prompt, cached = int(usage.get("promptTokenCount") or 0), int(usage.get("cachedContentTokenCount") or 0)
        output = max(int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
                     int(usage.get("totalTokenCount") or 0) - prompt)
        pr = price(self.model)
        usd = round(((prompt - cached) * pr["input"] + cached * pr["cached_input"] + output * pr["output"]) / 1e6, 4)
        finish = cand.get("finishReason") or f"none ({out.get('promptFeedback')})"
        record = {"step": step, "model": self.model, "version": out.get("modelVersion"), "thinking": self.thinking,
                  "started": started, "seconds": round(time.time() - t0, 1), "finish": finish,
                  "usage": {"prompt": prompt, "cached": cached, "output": output,
                            "thoughts": int(usage.get("thoughtsTokenCount") or 0)},
                  "usd": usd, "answer": text,
                  "request": {"contents": [{"role": "user", "parts": self.head + self.kept + tail}],
                              "generationConfig": gen}}
        self._spend(step, usd)
        print(f"  {step}: {record['seconds']} s, {finish}, prompt {prompt} (cached {cached}), output {output}, "
              f"{usd} USD", flush=True)
        try:
            answer = json.loads(text) if finish == "STOP" else None
        except json.JSONDecodeError:
            answer, record["finish"] = None, "STOP, but the answer is not JSON"
        if answer is None:
            bad = path.with_name(f"{nn:02d}-{step}.incomplete.json")
            save(bad, record)
            raise Stop(f"{step}: the answer is not complete ({record['finish']}); its raw text is kept in {bad}")
        save(path, record)
        return self._keys(answer, keys)

    @staticmethod
    def _keys(answer, keys) -> dict:
        if len(keys) == 1 and isinstance(answer, list):
            answer = {keys[0]: answer}
        return {k: answer[k] for k in keys if isinstance(answer, dict) and k in answer}


def read(reader: Reader) -> dict:
    """The model's draft: the list, the contract terms it lacks, the frame built from both, posts per section,
    review, the tender form's fields and the counts the calculation rests on."""
    def listed():
        """The list numbered K1, K2 ... in the order answered, as a request part."""
        for n, k in enumerate(krav, 1):
            k["id"] = f"K{n}"
        return [{"text": "KRAV\n" + json.dumps(krav, ensure_ascii=False)}]

    krav = [k for k in reader.ask(1, "krav", [], LIST).get("krav") or [] if isinstance(k, dict)]
    krav += [k for k in reader.ask(2, "villkor", listed(), TERMS).get("villkor") or [] if isinstance(k, dict)]
    draft = {"krav": krav, **reader.ask(3, "frame", listed(), FRAME)}
    secs = [s for s in draft.get("sections") or [] if isinstance(s, dict)]
    ram = [{"text": "RAM\n" + json.dumps(draft, ensure_ascii=False)}]

    def posts(i_s):
        i, s = i_s
        step = "posts-" + re.sub(r"[^\w.-]+", "_", str(s.get("k")))
        return reader.ask(4 + i, step, ram, (POSTS[0], POSTS[1].format(k=s.get("k"), name=s.get("name"))))

    with ThreadPoolExecutor(max(1, min(16, len(secs)))) as pool:
        draft["posts"] = [p for a in pool.map(posts, enumerate(secs)) for p in a.get("posts") or []]
    kalkyl = [{"text": "KALKYL\n" + json.dumps(draft, ensure_ascii=False)}]
    last = [(step, kalkyl, spec) for step, spec in REVIEW.items()] + [("form", [], FORM), ("antal", kalkyl, TALLY)]
    n = 4 + len(secs)
    with ThreadPoolExecutor(len(last)) as pool:
        jobs = [pool.submit(reader.ask, n + i, step, extra, spec) for i, (step, extra, spec) in enumerate(last)]
        for j in jobs:
            draft.update(j.result())
    return draft
