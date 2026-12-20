#!/opt/homebrew/bin/python3
"""Canon G2010 Hub - local control page for printing, scanning and maintenance.

Runs a small web server on 127.0.0.1:8765 (this Mac only) and serves one page.
No AI, no internet. Uses: CUPS (lp/lpstat), SANE (scanimage), tesseract, qpdf, Pillow.
"""
import base64, hashlib, io, json, math, os, re, statistics, subprocess, sys, time, uuid, urllib.parse, shutil
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

PORT = 8765
PRINTER = "Canon_G2010_Gutenprint"
HOME = Path(__file__).resolve().parent
WORK = HOME / "work"            # temporary uploads + scans
SCANS = WORK / "scans"
OUT = Path.home() / "Documents" / "Scans"
for d in (WORK, SCANS, OUT):
    d.mkdir(parents=True, exist_ok=True)

BIN = "/opt/homebrew/bin" if Path("/opt/homebrew/bin").exists() else "/usr/local/bin"  # Apple silicon / Intel Homebrew
LP, LPSTAT, CANCEL, CUPSENABLE = "/usr/bin/lp", "/usr/bin/lpstat", "/usr/bin/cancel", "/usr/sbin/cupsenable"
SCANIMAGE, TESSERACT, QPDF = f"{BIN}/scanimage", f"{BIN}/tesseract", f"{BIN}/qpdf"

from PIL import Image, ImageOps, ImageFilter, ImageChops  # noqa: E402
Image.init()
PDFTOPPM = f"{BIN}/pdftoppm"

# ---------------------------------------------------------------- maintenance
# Command strings come from Canon's own Mac utility (CIJCommandInfo.ucmd).
MAINT = {
    "cleaning":   "@CLEANING=1ALL",
    "deep":       "@CLEANING=2ALL",
    "system":     "@CLEANING=4ALL",
    "nozzle":     "@TESTPRINT=NOZZLECHECK",
    "align":      "@TESTPRINT=REGICHECK",
    "platen":     "@ROLLERCLEANING=PLATEN",
    "roller":     "@ROLLERCLEANING=ROLLER",
    "poweroff":   "@POWEROFF",
}
_X = '<?xml version="1.0" encoding="utf-8" ?><cmd xmlns:ivec="http://www.canon.com/ns/cmd/2008/07/common/"'
_START = _X + '><ivec:contents><ivec:operation>StartJob</ivec:operation><ivec:param_set servicetype="print"><ivec:jobID>00000001</ivec:jobID><ivec:bidi>0</ivec:bidi></ivec:param_set></ivec:contents></cmd>'
_SHIFT = _X + ' xmlns:vcn="http://www.canon.com/ns/cmd/2008/07/canon/"><ivec:contents><ivec:operation>VendorCmd</ivec:operation><ivec:param_set servicetype="print"><vcn:ijoperation>ModeShift</vcn:ijoperation><vcn:ijmode>1</vcn:ijmode><ivec:jobID>00000001</ivec:jobID></ivec:param_set></ivec:contents></cmd>'
_END = _X + '><ivec:contents><ivec:operation>EndJob</ivec:operation><ivec:param_set servicetype="print"><ivec:jobID>00000001</ivec:jobID></ivec:param_set></ivec:contents></cmd>'


def run(cmd, timeout=600):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()


def maintenance(name):
    if name == "testpage":
        run([CUPSENABLE, PRINTER])
        return run([LP, "-d", PRINTER, "-o", "PageSize=A4", "-o", "MediaType=Plain",
                    "-t", "Test page", "/usr/share/cups/data/testprint"])
    cmd = MAINT[name]
    data = (_START + _SHIFT).encode() + b"\x1b[K\x02\x00\x00\x1f" + \
        f"BJLSTART\nControlMode=Common\n{cmd}\nBJLEND\n".encode() + _END.encode()
    f = WORK / f"maint-{name}.bin"
    f.write_bytes(data)
    run([CUPSENABLE, PRINTER])
    return run([LP, "-d", PRINTER, "-o", "raw", "-t", f"Maintenance {name}", str(f)])


# ---------------------------------------------------------------- printing
QUALITY = {"draft": "300dpi", "standard": "602x600dpi", "high": "600dpi", "photo": "604x600dpi"}
MEDIA = {"plain": "Plain", "glossy": "GlossyPaperStandard", "glossy2": "PhotoPlusGloss2",
         "matte": "PhotopaperMatte", "envelope": "Envelope"}
SIZES = {"A4": "A4", "Letter": "Letter", "Legal": "Legal", "4x6": "w288h432"}


def print_file(path, o):
    args = [LP, "-d", PRINTER, "-t", o.get("title", path.name),
            "-o", f"PageSize={SIZES.get(o.get('size'), 'A4')}",
            "-o", f"MediaType={MEDIA.get(o.get('media'), 'Plain')}",
            "-o", f"Resolution={QUALITY.get(o.get('quality'), '602x600dpi')}",
            "-o", "ColorModel=" + ("Gray" if o.get("color") == "gray" else "RGB")]
    copies = max(1, min(99, int(o.get("copies") or 1)))
    args += ["-n", str(copies)]
    if copies > 1:
        args += ["-o", "collate=true"]
    if o.get("fit", True):
        args += ["-o", "fit-to-page"]
    if o.get("orientation") == "landscape" and path.suffix.lower() in (".pdf", ".txt"):
        args += ["-o", "landscape"]
    nup = str(o.get("nup") or "1")
    if nup in {"2", "4", "6", "9", "16"}:
        args += ["-o", f"number-up={nup}"]
    if o.get("sides") in ("odd", "even"):
        args += ["-o", f"page-set={o['sides']}"]
    if o.get("reverse"):
        args += ["-o", "outputorder=reverse"]
    if o.get("borderless"):
        args += ["-o", "StpFullBleed=True"]
    pages = re.sub(r"[^0-9,\-]", "", o.get("pages", ""))
    if pages:
        args += ["-P", pages]
    run([CUPSENABLE, PRINTER])
    return run(args + [str(path)])


UPLOADS = WORK / "uploads"
UPLOADS.mkdir(exist_ok=True)
for _old in UPLOADS.glob("*"):          # clear uploads older than a day
    if time.time() - _old.stat().st_mtime > 86400:
        _old.unlink()


def upload(raw, fname):
    token = uuid.uuid4().hex[:10]
    f = UPLOADS / f"{token}-{fname}"
    f.write_bytes(raw)
    if f.suffix.lower() in (".heic", ".heif"):      # Pillow cannot read HEIC: let macOS convert it
        jpg = f.with_suffix(".jpg")
        run(["/usr/bin/sips", "-s", "format", "jpeg", str(f), "--out", str(jpg)])
        if jpg.exists():
            f.unlink()
            f = jpg
    pages = pdf_pages(f) if f.suffix.lower() == ".pdf" else 1
    return {"token": token, "name": fname, "pages": pages}


def pdf_pages(f):
    code, out = run([QPDF, "--show-npages", str(f)])
    return int(out) if code == 0 and out.strip().isdigit() else 0


# ---------------------------------------------------------------- page layout
# The hub lays out pictures (and PDFs printed several to a sheet) itself, so the
# preview on the page is exactly what comes out of the printer.
PAPER_MM = {"A4": (210, 297), "Letter": (215.9, 279.4), "Legal": (215.9, 355.6), "4x6": (101.6, 152.4)}
GRID = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3), 16: (4, 4)}   # rows, columns on a portrait sheet
PREVIEW_DPI, PRINT_DPI = 100, 300
_pages_cache = {}


def page_list(spec, n):
    spec = re.sub(r"[^0-9,\-]", "", spec or "")
    if not spec:
        return list(range(n))
    out = []
    for part in filter(None, spec.split(",")):
        a, dash, b = part.partition("-")
        lo = int(a) if a else 1
        hi = (int(b) if b else n) if dash else lo
        out += [i - 1 for i in range(max(lo, 1), min(hi, n) + 1)]
    return out


def load_page(f, page, dpi):
    key = (str(f), page, dpi)
    if key not in _pages_cache:
        if len(_pages_cache) > 80:
            _pages_cache.clear()
        if page is None:
            im = Image.open(f)
            im.draft("RGB", (dpi * 14, dpi * 14))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((dpi * 14, dpi * 14))
        else:
            out = WORK / f"page-{uuid.uuid4().hex[:8]}"
            run([PDFTOPPM, "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile", "-png", str(f), str(out)])
            png = out.with_suffix(".png")
            im = Image.open(png).convert("RGB")
            png.unlink()
        _pages_cache[key] = im
    return _pages_cache[key]


def compose(files, o, dpi, only=None):
    """Lay pages onto sheets. Returns (number of sheets, [sheet images])."""
    pages = []
    for f in files:
        pages += [(f, i + 1) for i in range(pdf_pages(f))] if f.suffix.lower() == ".pdf" else [(f, None)]
    pages = [pages[i] for i in page_list(o.get("pages"), len(pages))]
    nup = int(o.get("nup") or 1)
    nup = nup if nup in GRID else 1
    rows, cols = GRID[nup]
    w_mm, h_mm = PAPER_MM.get(o.get("size"), PAPER_MM["A4"])
    orient = o.get("orientation", "auto")
    if orient == "landscape":
        w_mm, h_mm, rows, cols = h_mm, w_mm, cols, rows
    px = lambda mm: round(mm / 25.4 * dpi)
    W, H = px(w_mm), px(h_mm)
    margin = 0 if o.get("borderless") else px(5)
    gap = px(4) if nup > 1 else 0
    cw = (W - 2 * margin - (cols - 1) * gap) // cols
    ch = (H - 2 * margin - (rows - 1) * gap) // rows
    n = max(1, math.ceil(len(pages) / nup))
    sheets = []
    for s in range(n):
        if only is not None and s != min(only, n - 1):
            continue
        sheet = Image.new("RGB", (W, H), "white")
        for k, (f, p) in enumerate(pages[s * nup:(s + 1) * nup]):
            im = load_page(f, p, dpi)
            if orient == "auto" and im.width != im.height and (im.width > im.height) != (cw > ch):
                im = im.rotate(90, expand=True)
            im = ImageOps.contain(im, (cw, ch)) if o.get("fit", True) else ImageOps.fit(im, (cw, ch))
            r, c = divmod(k, cols)
            sheet.paste(im, (margin + c * (cw + gap) + (cw - im.width) // 2,
                             margin + r * (ch + gap) + (ch - im.height) // 2))
        sheets.append(sheet.convert("L") if o.get("color") == "gray" else sheet)
    return n, sheets


def printable(files, o):
    """A single PDF/text file at one page per sheet goes to CUPS as it is (sharpest text).
    Everything else is laid out here, so it prints exactly like the preview."""
    o = dict(o)
    nup = str(o.get("nup") or "1")
    if len(files) == 1 and (files[0].suffix.lower() == ".txt" or (files[0].suffix.lower() == ".pdf" and nup == "1")):
        return files[0], o
    keys = ("size", "orientation", "nup", "fit", "borderless", "color", "pages")
    key = hashlib.sha1(json.dumps([[str(f) for f in files], [o.get(k) for k in keys]]).encode()).hexdigest()[:10]
    out = UPLOADS / f"{key}-layout.pdf"
    if not out.exists():
        _, sheets = compose(files, o, PRINT_DPI)
        sheets[0].save(out, "PDF", save_all=True, append_images=sheets[1:], resolution=PRINT_DPI, quality=92)
    o.update(nup="1", pages="", fit=True, orientation="auto")
    return out, o


def upload_path(token):
    if not re.fullmatch(r"[0-9a-f]{10}", token or ""):
        return None
    found = list(UPLOADS.glob(f"{token}-*"))
    return found[0] if found else None


def job_state(job):
    """queued/printing while CUPS still holds the job, done once it has left the queue."""
    _, jobs = run([LPSTAT, "-o", PRINTER])
    _, p = run([LPSTAT, "-p", PRINTER])
    if "disabled" in p:
        return "error"
    return "active" if any(l.split()[:1] == [job] for l in jobs.splitlines()) else "done"


_progress = {"msg": None, "since": time.time()}
JOB_PAGES = {}   # job id -> number of sheets, for jobs sent from the hub
STALL_SECONDS = 150


def connected():
    """True when the printer is switched on and plugged in. The print queue cannot tell:
    it says "idle" even with the cable out, so ask the USB bus directly."""
    _, out = run(["/usr/sbin/ioreg", "-p", "IOUSB", "-w0"])
    return bool(re.search(r"canon|\bG20\d\d", out, re.I))


def status():
    _, p = run([LPSTAT, "-p", PRINTER])
    _, jobs = run([LPSTAT, "-o", PRINTER])
    state = "idle"
    if "disabled" in p:
        state = "paused"
    elif "printing" in p:
        state = "printing"
    detail = " ".join(l.strip() for l in p.splitlines()[1:])
    # A job whose progress text has not changed for a long time usually means
    # the printer is showing an error on its display.
    if state == "printing":
        if detail != _progress["msg"]:
            _progress.update(msg=detail, since=time.time())
        elif time.time() - _progress["since"] > STALL_SECONDS:
            state = "stalled"
    else:
        _progress.update(msg=None, since=time.time())
    if not connected():
        state = "offline"
    # lpq gives each job's name and its place in line ("active" = printing now)
    _, q = run(["/usr/bin/lpq", "-P", PRINTER])
    job_list = []
    for line in q.splitlines():
        m = re.match(r"^(\w+)\s+\S+\s+(\d+)\s+(.*?)\s+\d+ bytes\s*$", line)
        if m:
            jid = f"{PRINTER}-{m.group(2)}"
            job_list.append({"id": jid, "rank": m.group(1), "title": m.group(3).strip(),
                             "pages": JOB_PAGES.get(jid)})
    # The driver reports progress as e.g. "Printing page 2, 45% complete."
    pct = re.search(r"(\d+)%", detail)
    page = re.search(r"page (\d+)", detail, re.I)
    progress = {"pct": int(pct.group(1)) if pct else None, "page": int(page.group(1)) if page else None}
    return {"state": state, "connected": state != "offline", "detail": detail, "jobs": job_list, "progress": progress}


# ---------------------------------------------------------------- scanning
_dev = {"id": None}
SCAN_AREA = {"A4": (210, 297), "Letter": (215.9, 279.4), "full": (216.0, 297.0), "4x6": (101.6, 152.4)}


def scanner_id():
    if not _dev["id"]:
        _, out = run([SCANIMAGE, "-L"], timeout=60)
        m = re.search(r"device `(pixma:[^']+)'", out)
        _dev["id"] = m.group(1) if m else None
    return _dev["id"]


def thumb(sid):
    src = SCANS / f"{sid}.png"
    im = Image.open(src)
    im.thumbnail((420, 600))
    im.convert("RGB").save(SCANS / f"{sid}.thumb.jpg", quality=80)


def scan(o):
    dev = scanner_id()
    if not dev:
        return 1, "Scanner not found. Is the printer switched on and the USB cable connected?"
    mode = {"color": "Color", "gray": "Gray", "bw": "Lineart"}.get(o.get("mode"), "Color")
    res = str(o.get("res") if str(o.get("res")) in {"75", "150", "300", "600"} else 300)
    area = o.get("area", "A4")
    w, h = SCAN_AREA.get(area, SCAN_AREA["A4"])
    sid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    dst = SCANS / f"{sid}.png"
    code, out = run([SCANIMAGE, "-d", dev, "--mode", mode, "--resolution", res,
                     "-x", str(w), "-y", str(h), "--format=png", "-o", str(dst)], timeout=600)
    if code != 0 or not dst.exists():
        _dev["id"] = None
        return 1, "Scan failed: " + out[-400:]
    shutil.copy(dst, SCANS / f"{sid}.orig.png")
    if o.get("autocrop"):
        edit_scan(sid, "autocrop")
    thumb(sid)
    return 0, sid


def find_item(im):
    """Box of the item on the glass, found against the lid colour (the lid shows on most
    of the scan's border). Specks and the scanner's shaded edge are ignored. None if unsure."""
    k = 8
    g = im.convert("L").resize((max(1, im.width // k), max(1, im.height // k)), Image.BOX).filter(ImageFilter.GaussianBlur(1.5))
    w, h = g.size
    e = max(2, min(w, h) // 60)
    g = g.crop((e, e, w - e, h - e))
    w, h = g.size
    px = g.load()
    ring = [px[x, y] for x in range(w) for y in (0, 1, h - 2, h - 1)] + [px[x, y] for y in range(h) for x in (0, 1, w - 2, w - 1)]
    bg = statistics.median(ring)
    thr = max(8, 4 * statistics.median(abs(v - bg) for v in ring))
    mask = g.point(lambda v: 255 if abs(v - bg) > thr else 0).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    box = mask.getbbox()
    if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.02 * w * h:
        return None
    return (max(0, (box[0] + e - 2) * k), max(0, (box[1] + e - 2) * k),
            min(im.width, (box[2] + e + 2) * k), min(im.height, (box[3] + e + 2) * k))


def edit_scan(sid, action, box=None):
    p = SCANS / f"{sid}.png"
    if action == "reset":
        shutil.copy(SCANS / f"{sid}.orig.png", p)
        thumb(sid)
        return
    im = Image.open(p)
    if action == "left":
        im = im.rotate(90, expand=True)
    elif action == "right":
        im = im.rotate(-90, expand=True)
    elif action == "autocrop":
        box = find_item(im)
        if box:
            im = im.crop(box)
    elif action == "cropbox":            # box = [left, top, right, bottom] as fractions of the page
        x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
        if x1 - x0 > 0.02 and y1 - y0 > 0.02:
            im = im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height)))
    elif action == "enhance":
        base = im.convert("RGB") if im.mode not in ("L", "1") else im.convert("L")
        im = ImageOps.autocontrast(base, cutoff=1).filter(ImageFilter.UnsharpMask(2, 80, 3))
    elif action == "document":
        g = ImageOps.autocontrast(im.convert("L"), cutoff=2)
        im = g.point(lambda v: 255 if v > 200 else v)  # whiten paper background
    elif action == "straighten":
        code, out = run([TESSERACT, str(p), "-", "--psm", "0"], timeout=120)
        m = re.search(r"Rotate:\s*(\d+)", out)
        if m and int(m.group(1)):
            im = im.rotate(-int(m.group(1)), expand=True)
    im.save(p)
    thumb(sid)


def unique(path):
    n = 2
    while path.exists():
        path = path.with_name(f"{path.stem.rsplit(' #', 1)[0]} #{n}{path.suffix}")
        n += 1
    return path


def save_scans(o):
    ids = [s for s in o.get("ids", []) if re.fullmatch(r"[\w-]+", s) and (SCANS / f"{s}.png").exists()]
    if not ids:
        return 1, "Select at least one scan."
    name = re.sub(r"[^\w\- ]", "", o.get("name") or "").strip() or "Scan"
    stamp = time.strftime("%Y-%m-%d %H.%M.%S")
    fmt = o.get("format", "pdf")
    files = [SCANS / f"{s}.png" for s in ids]
    if fmt in ("jpg", "png"):
        saved = []
        for i, f in enumerate(files, 1):
            dst = unique(OUT / f"{name} {stamp}{'' if len(files) == 1 else f' ({i})'}.{fmt}")
            im = Image.open(f)
            if fmt == "jpg":
                im.convert("RGB").save(dst, quality=92, dpi=im.info.get("dpi", (300, 300)))
            else:
                im.save(dst)
            saved.append(dst)
        run(["/usr/bin/open", "-R", str(saved[0])])
        return 0, f"Saved {len(saved)} file(s) in Documents/Scans"
    dst = unique(OUT / f"{name} {stamp}.pdf")
    if fmt == "searchable":
        lst = WORK / "ocr-list.txt"
        lst.write_text("\n".join(str(f) for f in files) + "\n")
        base = WORK / "ocr-out"
        code, out = run([TESSERACT, str(lst), str(base), "pdf"], timeout=1800)
        if code != 0:
            return 1, "Text recognition failed: " + out[-300:]
        shutil.move(str(base) + ".pdf", dst)
    else:
        imgs = [Image.open(f).convert("RGB") for f in files]
        dpi = Image.open(files[0]).info.get("dpi", (300, 300))
        imgs[0].save(dst, save_all=True, append_images=imgs[1:], resolution=float(dpi[0]))
    pw = o.get("password") or ""
    if pw:
        locked = dst.with_suffix(".locked.pdf")
        code, out = run([QPDF, "--encrypt", pw, pw, "256", "--", str(dst), str(locked)])
        if code not in (0, 3):
            return 1, "Password step failed: " + out[-300:]
        locked.replace(dst)
    run(["/usr/bin/open", "-R", str(dst)])
    return 0, f"Saved {dst.name} in Documents/Scans"


def list_scans():
    return [p.name[:-4] for p in sorted(SCANS.glob("*.png")) if p.name.count(".") == 1]


# ---------------------------------------------------------------- web server
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._ok_host():
            return self._send(403, {"error": "forbidden"})
        u = urllib.parse.urlparse(self.path)
        if u.path == "/":
            return self._send(200, (HOME / "index.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/ping":
            return self._send(200, {"ok": True})
        if u.path == "/api/status":
            return self._send(200, status())
        if u.path == "/api/scans":
            return self._send(200, list_scans())
        m = re.fullmatch(r"/scan/([\w-]+)\.png", u.path)
        if m and (SCANS / f"{m.group(1)}.png").exists():
            return self._send(200, (SCANS / f"{m.group(1)}.png").read_bytes(), "image/png")
        m = re.fullmatch(r"/scan/([\w-]+)\.thumb\.jpg", u.path)
        if m and (SCANS / f"{m.group(1)}.thumb.jpg").exists():
            return self._send(200, (SCANS / f"{m.group(1)}.thumb.jpg").read_bytes(), "image/jpeg")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        # The custom header blocks other web pages from sending commands here.
        if not self._ok_host() or self.headers.get("X-Hub") != "1":
            return self._send(403, {"error": "forbidden"})
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            if u.path == "/api/upload":
                fname = re.sub(r"[^\w.\- ]", "_", urllib.parse.unquote(self.headers.get("X-Filename", "file")))
                return self._send(200, {"ok": True, **upload(raw, fname)})
            body = json.loads(raw or b"{}")
            if u.path in ("/api/print", "/api/preview"):
                files = [upload_path(t) for t in body.get("tokens", [])]
                if not files or None in files:
                    return self._send(400, {"ok": False, "msg": "File not found. Add it again."})
                opts = body.get("opts", {})
                if u.path == "/api/preview":
                    n, sheets = compose(files, opts, PREVIEW_DPI, only=int(body.get("sheet") or 0))
                    buf = io.BytesIO()
                    sheets[0].save(buf, "JPEG", quality=85)
                    return self._send(200, {"ok": True, "sheets": n,
                                            "img": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()})
                name = files[0].name.split("-", 1)[1]
                opts["title"] = name + (f" and {len(files) - 1} more" if len(files) > 1 else "")
                f, opts = printable(files, opts)
                code, out = print_file(f, opts)
                m = re.search(r"request id is (\S+)", out)
                if m and f.suffix.lower() == ".pdf":
                    n = len(page_list(opts.get("pages"), pdf_pages(f)))
                    nup = int(opts.get("nup") or 1)
                    n = math.ceil(n / (nup if nup in GRID else 1))
                    if opts.get("sides") in ("odd", "even"):
                        n = (n + (opts["sides"] == "odd")) // 2
                    JOB_PAGES[m.group(1)] = n
                return self._send(200, {"ok": code == 0, "job": m.group(1) if m else None,
                                        "msg": None if code == 0 else out})
            if u.path == "/api/job":
                job = body.get("job", "")
                if not re.fullmatch(r"[\w-]+", job):
                    return self._send(400, {"ok": False})
                return self._send(200, {"ok": True, "state": job_state(job)})
            if u.path in ("/api/maint", "/api/scan") and not connected():
                return self._send(200, {"ok": False, "msg": "The printer is off or not connected. Switch it on, check the USB cable and try again."})
            if u.path == "/api/maint":
                if body.get("name") not in MAINT and body.get("name") != "testpage":
                    return self._send(400, {"ok": False, "msg": "unknown command"})
                code, out = maintenance(body["name"])
                return self._send(200, {"ok": code == 0, "msg": out})
            if u.path == "/api/resume":
                run([CUPSENABLE, PRINTER])
                return self._send(200, {"ok": True, "msg": "Printer resumed"})
            if u.path == "/api/cancel":
                code, out = run([CANCEL, "-a", PRINTER])
                return self._send(200, {"ok": code == 0, "msg": out or "All jobs cancelled"})
            if u.path == "/api/scan":
                code, out = scan(body)
                return self._send(200, {"ok": code == 0, "id": out if code == 0 else None, "msg": out})
            if u.path == "/api/edit":
                sid = body.get("id", "")
                if not re.fullmatch(r"[\w-]+", sid):
                    return self._send(400, {"ok": False})
                if body.get("action") == "delete":
                    for p in SCANS.glob(f"{sid}.*"):
                        p.unlink()
                elif body.get("action") == "detect":
                    im = Image.open(SCANS / f"{sid}.png")
                    b = find_item(im)
                    return self._send(200, {"ok": True, "box": [b[0] / im.width, b[1] / im.height, b[2] / im.width, b[3] / im.height] if b else None})
                else:
                    edit_scan(sid, body.get("action"), body.get("box"))
                return self._send(200, {"ok": True})
            if u.path == "/api/save":
                code, out = save_scans(body)
                return self._send(200, {"ok": code == 0, "msg": out})
            if u.path == "/api/printscans":
                ids = [s for s in body.get("ids", []) if re.fullmatch(r"[\w-]+", s)]
                msgs = []
                for s in ids:
                    code, out = print_file(SCANS / f"{s}.png", body.get("opts", {}))
                    msgs.append(out)
                return self._send(200, {"ok": True, "msg": "\n".join(msgs)})
        except Exception as e:  # show the error on the page instead of crashing
            return self._send(500, {"ok": False, "msg": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
