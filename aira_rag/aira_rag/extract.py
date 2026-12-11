"""Extract header-aware, bounded chunks from .docx / .xlsx / .pdf sources.

Design rules (they drive retrieval quality):
  * A table row becomes ONE chunk written as "Header: value; Header: value" so a
    value is never separated from its column name.
  * Small tables additionally yield one whole-table chunk (kind="table"); their
    row chunks point at it through parent_id so the retriever can collapse them.
  * Prose is split under its heading path, which is kept as context.
  * Blank form-template rows (labels only) are dropped as noise.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook

COLUMNS = ["chunk_id", "source", "authority", "status", "category", "kind", "parent_id",
           "heading_path", "locator", "title", "text", "n_chars"]
EMPTY_MARKERS = {"", "-", "—", "–", "n/a", "na", "missing", "tbd", "none"}


@dataclass
class Chunk:
    source: str
    kind: str            # prose | row | table
    heading_path: str
    locator: str
    title: str
    text: str
    parent_id: str = ""
    meta: dict = field(default_factory=dict)

    def key(self) -> str:
        return hashlib.sha1(f"{self.source}|{self.locator}|{self.kind}|{self.text}".encode()).hexdigest()[:14]


def clean(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        v = round(v, 4)
        v = int(v) if v == int(v) else v
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    return re.sub(r"[ \t\r\f\v]+", " ", str(v)).replace("\n ", "\n").strip()


def one_line(s: str) -> str:
    return re.sub(r"\s*\n\s*", " ", s).strip()


def is_empty(v: str) -> bool:
    return v.strip().lower() in EMPTY_MARKERS


# ------------------------------------------------------------------ shared helpers
def split_text(text: str, limit: int) -> list[str]:
    """Split on sentence/line boundaries into pieces <= limit chars."""
    text = text.strip()
    if len(text) <= limit:
        return [text]
    parts = re.split(r"(?<=[.;:!?])\s+|\n+", text)
    out, buf = [], ""
    for p in parts:
        while len(p) > limit:  # very long unbroken run
            cut = p.rfind(" ", 0, limit) or limit
            out.append((buf + " " + p[:cut]).strip()) if buf else out.append(p[:cut])
            buf, p = "", p[cut:].strip()
        if buf and len(buf) + len(p) + 1 > limit:
            out.append(buf)
            buf = p
        else:
            buf = f"{buf} {p}".strip()
    if buf:
        out.append(buf)
    return [o for o in out if o]


def row_chunks(source, heading_path, locator_base, header, row, limit, parent_id="") -> list[Chunk]:
    """Render one table row; split into several chunks if it exceeds `limit`."""
    key_val = one_line(row[0]) if row and not is_empty(row[0]) else ""
    key_hdr = header[0] if header and header[0] else ""
    fields = []
    for h, v in zip(header, row):
        v = one_line(v) if "\n" not in v else v.replace("\n", " ")
        if is_empty(v):
            continue
        fields.append((h.strip(), v))
    if not fields:
        return []
    prefix = f"{key_hdr}: {key_val}" if key_val and key_hdr else ""
    title = f"{heading_path} > {key_val}" if key_val else heading_path
    pieces, buf = [], []
    size = len(prefix)

    def flush():
        nonlocal buf, size
        if buf:
            pieces.append(buf)
        buf, size = [], len(prefix)

    for h, v in fields:
        if prefix and h == key_hdr and v == key_val:
            continue
        seg = f"{h}: {v}" if h else v
        if len(seg) > limit:                     # one huge cell: split it
            flush()
            for j, part in enumerate(split_text(v, limit - len(h) - 10)):
                pieces.append([f"{h} (part {j+1}): {part}" if h else part])
            continue
        if size + len(seg) + 2 > limit:
            flush()
        buf.append(seg)
        size += len(seg) + 2
    flush()
    out = []
    for n, piece in enumerate(pieces, 1):
        text = "; ".join(([prefix] if prefix else []) + piece)
        loc = locator_base + (f" (part {n}/{len(pieces)})" if len(pieces) > 1 else "")
        out.append(Chunk(source, "row", heading_path, loc, title, text, parent_id))
    return out


def table_to_chunks(source, heading_path, locator_base, header, rows, cfg_limit, small_limit) -> list[Chunk]:
    """rows: list of (locator_suffix, cells). Returns row chunks (+ optional whole-table chunk)."""
    n_cols = len(header)
    kept = []
    for loc, cells in rows:
        cells = (cells + [""] * n_cols)[:n_cols]
        filled = sum(1 for c in cells if not is_empty(c))
        if n_cols >= 4 and filled <= 2:      # blank template row (ID + label only)
            continue
        if filled == 0:
            continue
        kept.append((loc, cells))
    if not kept:
        return []
    rendered = []
    for loc, cells in kept:
        rendered.append((loc, cells, "; ".join(f"{h}: {one_line(v)}" for h, v in zip(header, cells) if not is_empty(v))))
    out: list[Chunk] = []
    total = sum(len(r[2]) for r in rendered) + len(heading_path)
    parent_id = ""
    if 1 < len(rendered) <= 12 and total <= small_limit:
        text = "\n".join(r[2] for r in rendered)
        loc = f"{locator_base} ({rendered[0][0]}–{rendered[-1][0]})" if rendered[0][0] != rendered[-1][0] else locator_base
        parent = Chunk(source, "table", heading_path, loc, heading_path, text)
        parent_id = parent.key()
        out.append(parent)
    for loc, cells, _ in rendered:
        out.extend(row_chunks(source, heading_path, f"{locator_base} {loc}", header, cells, cfg_limit, parent_id))
    return out


def prose_chunks(source, heading_path, locator_base, paragraphs: list[tuple[str, str]], limit) -> list[Chunk]:
    """paragraphs: (locator_label, text). Groups consecutive paragraphs up to `limit`."""
    out, buf, labels = [], [], []

    def flush():
        if not buf:
            return
        text = "\n".join(buf)
        if len(text) >= 20:
            lab = labels[0] if labels[0] == labels[-1] else f"{labels[0]}–{labels[-1]}"
            out.append(Chunk(source, "prose", heading_path, f"{locator_base} {lab}".strip(), heading_path, text))
        buf.clear(); labels.clear()

    for lab, text in paragraphs:
        for piece in split_text(text, limit):
            if buf and sum(len(b) + 1 for b in buf) + len(piece) > limit:
                flush()
            buf.append(piece); labels.append(lab)
    flush()
    return out


# ------------------------------------------------------------------ DOCX
def _bold_row(row) -> bool:
    runs = [r for c in row.cells for p in c.paragraphs for r in p.runs if r.text.strip()]
    return bool(runs) and all(r.bold for r in runs)


def extract_docx(path: Path, limit: int, small: int) -> list[Chunk]:
    doc = Document(path)
    src = path.name
    stack: dict[int, str] = {}
    paras: list[tuple[str, str]] = []
    chunks: list[Chunk] = []
    state = {"table": 0, "para": 0}

    def hp() -> str:
        return " > ".join(stack[k] for k in sorted(stack))

    def flush():
        nonlocal paras
        if paras:
            chunks.extend(prose_chunks(src, hp() or Path(src).stem, "", paras, limit))
        paras = []

    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            p = Paragraph(child, doc)
            text = re.sub(r"\s+", " ", p.text).strip()
            if not text:
                continue
            state["para"] += 1
            style = (p.style.name or "").lower() if p.style is not None else ""
            m = re.match(r"heading (\d)", style)
            if m or style == "title":
                flush()
                lvl = int(m.group(1)) if m else 0
                for k in [k for k in stack if k >= lvl]:
                    del stack[k]
                stack[lvl] = text
                continue
            is_list = "list" in style or (p._p.pPr is not None and p._p.pPr.numPr is not None)
            paras.append((f"¶{state['para']}", ("• " + text) if is_list else text))
        elif child.tag == qn("w:tbl"):
            flush()
            state["table"] += 1
            tbl = Table(child, doc)
            grid = []
            for row in tbl.rows:
                cells, last = [], None
                for c in row.cells:
                    if c._tc is last:
                        continue
                    last = c._tc
                    cells.append("\n".join(pp.text.strip() for pp in c.paragraphs if pp.text.strip()))
                if any(cells):
                    grid.append(cells)
            if not grid:
                continue
            base = f"table {state['table']}"
            n_cols = max(len(r) for r in grid)
            has_header = n_cols >= 3 or (n_cols == 2 and _bold_row(tbl.rows[0]))
            path = hp() or Path(src).stem
            if n_cols == 1 or len(grid) == 1 and not has_header:
                chunks.extend(prose_chunks(src, path, base, [(f"row {i+1}", " ".join(r)) for i, r in enumerate(grid)], limit))
            elif has_header:
                header = grid[0] + [""] * (n_cols - len(grid[0]))
                header = [h or f"Column {i+1}" for i, h in enumerate(header)]
                rows = [(f"row {i+2}", r) for i, r in enumerate(grid[1:])]
                chunks.extend(table_to_chunks(src, path, base, header, rows, limit, small))
            else:  # key/value table
                chunks.extend(prose_chunks(src, path, base, [(f"row {i+1}", f"{r[0]}: {r[1] if len(r) > 1 else ''}") for i, r in enumerate(grid)], limit))
    flush()
    return chunks


# ------------------------------------------------------------------ XLSX
def recalculate_if_needed(path: Path, workdir: Path) -> Path:
    """Formula cells saved without cached values read as blank; recalc via LibreOffice."""
    wb_f = load_workbook(path)
    wb_v = load_workbook(path, data_only=True)
    missing = sum(1 for ws in wb_f for r in ws.iter_rows() for c in r
                  if isinstance(c.value, str) and c.value.startswith("=") and wb_v[ws.title][c.coordinate].value is None)
    if not missing:
        return path
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print(f"  WARN {path.name}: {missing} formula cells have no cached value and LibreOffice is not installed")
        return path
    workdir.mkdir(parents=True, exist_ok=True)
    subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(workdir), str(path)],
                   check=True, capture_output=True, timeout=180)
    out = workdir / path.name
    print(f"  recalculated {missing} formula cells in {path.name}")
    return out if out.exists() else path


def extract_xlsx(path: Path, limit: int, small: int) -> list[Chunk]:
    with tempfile.TemporaryDirectory() as tmp:
        src_path = recalculate_if_needed(path, Path(tmp))
        wb = load_workbook(src_path, data_only=True)
        chunks: list[Chunk] = []
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            grid = [[clean(c.value) for c in row] for row in ws.iter_rows()]
            bold = [[bool(c.font and c.font.b) for c in row] for row in ws.iter_rows()]
            for rng in ws.merged_cells.ranges:        # fill vertical merges down
                if rng.max_row > rng.min_row:
                    v = grid[rng.min_row - 1][rng.min_col - 1]
                    for r in range(rng.min_row, rng.max_row + 1):
                        for c in range(rng.min_col, rng.max_col + 1):
                            grid[r - 1][c - 1] = v
            # classify rows
            items = []
            for i, row in enumerate(grid, 1):
                while row and not row[-1]:
                    row.pop()
                filled = [v for v in row if v]
                if not filled:
                    items.append(("blank", i, []))
                elif len(filled) == 1:
                    items.append(("text", i, filled))
                else:
                    items.append(("row", i, row))
            banner = ""
            prose: list[tuple[str, str]] = []
            idx = 0
            sheet = ws.title

            def path_() -> str:
                return sheet + (f" > {banner}" if banner else "")

            def flush_prose():
                nonlocal prose
                if prose:
                    chunks.extend(prose_chunks(path.name, path_(), f"sheet '{sheet}'", prose, limit))
                prose = []

            while idx < len(items):
                kind, rno, cells = items[idx]
                if kind == "blank":
                    idx += 1
                    continue
                if kind == "text":
                    nxt = next((it for it in items[idx + 1: idx + 3] if it[0] != "blank"), None)
                    if nxt and nxt[0] == "row":      # a title for the table that follows
                        flush_prose()
                        banner = one_line(cells[0])[:160]
                    else:
                        prose.append((f"row {rno}", cells[0]))
                    idx += 1
                    continue
                # a table block: consecutive "row" items (blank rows end it)
                flush_prose()
                block = []
                while idx < len(items) and items[idx][0] == "row":
                    block.append(items[idx])
                    idx += 1
                width = max(len(b[2]) for b in block)
                first_bold = any(bold[block[0][1] - 1])
                header_ok = width >= 3 or first_bold or len(block) > 1 and width == 2 and first_bold
                if width == 2 and not first_bold:      # key/value list
                    chunks.extend(prose_chunks(path.name, path_(), f"sheet '{sheet}'",
                                  [(f"row {b[1]}", f"{b[2][0]}: {b[2][1]}") for b in block], limit))
                    continue
                header = [h or f"Column {i+1}" for i, h in enumerate(block[0][2] + [""] * (width - len(block[0][2])))]
                rows = [(f"row {b[1]}", b[2]) for b in block[1:]]
                chunks.extend(table_to_chunks(path.name, path_(), f"sheet '{sheet}'", header, rows, limit, small))
            flush_prose()
        return chunks


# ------------------------------------------------------------------ PDF
def extract_pdf(path: Path, limit: int, small: int) -> list[Chunk]:
    from pypdf import PdfReader
    chunks: list[Chunk] = []
    for n, page in enumerate(PdfReader(str(path), strict=False).pages, 1):
        text = page.extract_text() or ""
        paras = [(f"p{n}", re.sub(r"\s+", " ", p).strip()) for p in re.split(r"\n{2,}", text) if p.strip()]
        chunks.extend(prose_chunks(path.name, Path(path.name).stem, f"page {n}", paras, limit))
    if not chunks:
        print(f"  WARN {path.name}: no text layer found (scanned PDF? OCR needed)")
    return chunks



# ------------------------------------------------------------------ HTML
class _Page(HTMLParser):
    """Visible text with structure: headings, tier-matrix rows, <select> option lists."""
    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "label", "section", "br"}
    SKIP = {"script", "style", "noscript", "svg", "button", "textarea"}   # non-void only (void tags never close)

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.buf: list[str] = []
        self.items: list[tuple] = []     # ("h", level, text) | ("p", text) | ("row", [cells]) | ("opts", label, [..])
        self.stack: list[tuple[str, str]] = []
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.in_select = False
        self.opts: list[str] = []
        self.last_label = ""
        self.heading_level = 0

    def _flush(self):
        t = re.sub(r"\s+", " ", " ".join(self.buf)).strip()
        self.buf = []
        if not t:
            return
        if self.heading_level:
            self.items.append(("h", self.heading_level, t)); self.heading_level = 0
        else:
            self.items.append(("p", t))

    def handle_starttag(self, tag, attrs):
        cls = dict(attrs).get("class", "") or ""
        self.stack.append((tag, cls))
        if tag in self.SKIP:
            self.skip += 1
            return
        if tag == "select":
            self._flush(); self.in_select, self.opts = True, []
        elif tag == "div" and "tier-matrix-row" in cls:
            self._flush(); self.row = []
        elif self.row is not None and tag == "div":
            self.cell = []
        elif tag in self.BLOCK and not self.in_select:
            self._flush()
            if tag in {"h1", "h2", "h3"}:
                self.heading_level = int(tag[1])
            elif "card-head" in cls:
                self.heading_level = 2

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag == "select":
            vals = [o for o in self.opts if o and not o.lower().startswith(("select", "custom"))]
            if vals:
                self.items.append(("opts", self.last_label, vals))
            self.in_select = False
        elif self.row is not None and tag == "div":
            if self.cell is not None:
                self.row.append(" ".join(self.cell).strip()); self.cell = None
            else:
                self.items.append(("row", self.row)); self.row = None
        elif tag in self.BLOCK and not self.in_select:
            if tag == "label":      # remembered for the following <select>; not emitted as text
                self.last_label = re.sub(r"\s+", " ", " ".join(self.buf)).strip(" *")
                self.buf = []
                return
            self._flush()

    def handle_data(self, data):
        if self.skip or not data.strip():
            return
        d = data.strip()
        if self.in_select:
            self.opts.append(d)
        elif self.cell is not None:
            self.cell.append(d)
        else:
            self.buf.append(d)


_UI_NOISE = re.compile(
    r"^(?:[—–-]|pending|\d+%|— / 15|complete .*|step \d of \d.*|risk tier —|severity —|approval level —|manager level —|"
    r"impact|likelihood|inherent risk pending|residual risk pending|completion \d+%|assigned from residual risk score|"
    r"jazzworld · ai risk assessment calculator|jazzworld ai risk assessment calculator|.{0,2})$", re.I)


def _js_scales(html: str) -> list[tuple[str, str, str, list[str]]]:
    """Pull (scale_type, group, criterion, [5 definitions]) out of the calculator's JS arrays."""
    m = re.search(r"<script>(.*?)</script>", html, re.S)
    js = m.group(1) if m else ""
    marks = [(js.find(f"const {n} = "), n) for n in ("impact", "likelihood", "controls")]
    group_re = re.compile(r"\[\s*'([^']+)'\s*,\s*'(\w+)'\s*,\s*\[")
    crit_re = re.compile(r"\[\s*'([^']+)'\s*,\s*\[((?:\s*'(?:[^'\\]|\\.)*'\s*,?){5})\s*\]\s*\]")
    groups = [(g.start(), g.group(1)) for g in group_re.finditer(js)]
    out = []
    for c in crit_re.finditer(js):
        defs = [d.replace("\\'", "'") for d in re.findall(r"'((?:[^'\\]|\\.)*)'", c.group(2))]
        scale = next((n for pos, n in sorted(marks, reverse=True) if 0 <= pos < c.start()), "")
        group = next((g for pos, g in reversed(groups) if pos < c.start()), "")
        out.append((scale, group, c.group(1), defs))
    return out


def extract_html(path: Path, limit: int, small: int) -> list[Chunk]:
    src, raw = path.name, path.read_text(encoding="utf-8", errors="ignore")
    page = _Page()
    page.feed(raw)
    page._flush()
    chunks: list[Chunk] = []
    stack: dict[int, str] = {}
    base = "Calculator"
    paras: list[tuple[str, str]] = []
    n = 0

    def hp():
        return base + "".join(f" > {stack[k]}" for k in sorted(stack))

    def flush():
        nonlocal paras
        if paras:
            chunks.extend(prose_chunks(src, hp(), "", paras, limit))
        paras = []

    items, i = page.items, 0
    while i < len(items):
        it = items[i]
        n += 1
        if it[0] == "h":
            flush()
            for k in [k for k in stack if k >= it[1]]:
                del stack[k]
            stack[it[1]] = it[2]
        elif it[0] == "p":
            if not _UI_NOISE.match(it[1]):
                paras.append((f"item {n}", it[1]))
        elif it[0] == "opts":
            paras.append((f"item {n}", f"{it[1] or 'Options'} options: " + ", ".join(it[2])))
        elif it[0] == "row":
            flush()
            rows = []
            while i < len(items) and items[i][0] == "row":
                rows.append(items[i][1]); i += 1
            i -= 1
            header = rows[0]
            chunks.extend(table_to_chunks(src, hp(), "tier matrix", header,
                                          [(f"row {j+2}", r) for j, r in enumerate(rows[1:])], limit, small))
        i += 1
    flush()
    labels = {"impact": "Impact scale", "likelihood": "Likelihood scale", "controls": "Control strength scale"}
    for scale, group, crit, defs in _js_scales(raw):
        hdr = ["Criterion"] + [f"Score {k}" for k in range(1, 6)]
        chunks.extend(row_chunks(src, f"Calculator > {labels.get(scale, scale)} > {group}", f"scale {crit}",
                                 hdr, [crit] + defs, limit))
    return chunks


def extract_file(path: Path, limit: int, small: int) -> list[Chunk]:
    ext = path.suffix.lower()
    fn = {".docx": extract_docx, ".xlsx": extract_xlsx, ".pdf": extract_pdf, ".html": extract_html, ".htm": extract_html}.get(ext)
    return fn(path, limit, small) if fn else []
