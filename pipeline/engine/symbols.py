"""Step 3a: symbol boxes for the Kolven E plan sheets, from the text layer.
   python -I pipeline/engine/symbols.py [--force]
Tags are the exact tag text on the drawing. Tag words are ~9.1 pt high; grid labels (10.9 pt) and room
areas (6 pt) are skipped by height, the legend/title block by x > 5300 pt.
Status 0 = Räknad (unambiguous tag), 1 = Förslag (lone digits, "VPS x2", DALI "N")."""
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collections import Counter, OrderedDict
from common import out_dir, write_json, log
from textlayer import words

PID = 'kolven'
W, H = 5669.0, 2384.0
LEGEND_X = 5300

B1 = lambda p: {'d': 'bil1', 'p': p, 'label': f'Bilaga 1 s. {p}'}
MOUNT = {'i': 'infälld', 't': 'tak', 'v': 'vägg', 'p': 'pendel', 's': 'på stege/skena', 'k': 'på kontaktskena'}
LUM = {  # code family -> (label, Bilaga 1 page)
    'L1': ('Sky OP 595x595, 42 W, DALI', 3), 'L2': ('Liteline IP65 L1625, 59 W', 3),
    'L3': ('S90-Spot vit 3500, 32 W, DALI', 3), 'L4': ('S90-Spot svart 3500, 32 W', 4),
    'L5': ('Pleiad G4 205, 18 W, DALI', 4), 'L6': ('Cube DS LED, 14 W, tillhandahålls av verksamheten', 4),
    'L7': ('A20-S420, 21 W, DALI', 5), 'L8': ('Aqua, 15 W, sensor', 5), 'L9': ('Allfive L1145, 26 W, DALI', 5),
    'L10': ('D70-S195 G2, 10 W', 6), 'L11': ('Moon Slim, 18 W, sensor', 6), 'L12': ('AllFive, 30 W, sensor', 6),
    'L13': ('AllFive, 30 W', 7), 'L14': ('Actor Ceiling, 36 W, DALI', 7), 'L15': ('C80-PR1122, 21,6 W', 7),
    'L16': ('Monsun EX zon 1/21, 30 W', 8), 'L17': ('Heatwall, 6,25 W', 8),
}
ARROW = {'N': 'pil nedåt', 'V': 'pil vänster', 'H': 'pil höger', 'VH': 'pil vänster/höger'}

KRAFT = {
    'EV': 'Anslutningspunkt för elbilsladdare 11 kW', 'EL': 'Uttag för elrulle, 2900 ÖFG',
    'GB': '1-vägsuttag i golvbox', 'GB1': '2-vägsuttag i golvbox', 'F': '2-vägsuttag i fönsterbänkskanal',
    'S': 'Städuttag, 1500 ÖFG', 'TV': '1-vägsuttag för TV, 1400 ÖFG', 'DA': 'Dörrautomatik',
    'US': '2-vägsuttag ovan undertak', 'P': 'Portautomatik', 'TM': '1-vägsuttag för tvättmaskin',
    'KM': '1-vägsuttag för kaffemaskin', 'R': 'Ridåvärmare', 'TL': '1-vägsuttag 16 A för truckladdare',
    'EX': '1-vägsuttag EX-klassat 16 A', 'H': '1-vägsuttag för högtalare', 'M': '1-vägsuttag för mikrovågsugn',
    'K': '1-vägsuttag för kyl/frys', 'DM': '1-vägsuttag för diskmaskin', 'T': 'Timeruttag, 1300 ÖFG',
    'VPS': 'VPS, tillhandahålls av beställaren, EE ansluter', 'VPS x2': 'VPS x2, två platser per markering',
    '1': 'Uttag CEE 3-fas 16 A i VPS-inredning (pos 1) eller 1-vägsuttag', '4': 'Kraft 1x10 A till brandlarmscentral (pos 4) eller 4-vägsuttag',
}
KANAL = {
    'D': 'Dosa för nätverksuttag, 300 ÖFG', 'TV': 'Dosa för TV, 1400 ÖFG', 'US': 'Uttagsstav Elit S65',
    'GB1': 'Golvbox S500, 2x2-vägsuttag och 16 RJ45', 'GB2': 'Golvbox Robust 8902',
    'GB3': 'Golvbox Robust 8808 med ingjutningsblock', 'F': 'Plats för nätverksdosa i fönsterbänkskanal',
    'AS 70': 'Armaturskena 70', 'TS 200': 'Trådstege 200', 'KS 200': 'Kabelstege 200', 'KS 400': 'Kabelstege 400',
    'KS 600': 'Vertikal kabelstege 600',
    '1': 'Pos 1: dörrmiljö, rör för dörrautomatik', '2': 'Pos 2: 2 st rör Ø20 till karm och ovan undertak',
    '3': 'Pos 3: 1 st rör Ø20 för annan entreprenad', '5': 'Pos 5 enligt förklaring', '6': 'Pos 6 enligt förklaring',
    '7': 'Pos 7 enligt förklaring', '8': 'Pos 8: 2 st rör Ø25 till golvbox', '9': 'Pos 9: 3 st rör Ø20 dikt bjälklag',
    '10': 'Pos 10: 2 st tomrör Ø20 för data till VPS', '11': 'Pos 11 enligt förklaring',
}
TELE = {'1': 'RWC-larm, återställning', '2': 'RWC-larm, anrop', '3': 'RWC-larm, larmdon'}

SHEETS = {
    'e-63f-01-1090': 'belysning', 'e-63f-01-1100': 'belysning', 'e-63f-01-1110': 'belysning',
    'e-63-01-1090': 'kraft', 'e-63-01-1100': 'kraft', 'e-63-01-1110': 'kraft',
    'e-61-01-1100': 'kanal', 'e-61-01-1110': 'kanal', 'e-64-01-1100': 'tele',
}

# Zones in the shared model frame (pt), from the blueprint. Same rects on every plan sheet.
ZONES = [
    ('serviceverkstad', 'Serviceverkstad', (1748, 1166, 2641, 1929)),
    ('platverkstad', 'Plåtverkstad', (2650, 300, 4700, 1300)),
    ('forsaljning', 'Försäljning', (330, 330, 1700, 2000)),
    ('lager', 'Lager', (2650, 1300, 4700, 2000)),
    ('verkstad-norr', 'Verkstad norr', (1700, 330, 2650, 1150)),
]
PALETTE = ['#2F6FDE', '#D9534F', '#2E9D6A', '#E08A1E', '#8A5CD1', '#1AA3B3', '#C2417E', '#6E8B1F', '#B5651D', '#4B5BA6',
           '#D4A017', '#3D8C8C', '#A0442C', '#5E7D9A', '#9C6ADE', '#2B7A3D', '#C76A9B', '#7A6A2E']

TAG_H = (4.0, 11.5)
GRID = lambda x0, y0: x0 < 260 or x0 > 5000 or y0 < 260 or y0 > 2120
LUM_RE = re.compile(r'^(L\d{1,2})([a-z])$')
N_RE = re.compile(r'^(N[12])([vt])(N|V|H|VH)$')


def classify(kind, t, nxt):
    """-> (code, status, label, src) or None"""
    if kind == 'belysning':
        m = LUM_RE.match(t)
        if m and m.group(1) in LUM:
            lab, pg = LUM[m.group(1)]
            return t, 0, f'{lab}, {MOUNT.get(m.group(2), m.group(2))}', B1(pg)
        if t in ('KS1', 'KS2'):
            return t, 0, 'Kontaktskena DALI, ' + ('vit' if t == 'KS1' else 'svart'), B1(8 if t == 'KS1' else 9)
        m = N_RE.match(t)
        if m:
            return t, 0, f"Hänvisningsarmatur Profilux, läsavstånd {'26' if m.group(1) == 'N1' else '40'} m, " \
                         f"{'vägg' if m.group(2) == 'v' else 'tak'}, {ARROW[m.group(3)]}", B1(9)
        if t == 'MB': return t, 0, 'Miljöbelysning', None
        if t == 'N': return t, 1, 'DALI-närvarosensor', None
        if t == '1': return t, 1, 'Närvarosensor', None
        return None
    if kind == 'kraft':
        if t == 'VPS':
            if nxt == 'x2': return 'VPS x2', 1, KRAFT['VPS x2'], None
            return 'VPS', 0, KRAFT['VPS'], None
        if t == 'EX' and nxt and nxt.isdigit(): return None  # room label "EX 153"
        if t in ('1', '4'): return t, 1, KRAFT[t], None
        if t in KRAFT: return t, 0, KRAFT[t], None
        return None
    if kind == 'kanal':
        if t in ('AS', 'TS', 'KS') and nxt and nxt.isdigit():
            return f'{t} {nxt}', 0, KANAL.get(f'{t} {nxt}', f'{t} {nxt}'), None
        if t in ('D', 'TV', 'US', 'GB1', 'GB2', 'GB3', 'F'): return t, 0, KANAL[t], None
        if t.isdigit() and t in KANAL: return t, 1, KANAL[t], None
        return None
    if kind == 'tele':
        if t in TELE: return t, 0, TELE[t], None
    return None


def build(doc):
    kind = SHEETS[doc]
    pg = words(PID, doc)[0]
    found = []  # (code, status, label, src, box)
    for lx0, ly0, lx1, ly1, ws in pg['lines']:
        for i, w in enumerate(ws):
            x0, y0, x1, y1, t = w
            if x0 > LEGEND_X: continue
            if not (TAG_H[0] <= y1 - y0 <= TAG_H[1]): continue
            if GRID(x0, y0) and y1 - y0 > 10: continue
            if t.isdigit() and len(ws) != 1: continue
            if t in ('EL', 'EX', 'N') and y1 - y0 > 10: continue
            nxt = ws[i + 1][4] if i + 1 < len(ws) else None
            prev = ws[i - 1][4] if i else None
            if kind == 'kanal' and t.isdigit() and prev in ('AS', 'TS', 'KS'): continue
            if kind == 'kanal' and t == 'KS' and prev == 'VERTIKAL': pass
            if kind == 'kraft' and t == 'x2': continue
            c = classify(kind, t, nxt)
            if not c: continue
            box = [x0, y0, x1, y1]
            if c[0] in ('VPS x2',) or (kind == 'kanal' and ' ' in c[0]):
                n = ws[i + 1]
                box = [x0, min(y0, n[1]), n[2], max(y1, n[3])]
            found.append((*c, box))
    legend, idx = [], {}
    order = sorted({f[0] for f in found}, key=lambda c: (-sum(1 for f in found if f[0] == c), c))
    for k, code in enumerate(order):
        f = next(f for f in found if f[0] == code)
        e = OrderedDict(code=code, label=f[2], count=sum(1 for g in found if g[0] == code), color=PALETTE[k % len(PALETTE)])
        if f[3]: e['src'] = f[3]
        idx[code] = len(legend)
        legend.append(dict(e))
    boxes = []
    for code, st, lab, src, (x0, y0, x1, y1) in found:
        pad = 2.0
        x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
        minw = 0.0025 * W
        if x1 - x0 < minw:
            c = (x0 + x1) / 2; x0, x1 = c - minw / 2, c + minw / 2
        boxes.append([round(x0 / W * 100, 3), round(y0 / H * 100, 3), round((x1 - x0) / W * 100, 3),
                      round((y1 - y0) / H * 100, 3), idx[code], st])
    presets = [{'id': i, 'label': l, 'rect': [round(a / W * 100, 2), round(b / H * 100, 2), round((c - a) / W * 100, 2),
                                             round((d - b) / H * 100, 2)]} for i, l, (a, b, c, d) in ZONES]
    return {'legend': legend, 'boxes': boxes, 'presets': presets}


def main(force=False):
    report = {}
    for doc in SHEETS:
        f = out_dir(PID, 'sym') / f'{doc}.json'
        data = build(doc)
        write_json(f, data)
        report[doc] = {e['code']: e['count'] for e in data['legend']}
        log(doc, report[doc])
    return report


if __name__ == '__main__':
    main('--force' in sys.argv)
