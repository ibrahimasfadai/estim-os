"""Step 6: drop folders on the Desktop, the files a user drags into the app during the demo.
   python -I pipeline/engine/dropfolders.py [pids] [--force] [--out DIR]
Layout and file names come from src/projects/<pid>/gen/files.json (folder + name), so the folder
matches what the app lists. PDFs are rebuilt from masked page renders at 100 dpi (rendered at
200 dpi and downsampled), with the original page size in points. Deepzoom sheets are assembled
from their tile pyramid (level max-1 = 100 dpi). xlsx/docx are re-saved with the redaction rules
applied to every string and document properties cleared; Kolven's form loses its dummy numbers.
Output root: ~/Desktop/estim-demo/<folder title>/ (override with --out)."""
import sys, os, json, re, math, zipfile, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from PIL import Image
from common import REPO, registry, src_path, out_dir, log, WORKERS
from redact import Redactor

Image.MAX_IMAGE_PIXELS = None
TITLES = {'kolven': 'Bilhallen Kv. Kolven', 'ekorren': 'Kv. Ekorren – stambyte', 'fageln': 'BRF Fågeln – laddboxar'}
DPI = 100
ROOT = Path.home() / 'Desktop' / 'estim-demo'


def gen_files(pid):
    return json.loads((REPO / 'src' / 'projects' / pid / 'gen' / 'files.json').read_text())


def doc_of(pid, did):
    return next(d for d in registry(pid)['docs'] if d['id'] == did)


def dzi_image(pid, did):
    """Full sheet one level below the top of the DZI pyramid."""
    d = out_dir(pid, 'tiles')
    meta = (d / f'{did}.dzi').read_text()
    W, H = int(re.search(r'Width="(\d+)"', meta).group(1)), int(re.search(r'Height="(\d+)"', meta).group(1))
    ts, ov = int(re.search(r'TileSize="(\d+)"', meta).group(1)), int(re.search(r'Overlap="(\d+)"', meta).group(1))
    top = math.ceil(math.log2(max(W, H)))
    lv = top - 1
    w, h = math.ceil(W / 2), math.ceil(H / 2)
    img = Image.new('RGB', (w, h), 'white')
    for f in (d / f'{did}_files' / str(lv)).iterdir():
        c, r = (int(v) for v in f.stem.split('_'))
        t = Image.open(f).convert('RGB')
        img.paste(t, (c * ts - (ov if c else 0), r * ts - (ov if r else 0)))
    return img


def pdf_pages(pid, did):
    from pdfpages import sizes
    d = doc_of(pid, did)
    sz = sizes(pid, did)
    if d['view'] == 'deepzoom' and (out_dir(pid, 'tiles') / f'{did}.dzi').exists():
        img = dzi_image(pid, did)
        w, h = sz[0]
        return [img.resize((round(w / 72 * DPI), round(h / 72 * DPI)), Image.LANCZOS)]
    from render import masked_page
    from text import page_dicts
    pages = page_dicts(pid, did)
    out = []
    for n, (w, h) in enumerate(sz, 1):
        img, _ = masked_page(pid, did, n, 2 * DPI / 72, pages)
        out.append(img.resize((round(w / 72 * DPI), round(h / 72 * DPI)), Image.LANCZOS))
    return out


def write_pdf(path, imgs):
    path.parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(path, 'PDF', save_all=True, append_images=imgs[1:], resolution=DPI, quality=72)


def clean_props(path):
    """Blank author/company fields in docProps (core + app)."""
    tmp = path.with_suffix(path.suffix + '.tmp')
    with zipfile.ZipFile(path) as zi, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            data = zi.read(it.filename)
            if it.filename in ('docProps/core.xml', 'docProps/app.xml'):
                s = data.decode('utf-8')
                for tag in ('dc:creator', 'cp:lastModifiedBy', 'Company', 'Manager', 'dc:title', 'dc:subject', 'cp:keywords', 'dc:description'):
                    s = re.sub(rf'<{tag}>[^<]*</{tag}>', f'<{tag}></{tag}>', s)
                data = s.encode('utf-8')
            zo.writestr(it, data)
    tmp.replace(path)


def write_xlsx(pid, did, path):
    import openpyxl
    rd = Redactor(pid)
    wb = openpyxl.load_workbook(src_path(pid, doc_of(pid, did)))
    for ws in wb.worksheets:
        ws.title = rd.text(ws.title, did)[:31]
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if v is None: continue
                if pid == 'kolven' and did == 'form' and isinstance(v, (int, float)) and not isinstance(v, bool):
                    c.value = None
                elif isinstance(v, str) and not v.startswith('='):
                    s = v
                    if pid == 'ekorren' and did == 'tid':
                        s = re.sub(r'\b(20\d\d)\b', lambda m: str(int(m.group(1)) + 1), s)
                    s = rd.text(s, did)
                    c.value = s if s.strip() else None
                elif hasattr(v, 'year') and pid == 'ekorren' and did == 'tid':
                    c.value = v.replace(year=v.year + 1)
    wb.properties.creator = ''
    wb.properties.lastModifiedBy = ''
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    clean_props(path)


def write_docx(pid, did, path):
    import docx
    rd = Redactor(pid)
    d = docx.Document(src_path(pid, doc_of(pid, did)))

    def fix(paragraphs):
        for p in paragraphs:
            t = p.text.replace('\xa0', ' ')
            new = re.sub(r' {2,}', ' ', rd.text(t, did)).strip() if t.strip() else t
            if new != t.strip() and p.runs:
                p.runs[0].text = new
                for r in p.runs[1:]: r.text = ''
    fix(d.paragraphs)
    for tb in d.tables:
        for row in tb.rows:
            for cell in row.cells: fix(cell.paragraphs)
    for s in d.sections:
        for part in (s.header, s.footer, s.first_page_header, s.first_page_footer, s.even_page_header, s.even_page_footer):
            if part.is_linked_to_previous: continue
            fix(part.paragraphs)
            for dr in part._element.xpath('.//w:drawing'):  # contractor logo
                dr.getparent().remove(dr)
            for rid, rel in list(part.part.rels.items()):
                if 'image' in rel.reltype: part.part.drop_rel(rid)
    cp = d.core_properties
    cp.author = ''; cp.last_modified_by = ''; cp.title = ''; cp.comments = ''
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(path)
    clean_props(path)


def job(a):
    pid, f, root, force = a
    path = root / f['folder'] / f['name'] if f['folder'] else root / f['name']
    if path.exists() and not force: return str(path), 0
    ext = path.suffix.lower()
    if ext == '.pdf':
        imgs = pdf_pages(pid, f['doc'])
        write_pdf(path, imgs)
        return str(path), len(imgs)
    if ext == '.xlsx':
        write_xlsx(pid, f['doc'], path); return str(path), 1
    if ext == '.docx':
        write_docx(pid, f['doc'], path); return str(path), 1
    raise ValueError(path)


def main(pids, force=False, base=ROOT):
    jobs = []
    for pid in pids:
        root = base / TITLES[pid]
        for f in gen_files(pid):
            jobs.append((pid, f, root, force))
    jobs.sort(key=lambda j: -j[1]['pages'])
    n = 0
    with ProcessPoolExecutor(WORKERS) as ex:
        for p, k in ex.map(job, jobs):
            n += k
    log(f'dropfolders: {len(jobs)} files, {n} pages')


if __name__ == '__main__':
    a = sys.argv[1:]
    base = Path(a[a.index('--out') + 1]) if '--out' in a else ROOT
    pids = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] != '--out')]
    main(pids or list(TITLES), '--force' in a, base)
