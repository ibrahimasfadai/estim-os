"""xlsx docs -> public/b/<pid>/tables/<doc>.json (TableFile).

Every sheet is emitted from A1 so Excel row numbers stay valid: cols = row 1, rows = row 2..max.
Strings go through the project's redaction rules. Per-doc treatment:
  kolven/form : every number and formula result is blanked (the source carries dummy test numbers)
  ekorren/tid : every year in the schedule is moved one year forward (+1)
Usage: tables.py [pids] [--force]"""
import sys, os, re, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import openpyxl
from common import registry, src_path, out_dir, write_json, log
from redact import Redactor

BLANK_NUMBERS = {('kolven', 'form')}
YEAR_PLUS = {('ekorren', 'tid')}


def cell_value(pid, doc, rd, v):
    if v is None: return None
    if isinstance(v, bool): v = str(v)
    if isinstance(v, (int, float)):
        if (pid, doc) in BLANK_NUMBERS: return None
        return int(v) if float(v).is_integer() else round(float(v), 4)
    if isinstance(v, (datetime.datetime, datetime.date)):
        if (pid, doc) in YEAR_PLUS: v = v.replace(year=v.year + 1)
        v = v.strftime('%Y-%m-%d')
    s = re.sub(r'\s+', ' ', str(v)).strip()
    if s.startswith('='): return None
    if (pid, doc) in YEAR_PLUS:
        s = re.sub(r'\b(20\d\d)\b', lambda m: str(int(m.group(1)) + 1), s)
    s = rd.text(s, doc)
    return s or None


def table(pid, d):
    doc = d['id']
    f = src_path(pid, d)
    wb = openpyxl.load_workbook(f, data_only=True)
    rd = Redactor(pid)
    sheets = []
    for ws in wb.worksheets:
        grid = []
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
            grid.append([cell_value(pid, doc, rd, c.value) for c in row])
        while grid and not any(v is not None for v in grid[-1]): grid.pop()
        ncol = max((max((i + 1 for i, v in enumerate(r) if v is not None), default=0) for r in grid), default=0)
        grid = [r[:ncol] + [None] * (ncol - len(r[:ncol])) for r in grid]
        if not grid: continue
        cols = ['' if v is None else str(v) for v in grid[0]]
        rows = [r for r in grid[1:]]
        # trailing Nones per row keep the grid rectangular for the viewer; trim to save bytes
        rows = [r[:max((i + 1 for i, v in enumerate(r) if v is not None), default=0)] for r in rows]
        sheets.append({'name': rd.text(ws.title, doc), 'cols': cols, 'rows': rows})
    return {'sheets': sheets}


def main(pids, force=False):
    n = 0
    for pid in pids:
        for d in registry(pid)['docs']:
            if d.get('view') != 'table': continue
            out = out_dir(pid) / 'tables' / f"{d['id']}.json"
            if out.exists() and not force: continue
            write_json(out, table(pid, d))
            n += 1
            log(f'table {pid}/{d["id"]}')
    print(f'tables: {n} written')


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    main(a or ['kolven', 'ekorren', 'fageln'], '--force' in sys.argv)
