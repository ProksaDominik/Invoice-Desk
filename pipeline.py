"""Reading invoices (PDF text layer or OCR), Gemma 4 field extraction and validation checks.

The one entry point for other code is extract(path, company): it reads a file and returns the fields, notes about
what the code changed, warnings for the person who reviews it, and a confidence level per field. It does not store
anything; storage is the caller's job (store.py in the desktop app).
"""
import base64, contextlib, difflib, importlib.util, io, json, os, re, threading, time, unicodedata
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")  # skip ~25s network check at startup

import httpx
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps

import company as C
import extractors as X
import lookups as L
from extractors import IBAN_LENGTHS, dic_valid, find_ibans, ico_valid, iban_valid, squash  # noqa: F401 (used by others)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.environ.get("INVOICE_DESK_MODEL", "gemma4:e4b-it-qat")  # fits next to PaddleOCR in 8 GB VRAM
VISION = os.environ.get("INVOICE_DESK_VISION", "0") == "1"  # also show Gemma the page images (measure before enabling)
PDF_ZOOM = 3.0  # scanned PDF pages are OCR'd at 216 DPI (tested: more accurate than 144, 300 DPI gains nothing)
PREVIEW_ZOOM = 2.5  # page images in the review screen (180 DPI)
VISION_SIDE = 1600  # longest side of page images sent to Gemma
PDFIUM_LOCK = threading.RLock()  # pdfium is not thread-safe; the worker and the viewer share it

# "we": the company whose invoices these are (companies/<name>.json). Only the partner's details are extracted.
COMPANY = C.load()
OUR_COMPANY = COMPANY.name

# every field the app keeps, in order. "hint" is what Gemma is asked for; fields without one are filled by code or by hand.
# Hints may use {company} and {stamp_rule}, filled in from the company profile.
# label is English, sk Slovak (export/sk_export: column names in the Excel sheet if they differ).
# hidden fields are still read (dashboard, duplicate and sum checks) but not shown in the review form
FIELDS = [
    {"key": "direction", "label": "Direction", "sk": "Smer", "group": "Invoice", "type": "enum",
     "options": ["incoming", "outgoing"]},
    {"key": "invoice_number", "label": "Invoice number", "sk": "Číslo faktúry", "group": "Invoice", "required": True,
     "hint": "the supplier's invoice number (číslo faktúry / daňového dokladu){stamp_rule}"},
    {"key": "partner_name", "label": "Supplier", "sk": "Dodávateľ", "group": "Invoice", "required": True,
     "hint": "name of the other party, not {company}"},  # the customer on outgoing invoices
    # domestic or foreign partner: decides the sheet (došlé tuzemské / zahraničné); from the partner's country
    {"key": "origin", "label": "Domestic / foreign", "sk": "Tuzemská / zahraničná", "group": "Invoice", "type": "enum",
     "options": ["domestic", "foreign"]},
    {"key": "order_number", "label": "Job number", "sk": "Číslo zákazky", "group": "Invoice",
     "hint": "job number the invoice belongs to (číslo zákazky, zákazka, Auftrag), if one is printed; not the "
             "purchase order number (objednávka) and not the invoice number; empty if none"},
    {"key": "supply_date", "label": "Taxable supply date", "sk": "Zdaniteľné plnenie", "group": "Dates",
     "type": "date", "required": True,
     "hint": "date of taxable supply: dátum uskutočnenia zdaniteľného plnenia, DUZP, dátum vzniku daňovej "
             "povinnosti (also abbreviated, e.g. 'Dátum vz. daň. pov.'); if only a delivery date is printed, that date"},
    {"key": "delivery_date", "label": "Delivery date", "sk": "Dátum dodania", "group": "Dates", "type": "date",
     "hint": "delivery date (dátum dodania tovaru / služby); if only the taxable supply date is printed, that date"},
    {"key": "due_date", "label": "Due date", "sk": "Splatnosť", "group": "Dates", "type": "date",
     "hint": "due date (dátum splatnosti)"},
    {"key": "payment_date", "label": "Payment date", "sk": "Dátum úhrady", "group": "Dates", "type": "date",
     "manual": True},  # typed by hand when the invoice is paid, never read from the document
    {"key": "total_without_vat", "label": "Amount without VAT", "sk": "Suma bez DPH", "group": "Amounts",
     "type": "number", "required": True, "export": "Amount without VAT €", "sk_export": "Suma bez DPH v €",
     "hint": "total without VAT (základ DPH); same as the total when the invoice has no VAT"},
    {"key": "vat_amount", "label": "VAT", "sk": "DPH", "group": "Amounts", "type": "number",
     "export": "VAT €", "sk_export": "DPH v €",
     "hint": "total VAT amount in money (DPH), not the VAT rate %; 0 when the invoice has no VAT"},
    {"key": "total_amount", "label": "Amount with VAT", "sk": "Suma s DPH", "group": "Amounts", "type": "number",
     "required": True, "export": "Amount with VAT €", "sk_export": "Suma s DPH v €",
     "hint": "total amount with VAT (suma s DPH, celkom s DPH); if an advance payment (záloha) is deducted, "
             "the total before that deduction, not the remaining amount to pay"},
    # read in the background

    {"key": "doc_type", "label": "Document type", "sk": "Typ dokladu", "hidden": True, "type": "enum",
     "options": ["invoice", "credit_note", "advance_invoice", "proforma", "receipt", "other"]},
    {"key": "partner_ico", "label": "Partner IČO", "sk": "IČO partnera", "hidden": True,
     "hint": "other party's IČO (company ID, usually 8 digits)"},
    {"key": "partner_dic", "label": "Partner DIČ", "sk": "DIČ partnera", "hidden": True,
     "hint": "other party's DIČ (tax ID)"},
    {"key": "partner_ic_dph", "label": "Partner IČ DPH", "sk": "IČ DPH partnera", "hidden": True,
     "hint": "other party's IČ DPH (VAT ID, e.g. SK2020231873)"},
    {"key": "partner_iban", "label": "Partner IBAN", "sk": "IBAN partnera", "hidden": True},  # pattern + checksum
    {"key": "partner_country", "label": "Partner country", "sk": "Krajina partnera", "hidden": True,
     "hint": "country of the other party as a 2-letter ISO code (SK, CZ, PL, DE, AT, HU...), from its address"},
    {"key": "variable_symbol", "label": "Variable symbol", "sk": "Variabilný symbol", "hidden": True,
     "hint": "variabilný symbol"},
    {"key": "issue_date", "label": "Issue date", "sk": "Dátum vystavenia", "type": "date", "hidden": True,
     "hint": "date of issue (dátum vystavenia)"},
    {"key": "currency", "label": "Currency", "sk": "Mena", "hidden": True, "hint": "currency code, e.g. EUR or CZK"},
    # filled when an invoice in a foreign currency is converted to the company's home currency (ECB rate)
    {"key": "fx_rate", "label": "Exchange rate", "sk": "Kurz", "hidden": True, "type": "rate"},
    {"key": "home_total_without_vat", "label": "Without VAT (home currency)", "sk": "Bez DPH (domáca mena)",
     "hidden": True, "type": "number"},
    {"key": "home_vat_amount", "label": "VAT (home currency)", "sk": "DPH (domáca mena)", "hidden": True, "type": "number"},
    {"key": "home_total_amount", "label": "With VAT (home currency)", "sk": "S DPH (domáca mena)", "hidden": True,
     "type": "number"},
]
FIELD = {f["key"]: f for f in FIELDS}
AMOUNT_KEYS = ("total_without_vat", "vat_amount", "total_amount")
# extra keys kept in an invoice's fields next to FIELDS: what the checks compare against (not shown, not exported)
#   vat_lines: [{rate, base, vat}] VAT recapitulation   _register: {ico, name, names}   _vies: {id, valid, name}
#   _known_ibans: IBANs of this partner on invoices approved before
# columns of the Excel sheet "tuzemské dodávateľské faktúry" (a company profile can set its own)
EXPORT_COLUMNS = COMPANY.export_columns or ["invoice_number", "total_without_vat", "vat_amount", "total_amount",
                                            "supply_date", "due_date", "partner_name", "delivery_date", "payment_date"]
# warnings shown even though their field is not in the form: they ask for an action, not an edit
SHOWN_ALWAYS = {"iban_changed", "not_tax_document", "vat_id_invalid", "several_invoices", "ico_not_found",
                "ico_checksum", "dic_checksum", "iban_checksum"}  # a bad ID would go into the VAT ledger
# without VAT + VAT must give with VAT to the cent; more only when the invoice rounds its total (cash, CZK)
ROUNDED = re.compile(r"zaokr[úu]hl|zaokrouhl|hal[ée][řr]ov[ée]\s+vyrovn|rounding|rundung", re.I)
CENT = 0.011

def sum_tolerance(text):
    return 0.5 if text and ROUNDED.search(text) else CENT
# VAT rates in % by country, from a date (supply date decides)
VAT_RATES = {"SK": [("2000-01-01", {0, 10, 20}), ("2025-01-01", {0, 5, 19, 23})],
             "CZ": [("2000-01-01", {0, 10, 15, 21}), ("2024-01-01", {0, 12, 21})]}

_ocr = None

def get_ocr():
    # loaded on first use: digital PDFs never need it
    global _ocr
    if _ocr is None:
        with torch_hidden():
            _ocr = load_paddleocr()
    return _ocr

@contextlib.contextmanager
def torch_hidden():
    """paddleocr -> paddlex -> modelscope imports PyTorch whenever it is installed (only to set up its logging).
    PyTorch and Paddle ship different CUDA builds of cublas64_12.dll that cannot both load in one process
    (WinError 127 on Windows), so while OCR starts, the check "is torch installed?" answers no.
    The real fix is an environment without PyTorch (see requirements.txt); this keeps a shared Python working."""
    real = importlib.util.find_spec
    importlib.util.find_spec = lambda name, package=None: None if name.split(".")[0] == "torch" else real(name, package)
    try:
        yield
    finally:
        importlib.util.find_spec = real

def load_paddleocr():
    from paddleocr import PaddleOCR
    return PaddleOCR(
        lang="sk",  # latin model, handles Slovak/Czech diacritics
        use_doc_orientation_classify=False,  # sideways pages are retried in other orientations instead (ocr_page)
        use_doc_unwarping=False,
        use_textline_orientation=False,
        text_det_limit_type="max",
        text_det_limit_side_len=2560,  # downscale big phone photos; lower = faster, higher = catches smaller text
    )

def warm_up():
    # load Gemma first so it gets the GPU memory, then the OCR models
    try:
        httpx.post(OLLAMA_URL + "/api/generate", json={"model": LLM_MODEL, "keep_alive": "30m"}, timeout=120)
    except httpx.HTTPError:
        pass
    get_ocr()

def ollama_status():
    try:
        models = httpx.get(OLLAMA_URL + "/api/tags", timeout=2).json().get("models", [])
        return {"ollama": True, "model": any(m.get("name") == LLM_MODEL for m in models)}
    except (httpx.HTTPError, ValueError):
        return {"ollama": False, "model": False}

# ---------- reading ----------

def join_row(items, h):
    # glue touching pieces (PDF text layer splits words at accented letters), wide gaps become column breaks
    out, prev_x2 = "", None
    for x1, x2, text in sorted(items):
        if prev_x2 is not None:
            gap = x1 - prev_x2
            if gap > 0.8 * h:
                out = out.rstrip() + "   "
            elif gap > 0.15 * h and not out.endswith(" ") and not text.startswith(" "):
                out += " "
        out += text
        prev_x2 = x2
    return out.strip()

def layout(boxes, texts):
    # group boxes into rows by vertical position, each row read left to right; returns text + box indices per row
    rows = []
    for i in sorted(range(len(boxes)), key=lambda i: boxes[i][1] + boxes[i][3]):
        x1, y1, x2, y2 = boxes[i]
        cy = (y1 + y2) / 2
        if rows and abs(cy - rows[-1]["cy"]) < (y2 - y1) / 2:
            rows[-1]["ids"].append(i)
            rows[-1]["h"] = max(rows[-1]["h"], y2 - y1)
        else:
            rows.append({"cy": cy, "h": y2 - y1, "ids": [i]})
    lines, order = [], []
    for r in rows:
        ids = sorted(r["ids"], key=lambda i: boxes[i][0])
        lines.append(join_row([(boxes[i][0], boxes[i][2], texts[i]) for i in ids], r["h"]))
        order.append(ids)
    return "\n".join(lines), order

def text_layer_runs(page):
    # digital PDFs already contain exact text: walk its characters and cut them into runs wherever the text jumps
    tp = page.get_textpage()
    h = page.get_height()
    runs = []  # [left, bottom, right, top, text]
    for i in range(tp.count_chars()):
        c = tp.get_text_range(i, 1)
        if c in "\r\n":
            runs.append(None)
            continue
        l, b, r, t = tp.get_charbox(i, loose=True)  # loose = full font height, so "." lines up with letters
        cur = runs[-1] if runs else None
        if c.isspace() or r - l <= 0:  # spaces carry no reliable box
            if cur:
                cur[4] += c
            continue
        if cur and abs((b + t) - (cur[1] + cur[3])) < (t - b) and -0.5 < l - cur[2] < 3 * (t - b):
            cur[0], cur[1], cur[2], cur[3] = min(cur[0], l), min(cur[1], b), max(cur[2], r), max(cur[3], t)
            cur[4] += c
        else:
            runs.append([l, b, r, t, c])
    tp.close()
    runs = [r for r in runs if r and r[4].strip()]
    return [(l, h - t, r, h - b) for l, b, r, t, _ in runs], [r[4] for r in runs]  # flip to top-down

def load_image(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")  # phone photos carry their rotation in EXIF

def to_bgr(pil):
    return np.ascontiguousarray(np.array(pil.convert("RGB"))[:, :, ::-1])  # Paddle expects OpenCV's BGR order

def ocr_runs(img):
    res = list(get_ocr().predict(img))[0]
    return res["rec_boxes"].tolist(), list(res["rec_texts"]), list(res["rec_scores"])

def ocr_quality(boxes, texts, scores):
    """confident characters in horizontal lines. PaddleOCR turns tall text pieces by itself, so a sideways page
    can still give readable words, but in vertical boxes that the row-by-row layout cannot put in order."""
    return sum(len(t.strip()) * s for (x1, y1, x2, y2), t, s in zip(boxes, texts, scores) if x2 - x1 >= y2 - y1)

def ocr_page(img):
    """OCR one page image. A page that reads badly (scanned sideways or upside down) is read again turned by 90°, 180°
    and 270°, and the best reading wins. Returns (boxes, texts, turns): boxes are in the turned image, the one the
    text is read in; turns = how many times it was turned by 90° counter-clockwise (np.rot90)."""
    boxes, texts, scores = ocr_runs(img)
    chars = sum(len(t.strip()) for t in texts)
    if chars >= 80 and ocr_quality(boxes, texts, scores) >= 0.85 * chars:
        return boxes, texts, 0
    best = (ocr_quality(boxes, texts, scores), boxes, texts, 0)
    for k in (1, 2, 3):
        b, t, s = ocr_runs(np.ascontiguousarray(np.rot90(img, k)))
        q = ocr_quality(b, t, s)
        if q > best[0] * 1.15:  # clearly better, not just noise
            best = (q, b, t, k)
    return best[1], best[2], best[3]

def unturn(box, k, w, h):
    """a box in an image turned k times by 90° (w x h) -> the same box in the original image"""
    x1, y1, x2, y2 = box
    if k == 0:
        return box
    pts = [(x1, y1), (x2, y2)]
    if k == 1:
        pts = [(h - y, x) for x, y in pts]
    elif k == 2:
        pts = [(w - x, h - y) for x, y in pts]
    else:
        pts = [(y, w - x) for x, y in pts]
    (a, b), (c, d) = pts
    return min(a, c), min(b, d), max(a, c), max(b, d)

def is_pdf(path):
    return str(path).lower().endswith(".pdf")

def count_pages(path):
    if not is_pdf(path):
        return 1
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(str(path))
        n = len(pdf)
        pdf.close()
    return n

def render_page(page, scale):
    """Render to a PIL image that owns its pixels. Must run under PDFIUM_LOCK: the bitmap is freed here, not later by
    the garbage collector in some other thread (that crashed pdfium with an access violation)."""
    bitmap = page.render(scale=scale)
    try:
        return bitmap.to_pil().convert("RGB").copy()
    finally:
        bitmap.close()

def render_preview(path, n, zoom=PREVIEW_ZOOM, max_side=2400):
    """Page n as a PIL image for the viewer (or for Gemma, smaller)."""
    if not is_pdf(path):
        img = load_image(path)
        img.thumbnail((max_side, max_side))
        return img
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = pdf[n]
            zoom = min(zoom, max_side / max(page.get_size()))
            img = render_page(page, zoom)
            page.close()
        finally:
            pdf.close()
    return img

def read_document(path):
    """Returns {text, source, pages, items, turned}; items are [page, x1, y1, x2, y2, text, row] in 0..1 page
    coordinates of the page as it is shown; turned lists pages that were read rotated: [[page, degrees]]."""
    path = str(path)
    pages = []  # (source, boxes, texts, width, height, turns)
    if is_pdf(path):
        with PDFIUM_LOCK:
            pdf = pdfium.PdfDocument(path)
            n = len(pdf)
        try:
            for p in range(n):
                img = None
                with PDFIUM_LOCK:  # only hold the lock for pdfium calls, not during OCR
                    page = pdf[p]
                    w, h = page.get_size()
                    boxes, texts = text_layer_runs(page)
                    if len("".join(texts).strip()) <= 50:  # scanned page, no usable text layer
                        img = to_bgr(render_page(page, PDF_ZOOM))
                    page.close()
                if img is None:
                    pages.append(("PDF text", boxes, texts, w, h, 0))
                else:
                    boxes, texts, k = ocr_page(img)
                    pages.append(("OCR", boxes, texts, img.shape[1], img.shape[0], k))
        finally:
            with PDFIUM_LOCK:
                pdf.close()
    else:
        img = to_bgr(load_image(path))
        boxes, texts, k = ocr_page(img)
        pages.append(("OCR", boxes, texts, img.shape[1], img.shape[0], k))

    page_texts, items, turned = [], [], []
    for p, (_, boxes, texts, w, h, k) in enumerate(pages):
        tw, th = (h, w) if k % 2 else (w, h)  # size of the turned image the boxes are in
        text, rows = layout(boxes, texts)
        page_texts.append(text)
        if k:
            turned.append([p, 90 * k])
        for r, ids in enumerate(rows):
            for i in ids:
                x1, y1, x2, y2 = unturn(boxes[i], k, tw, th)
                items.append([p, round(x1 / w, 5), round(y1 / h, 5), round(x2 / w, 5), round(y2 / h, 5),
                              texts[i].strip(), r])
    sources = {s for s, *_ in pages}
    return {
        "text": PAGE_BREAK.join(page_texts),
        "source": "PDF text + OCR" if len(sources) > 1 else sources.pop(),
        "pages": len(pages),
        "items": items,
        "turned": turned,
    }

def page_images(path, n_pages, limit=2):
    """The first pages as base64 JPEG for Gemma's vision input."""
    out = []
    for n in range(min(n_pages, limit)):
        img = render_preview(path, n, zoom=VISION_SIDE / 600, max_side=VISION_SIDE)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        out.append(base64.b64encode(buf.getvalue()).decode())
    return out

# ---------- dates written with month names ----------

# month names without accents (Czech, Slovak, English, with their usual case endings) and abbreviations;
# only these exact words count, so ordinary words like "zariadenie" or "projekt" are never read as months
MONTH_NAMES = {
    1: "leden ledna lednu januar januara january led jan", 2: "unor unora unoru februar februara february uno feb",
    3: "brezen brezna breznu marec marca march bre mar", 4: "duben dubna dubnu april aprila dub apr",
    5: "kveten kvetna kvetnu maj maja may kve kv", 6: "cerven cervna cervnu jun juna june cer cvn",
    7: "cervenec cervence cervenci jul jula july cvc cec", 8: "srpen srpna srpnu august augusta srp aug",
    9: "zari september septembra zar sep sept", 10: "rijen rijna rijnu oktober oktobra october rij okt oct",
    11: "listopad listopadu november novembra lis nov", 12: "prosinec prosince prosinci december decembra pro dec",
}
MONTH_WORDS = {w: n for n, words in MONTH_NAMES.items() for w in words.split()}
DATE_WORDS = re.compile(r"\b(\d{1,2})\s*[-./]?\s*([^\W\d_]{2,10})\.?\s*[-./]?\s*((?:19|20)\d{2})\b")

def month_number(word):
    return MONTH_WORDS.get("".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c)))

def numeric_dates(text):
    """13-LIS-2025, 13. listopadu 2025, 13 Nov 2025 -> 13.11.2025, so Gemma and the checks read them reliably."""
    def repl(m):
        n = month_number(m[2])
        return f"{int(m[1]):02d}.{n:02d}.{m[3]}" if n and 1 <= int(m[1]) <= 31 else m[0]
    return DATE_WORDS.sub(repl, text)

# ---------- extraction ----------

PAGE_BREAK = "\n\n--- page break ---\n\n"
AMOUNT_TO_PAY = re.compile(r"(?i)k\s*[uú]hrad[eěa]|celkov[aá]\s+(?:fakturovan[aá]\s+)?suma|suma\s+na\s+[uú]hradu|"
                           r"celkem\s+k\s+[uú]hrad|amount\s+due|total\s+due")
DOC_TYPE_HINT = ("type of document: invoice (faktúra, daňový doklad), credit_note (dobropis, opravný daňový doklad), "
                 "advance_invoice (zálohová faktúra, výzva na platbu), proforma, receipt (pokladničný doklad, eKasa), other")
VAT_LINES_HINT = ("the VAT recapitulation (rekapitulácia DPH): one entry per VAT rate with the rate in %, the base "
                  "without VAT and the VAT amount; an empty list when the invoice has no VAT table")

def invoice_part(text):
    """The invoice itself: its pages up to the first one with the amount to pay. Pages after it are usually
    attachments (lists of work, documents of other companies) whose names, dates and numbers mislead Gemma."""
    pages = text.split(PAGE_BREAK)
    end = next((i for i, p in enumerate(pages) if AMOUNT_TO_PAY.search(p)), len(pages) - 1)
    return PAGE_BREAK.join(pages[:end + 1])

def hint(fd, company):
    stamp = f"; never our registration number {company.stamp_example} that is stamped or handwritten on the invoice" \
        if company.stamp_prefix else ""
    return fd["hint"].format(company=company.name, stamp_rule=stamp)

def strip_stamp(text, company):
    _, ocr = company.stamp_regexes()
    return ocr.sub(" ", text) if ocr else text

def extract_fields(original, company=None, *, model=None, images=None, example=None, short=False):
    """Ask Gemma for the fields. Returns its raw answer (a dict)."""
    company = company or COMPANY
    # without our stamp Gemma cannot take it for the invoice number
    text = strip_stamp(numeric_dates(invoice_part(original)), company)
    limit = 8000 if short else 18000
    if len(text) > limit:  # keep the start (parties, numbers) and the end (totals) of very long invoices
        text = text[:limit // 2] + "\n[...]\n" + text[-limit // 2:]
    asked = {"our_role": f"is {company.name} the supplier (dodávateľ, issued the invoice) or the customer (odberateľ)",
             "doc_type": DOC_TYPE_HINT}
    asked.update({f["key"]: hint(f, company) for f in FIELDS if f.get("hint")})
    asked["vat_lines"] = VAT_LINES_HINT

    def json_type(k):
        if k == "our_role":
            return {"enum": ["supplier", "customer"]}
        if k == "doc_type":
            return {"enum": FIELD["doc_type"]["options"]}
        if k == "vat_lines":
            num = {"type": ["number", "null"]}
            return {"type": "array", "items": {"type": "object", "properties": {"rate": num, "base": num, "vat": num},
                                               "required": ["rate", "base", "vat"]}}
        t = FIELD[k].get("type")
        if t == "date":  # the pattern stops Gemma from garbling a year into e.g. 2206
            return {"type": ["string", "null"], "pattern": r"^20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"}
        return {"type": ["number" if t == "number" else "string", "null"]}

    schema = {"type": "object", "properties": {k: json_type(k) for k in asked}, "required": list(asked)}
    ids = ", ".join(sorted(company.ids))
    system = (
        "You extract data from invoices. Most are Slovak or Czech, some are in other European languages. The text was "
        "read from a PDF or by OCR and is laid out row by row; wide gaps separate columns. Copy values exactly as "
        "printed, use null when a field is missing, never guess. Amounts are plain numbers (1 343,07 -> 1343.07); "
        "invoices write the decimal separator as a comma or a dot (69,60 and 69.60 are both 69.60), and 1098.-€ "
        "means 1098.00. Dates are YYYY-MM-DD. "
        f"Our company {company.name} is on every invoice, as supplier or as customer. Its IDs are {ids}: these "
        f"numbers are never the partner's. The partner is the other party: every partner_* value must belong to the "
        f"partner, never to {company.name}. "
        "A private person usually has no IČO or DIČ: use null, do not take a postal code or another number."
    )
    if images:
        system += (" Images of the invoice pages are attached: use them to see the layout (which value belongs to "
                   "which label, which party is which); for the exact digits trust the text.")
    user = "Fields:\n" + "\n".join(f"- {k}: {v}" for k, v in asked.items())
    if example:
        user += ("\n\nThe partner on an earlier invoice that a person checked (the same partner is probably on this one;"
                 " take nothing else from it): " + json.dumps(example, ensure_ascii=False))
    user += "\n\nInvoice:\n" + text
    message = {"role": "user", "content": user}
    if images:
        message["images"] = images
    r = httpx.post(OLLAMA_URL + "/api/chat", timeout=300, json={
        "model": model or LLM_MODEL,
        "messages": [{"role": "system", "content": system}, message],
        "format": schema,
        "stream": False,
        "think": False,
        "keep_alive": "30m",  # keep Gemma loaded between invoices
        # ~3 characters per token: long invoices need a bigger window, or the answer gets cut off at its end
        "options": {"temperature": 0, "num_ctx": 8192 if len(user) < 15000 and not images else 16384,
                    "num_predict": 1800},
    })
    r.raise_for_status()
    try:
        return json.loads(r.json()["message"]["content"])
    except json.JSONDecodeError:
        if short:
            raise
        return extract_fields(original, company, model=model, images=images, example=example, short=True)

def clean_vat_lines(lines):
    out = []
    for ln in lines or []:
        if not isinstance(ln, dict):
            continue
        rate, base, vat = (ln.get(k) for k in ("rate", "base", "vat"))
        if all(isinstance(x, (int, float)) for x in (rate, base, vat)) and (base or vat):
            out.append({"rate": round(float(rate), 2), "base": round(float(base), 2), "vat": round(float(vat), 2)})
    return out

def build_fields(raw, text, company=None, history=()):
    """Gemma's answer -> the app's fields, plus notes about what the code changed."""
    company = company or COMPANY
    ours = company.ids
    direction = "outgoing" if raw.get("our_role", raw.get("tds_role")) == "supplier" else "incoming"
    f = {fd["key"]: None if fd.get("manual") else raw.get(fd["key"]) for fd in FIELDS}
    notes = []
    stamp_exact, _ = company.stamp_regexes()
    if f["invoice_number"] and stamp_exact and stamp_exact.fullmatch(squash(f["invoice_number"])):  # took our stamp
        notes.append({"field": "invoice_number", "code": "invoice_was_df", "args": {"value": f["invoice_number"]}})
        f["invoice_number"] = None
    if is_postcode(f["invoice_number"], text):
        notes.append({"field": "invoice_number", "code": "invoice_was_postcode", "args": {"value": f["invoice_number"]}})
        f["invoice_number"] = None  # "913 21 Trenčianska Turná": a postal code; the VS fills it in below
    f["direction"] = direction
    for k, v in f.items():
        t = FIELD[k].get("type")
        if t == "number" and v is not None:
            f[k] = round(float(v), 2)
        elif t == "date" and v and not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", str(v)):
            f[k] = None  # a garbled date is worse than an empty one: the review screen asks for it
        elif t is None and isinstance(v, str):
            f[k] = v.strip() or None
    f["vat_lines"] = clean_vat_lines(raw.get("vat_lines"))
    notes += decide_doc_type(f, raw.get("doc_type"), text, company)
    # on outgoing invoices the printed IBAN is ours, the partner pays into it
    ibans = [i for i in find_ibans(text) if i not in ours] if direction == "incoming" else []
    f["partner_iban"] = ibans[0] if ibans else None
    if not f["partner_dic"] and re.fullmatch(r"SK\d{10}", f["partner_ic_dph"] or ""):
        f["partner_dic"] = f["partner_ic_dph"][2:]  # Slovak IČ DPH is always SK + DIČ
    for k in ("partner_ico", "partner_dic", "partner_ic_dph"):
        if f[k] and squash(f[k]).upper() in ours:
            notes.append({"field": k, "code": "own_id_removed", "args": {"value": f[k]}})
            f[k] = None
    if len(ibans) > 1:
        notes.append({"field": "partner_iban", "code": "other_ibans", "args": {"ibans": ", ".join(ibans[1:])}})
    notes += fill_from_labels(f, text, company)
    notes += decide_job(f, text, company)
    notes += decide_origin(f, company)
    notes += complete_name(f, text)
    # most invoices print only one of the two dates, and then both mean the same day
    f["supply_date"] = f["supply_date"] or f["delivery_date"]
    f["delivery_date"] = f["delivery_date"] or f["supply_date"]
    if not f["supply_date"] and f["issue_date"] and company.supply_from_issue:  # advance invoices print none
        f["supply_date"] = f["issue_date"]
        notes.append({"field": "supply_date", "code": "supply_from_issue", "args": {}})
    if not f["due_date"] and f["issue_date"] and f["doc_type"] in ("advance_invoice", "proforma"):
        f["due_date"] = f["issue_date"]  # payable at once ("Dátum splatnosti:" left empty)
        notes.append({"field": "due_date", "code": "due_from_issue", "args": {}})
    vs, number = squash(f["variable_symbol"]), squash(f["invoice_number"])
    # Slovak invoices nearly always use it as the invoice number; 'Faktúra 20' is a cut-off read of 'Faktúra 20260393'
    if vs and (not number or (len(number) <= 4 and len(vs) >= 6 and vs.startswith(number))):
        f["invoice_number"] = f["variable_symbol"]
        notes.append({"field": "invoice_number", "code": "invoice_from_vs", "args": {"value": f["variable_symbol"]}})
    notes += repair_amounts(f, text)
    notes += amounts_from_document(f, text, company)
    notes += settle_amounts(f, text)
    if not isinstance(f["vat_amount"], (int, float)) and f["vat_lines"]:
        f["vat_amount"] = round(sum(ln["vat"] for ln in f["vat_lines"]), 2)
        notes.append({"field": "vat_amount", "code": "vat_from_lines", "args": {"vat": f["vat_amount"]}})
    notes += credit_note_sign(f, company)
    notes += use_history(f, history)
    return f, notes

def is_postcode(v, text):
    """a 5-digit value printed as a postal code before a town: '913 21 Trenčianska Turná'"""
    # a town follows it, and a town is not a label: "25149   Strana: 1/1" is a job number before the page label;
    # a value right after a label's colon is not an address either
    n = squash(v)
    if not re.fullmatch(r"\d{5}", n):
        return False
    word = r"[A-ZÁČĎÉÍĽĹŇÓÔŔŠŤÚÝŽ][a-záäčďéíľĺňóôŕšťúýž]+"
    for line in text.splitlines():  # the town is on the same row
        for m in re.finditer(rf"(?<!\d){n[:3]} ?{n[3:]}[ \t]+{word}(?: {word})*\b(?![ \t]*:)", line):
            before = line[:m.start()]
            # an address starts a row or a cell, or follows a comma ("Zlatovská 1904, 911 05 Trenčín"); not a label's
            # colon, and not a word in a sentence ("protokolu 26110 Vám fakturujeme")
            if re.search(r"(?:^|\s{2,}|,\s*)$", before) and not re.search(r":\s*$", before):
                return True
    return False

def complete_name(f, text):
    """'Andre Z' read from a logo line while 'Andrej Zavažan' is printed below: a name whose last word is one letter
    (a person's name cut off) is replaced by the one longer name in the text whose words start with its words"""
    name = f.get("partner_name") or ""
    words = name.split()
    if len(words) < 2 or len(C.fold(words[-1])) != 1 or C.core_name(name) != C.fold(name):
        return []
    folded = [C.fold(w) for w in words]
    found = set()
    for cell in (c.strip() for line in text.splitlines() for c in re.split(r"\s{3,}", line)):
        cw = cell.split()
        if len(cw) == len(words) and cell != name and all(
                C.fold(a).startswith(b) and len(a) >= len(b) for a, b in zip(cw, folded)) \
                and len(C.fold(cw[-1])) > 1 and all(re.fullmatch(r"[^\W\d_][\w.\-]*", a) for a in cw):
            found.add(cell)
    if len(found) != 1:
        return []
    f["partner_name"] = found.pop()
    return [{"field": "partner_name", "code": "name_completed", "args": {"old": name, "value": f["partner_name"]}}]

def handwritten_jobs(text, company):
    """job numbers written by hand on the received stamp, 'Z: 26059': OCR reads the 'Z:' as anything (关:26059,
    ¥26058, 2:25159, E: 236-26002, 7.e·273-26002), so a short line that is only a mark and a job number counts"""
    rx = re.compile(r"(?P<pre>.{1,5}?)(?<![0-9A-Za-z])(?P<v>" + company.job_pattern + r")(?P<post>\s?[A-Za-z]{0,5})")
    out = []
    for line in (l.strip() for l in text.splitlines()):
        m = rx.fullmatch(line)
        if not m or len(re.findall(r"\d", m["pre"])) > 1 or X.dates(line) or is_postcode(m["v"], text):
            continue
        if m["v"] not in out:
            out.append(m["v"])
    return out

def decide_job(f, text, company):
    """číslo zákazky: only the company's own job numbers (job_pattern); several printed ones are all kept, the sheet
    then says which part of the invoice goes to which job"""
    notes = []
    def printed(part):
        return [j for j in X.find_job_numbers(strip_stamp(part, company)) if company.is_job(j) and not is_postcode(j, text)]
    # the invoice page first; then its attachments (a work report "Súpis prác" often carries the job number)
    jobs = printed(invoice_part(text)) or printed(text)
    stamped = not jobs and company.job_pattern and handwritten_jobs(text, company)
    if stamped:
        jobs = stamped
        notes.append({"field": "order_number", "code": "job_handwritten", "args": {"value": ", ".join(stamped)}})
    read = squash(f.get("order_number")) or None
    if read and (not company.is_job(read) or is_postcode(read, text)):
        notes.append({"field": "order_number", "code": "job_not_ours", "args": {"value": f["order_number"]}})
        read = None
    if len(jobs) > 1:
        f["order_number"] = ", ".join(jobs)
        notes.append({"field": "order_number", "code": "several_jobs", "args": {"jobs": f["order_number"]}})
    elif jobs and not read:
        f["order_number"] = jobs[0]
        notes.append({"field": "order_number", "code": "filled_from_label", "args": {"value": jobs[0]}})
    else:
        f["order_number"] = read
    return notes

COUNTRY_ALIASES = {"EL": "GR", "UK": "GB"}  # VAT ID prefixes that are not ISO codes

def decide_origin(f, company):
    """domestic or foreign partner. The VAT ID's country code wins; then the country Gemma read from the address; then
    the bank account; without any of them the partner is taken as domestic."""
    vat = squash(f.get("partner_ic_dph")).upper()
    by_vat = COUNTRY_ALIASES.get(vat[:2], vat[:2]) if re.fullmatch(r"[A-Z]{2}[0-9A-Z]{2,13}", vat) else None
    read = str(f.get("partner_country") or "").strip().upper()
    read = COUNTRY_ALIASES.get(read, read) if re.fullmatch(r"[A-Z]{2}", read) else None
    iban = squash(f.get("partner_iban")).upper()[:2] or None
    f["_country_read"] = read
    f["partner_country"] = by_vat or read or iban or company.country.upper()
    f["origin"] = "domestic" if f["partner_country"] == company.country.upper() else "foreign"
    return [{"field": "origin", "code": "origin", "args": {"country": f["partner_country"]}}] \
        if f["origin"] == "foreign" else []

def decide_doc_type(f, llm_type, text, company):
    """The type named in the document's title wins over Gemma's opinion; Gemma's counts when the title says nothing."""
    first_page = strip_stamp(text.split(PAGE_BREAK)[0], company)
    found = X.find_doc_type(first_page)
    f["doc_type"] = found or (llm_type if llm_type in FIELD["doc_type"]["options"] else None) or "invoice"
    return [{"field": "doc_type", "code": "doc_type", "args": {"type": f["doc_type"]}}] if f["doc_type"] != "invoice" else []

def credit_note_sign(f, company):
    if f["doc_type"] != "credit_note" or not company.credit_notes_negative:
        return []
    changed = False
    for k in AMOUNT_KEYS:
        if isinstance(f[k], (int, float)) and f[k] > 0:
            f[k], changed = -f[k], True
    for ln in f["vat_lines"]:
        if ln["base"] > 0 or ln["vat"] > 0:
            ln["base"], ln["vat"], changed = -abs(ln["base"]), -abs(ln["vat"]), True
    return [{"field": "total_amount", "code": "credit_note_negative", "args": {}}] if changed else []

def label_candidates(text, company=None):
    """What the label readers find, per field (see extractors.py)."""
    company = company or COMPANY
    text = strip_stamp(numeric_dates(invoice_part(text)), company)
    out = X.find_ids(text, company.ids)
    out["variable_symbol"] = X.find_variable_symbols(text)
    out["invoice_number"] = [v for v in X.find_invoice_numbers(text) if not company.is_us(v)]
    out["order_number"] = [v for v in X.find_job_numbers(text) if company.is_job(v)]
    out.update(X.find_dates(text))
    out["total_amount"] = X.find_totals(text)
    return out

def id_ok(k, v):
    v = squash(v).upper()
    if k == "partner_ico":
        return ico_valid(v)
    if k in ("partner_dic", "partner_ic_dph") and re.match(r"(SK|CZ)?\d", v):
        return dic_valid(v)
    return True

# shown fields where the one value printed next to its label replaces Gemma's: on the test sets the label reader was
# right every time the two disagreed (7 of 7, 2026-12-09); the note tells the reviewer what was changed
LABEL_WINS = {"issue_date", "due_date", "supply_date", "delivery_date", "invoice_number"}

def fill_from_labels(f, text, company):
    """Fill fields Gemma left empty when exactly one labelled value is printed for them. A hidden field gets the
    labelled value even over Gemma's when the two differ (or Gemma's fails its checksum): nobody sees a warning on
    a hidden field, so it must not keep a value the document contradicts."""
    notes = []
    found = label_candidates(text, company)
    for a, b in (("supply_date", "delivery_date"), ("delivery_date", "supply_date")):
        if not found.get(a) and found.get(b):  # only one of the two dates printed: it is both
            found[a] = found[b]
    for k in ("partner_ico", "partner_dic", "partner_ic_dph", "variable_symbol", "issue_date", "due_date",
              "supply_date", "delivery_date", "invoice_number"):
        values = found.get(k) or []
        if len(values) != 1:
            continue
        if f.get(k) is None:
            f[k] = values[0]
            notes.append({"field": k, "code": "filled_from_label", "args": {"value": values[0]}})
        elif (FIELD[k].get("hidden") or k in LABEL_WINS) and not same_id(f[k], values[0]) and id_ok(k, values[0]):
            notes.append({"field": k, "code": "fixed_from_label", "args": {"old": f[k], "value": values[0]}})
            f[k] = values[0]
    if f.get("partner_ic_dph") and f.get("partner_dic") and re.fullmatch(r"SK\d{10}", squash(f["partner_ic_dph"])) \
            and not same_id(f["partner_ic_dph"][2:], f["partner_dic"]):  # Slovak IČ DPH = SK + DIČ: keep them together
        good = [v for v in (squash(f["partner_ic_dph"])[2:], squash(f["partner_dic"])) if dic_valid(v)]
        if len(good) == 1:
            f["partner_dic"], f["partner_ic_dph"] = good[0], "SK" + good[0]
    return notes

def use_history(f, history):
    """Compare with this partner's invoices approved before: same name in every report, and a changed bank account
    is flagged (a common invoice fraud)."""
    notes = []
    same = [h for h in history or [] if f.get("partner_ico") and h.get("partner_ico") == f["partner_ico"]]
    if not same:
        return notes
    approved = same[0].get("partner_name")
    if approved and f.get("partner_name") != approved:
        if f.get("partner_name") is None or C.core_name(f["partner_name"]) == C.core_name(approved) or \
                difflib.SequenceMatcher(None, C.core_name(f["partner_name"]), C.core_name(approved)).ratio() > 0.8:
            notes.append({"field": "partner_name", "code": "name_from_history",
                          "args": {"old": f.get("partner_name") or "", "new": approved}})
            f["partner_name"] = approved
    f["_known_ibans"] = sorted({h["partner_iban"] for h in same if h.get("partner_iban")})
    return notes

def verify_online(f, company):
    """Registers and VIES, if the company profile allows them. Results are kept in the fields, so the checks can
    compare against them later without asking again."""
    notes = []
    ico = squash(f.get("partner_ico"))
    vat = squash(f.get("partner_ic_dph")).upper()
    country = (vat[:2] if vat[:2] in ("SK", "CZ") else None) or \
        (squash(f.get("partner_iban"))[:2] if squash(f.get("partner_iban"))[:2] in ("SK", "CZ") else None) or \
        ("CZ" if (f.get("currency") or "").upper() == "CZK" else company.country)
    if company.online("registers") and ico_valid(ico):
        reg = L.register(ico, country)
        if reg is not None:
            f["_register"] = {"ico": ico, "name": reg.get("name"), "names": reg.get("names") or []}
            if reg.get("name") and not f.get("partner_name"):
                f["partner_name"] = reg["name"]
                notes.append({"field": "partner_name", "code": "name_from_register", "args": {"name": reg["name"]}})
            if reg.get("dic") and not f.get("partner_ic_dph"):
                f["partner_ic_dph"] = vat = reg["dic"]
                notes.append({"field": "partner_ic_dph", "code": "ic_dph_from_register", "args": {"value": vat}})
        else:
            f["_register"] = {"ico": ico, "name": None, "names": [], "not_found": True}
    if company.online("vies") and re.fullmatch(r"[A-Z]{2}[0-9A-Z]{8,12}", vat or ""):
        v = L.vies(vat)
        if v is not None:
            f["_vies"] = {"id": vat, **v}
    return notes

def convert_currency(f, company):
    """Amounts in the home currency for an invoice in a foreign one (ECB rate of the day before the supply date)."""
    cur = (f.get("currency") or company.home_currency).upper().replace("€", "EUR")
    on = f.get("supply_date") or f.get("issue_date")
    if cur == company.home_currency.upper() or not on or not company.online("exchange_rates"):
        return []
    conv = L.convert(1.0, cur, company.home_currency, on)
    if not conv:
        return []
    _, rate, rate_date = conv
    f["fx_rate"] = rate
    apply_rate(f)
    return [{"field": "total_amount", "code": "converted",
             "args": {"currency": cur, "rate": rate, "date": rate_date, "home": company.home_currency}}]

def apply_rate(f):
    """home_* amounts from the invoice amounts and the exchange rate (again after a person corrects an amount)"""
    rate = f.get("fx_rate")
    for k in AMOUNT_KEYS:
        v = f.get(k)
        f["home_" + k] = round(v / rate, 2) if isinstance(v, (int, float)) and isinstance(rate, (int, float)) and rate else None

def repair_amounts(f, text):
    """If without VAT + VAT != with VAT, try the decimal point in other places (Gemma reads "69.60" as 69600 now
    and then); take the combination that adds up and whose every amount is printed on the document."""
    num = lambda v: isinstance(v, (int, float))
    base, vat, total = (f.get(k) for k in AMOUNT_KEYS)
    tol = sum_tolerance(text)
    printed = squash(text).replace(",", ".")
    on_doc = lambda v: v == 0 or any(a in printed for a in amount_keys(v))
    if num(base) and num(vat) and num(total) and abs(base + vat - total) <= tol:
        # they add up, but none is printed while all of them divided by 10, 100 or 1000 are ("89,60" read as 8960)
        if not any(on_doc(v) for v in (base, vat, total) if v):
            for sc in (100, 10, 1000):
                b, v, t = round(base / sc, 2), round(vat / sc, 2), round(total / sc, 2)
                if on_doc(b) and on_doc(v) and on_doc(t):
                    f["total_without_vat"], f["vat_amount"], f["total_amount"] = b, v, t
                    for line in f.get("vat_lines") or []:  # the VAT lines were read with the same misplaced point
                        if all(num(line.get(k)) and not on_doc(line[k]) and on_doc(round(line[k] / sc, 2))
                               for k in ("base", "vat") if line.get(k)):
                            line.update({k: round(line[k] / sc, 2) for k in ("base", "vat") if num(line.get(k))})
                    return [{"field": "total_amount", "code": "amounts_fixed", "args": {"base": b, "vat": v, "total": t}}]
        return []
    if not (num(base) and num(vat) and num(total)):
        return []
    scales = (1, 10, 100, 1000)
    for sb in scales:
        for sv in scales:
            for st in scales:
                b, v, t = round(base / sb, 2), round(vat / sv, 2), round(total / st, 2)
                if (sb, sv, st) != (1, 1, 1) and abs(b + v - t) <= tol and on_doc(b) and on_doc(v) and on_doc(t):
                    f["total_without_vat"], f["vat_amount"], f["total_amount"] = b, v, t
                    return [{"field": "total_amount", "code": "amounts_fixed", "args": {"base": b, "vat": v, "total": t}}]
    return []

ADVANCE_DEDUCTED = re.compile(r"preddavk|z[áa]loh|uhraden[áa]\s+z[áa]loha|advance\s+payment|anzahlung", re.I)

def printed_amounts(text):
    return {round(abs(a), 2) for line in text.splitlines() for a in X.amounts(line)}

def rate_fits(base, vat, rates):
    return any(abs(base * r / 100 - vat) <= max(CENT, abs(base) * 0.0015) for r in rates)

def amounts_from_document(f, text, company):
    """When without VAT + VAT != with VAT, or the amounts disagree with the VAT recapitulation, take the combination
    the document itself proves, strongest first:
      1. the recapitulation lines add up to the total;
      2. an advance payment is deducted: the total is the one before the deduction (what the hint asks for);
      3. exactly one pair of printed amounts has base x rate = VAT and base + VAT = the printed total."""
    num = lambda v: isinstance(v, (int, float))
    base, vat, total = (f.get(k) for k in AMOUNT_KEYS)
    tol = sum_tolerance(text)
    lines = f.get("vat_lines") or []
    lb, lv = round(sum(ln["base"] for ln in lines), 2), round(sum(ln["vat"] for ln in lines), 2)
    consistent = num(base) and num(vat) and num(total) and abs(base + vat - total) <= tol
    agrees = not lines or (num(base) and num(vat) and abs(lb - base) <= CENT and abs(lv - vat) <= CENT)
    printed = printed_amounts(text)
    on_doc = lambda v: abs(v) < 0.005 or round(abs(v), 2) in printed
    country, on = partner_country(f, company) or company.country, f.get("supply_date") or f.get("issue_date")
    rates = {r for r in ((allowed_rates(country, on) if on else None) or {5, 10, 12, 15, 19, 20, 21, 23}) if r}

    def take(b, v, t, how):
        old = {k: f.get(k) for k in AMOUNT_KEYS}
        f["total_without_vat"], f["vat_amount"], f["total_amount"] = round(b, 2), round(v, 2), round(t, 2)
        return [{"field": "total_amount", "code": "amounts_from_document",
                 "args": {"how": how, **{"old_" + k: old[k] for k in AMOUNT_KEYS}}}]

    # a final invoice that deducts an advance: the amounts read can be the rest to pay, which adds up just as well.
    # A labelled total larger by exactly a printed amount (the advance) is the invoice's own total.
    if num(total) and total > 0 and ADVANCE_DEDUCTED.search(text):
        bigger = {t for t in X.find_totals(text) if t > total + tol and round(t - total, 2) in printed}
        if len(bigger) == 1:
            t = bigger.pop()
            if not vat and (base is None or abs(base - total) <= tol):  # no VAT (reverse charge): base = total
                return take(t, 0.0, t, "before_advance")
            pairs = {(a, round(t - a, 2)) for a in printed if 0 < a < t and round(t - a, 2) in printed
                     and rate_fits(a, round(t - a, 2), rates)}
            if len(pairs) == 1:
                (a, w), = pairs
                return take(a, w, t, "before_advance")
    if consistent and agrees:
        return []

    # the table is proof when each of its amounts is printed (its sums often are not: 146,15 + 2,55 = 148,70)
    lines_printed = bool(lines) and all(on_doc(ln["base"]) and on_doc(ln["vat"]) for ln in lines)
    if lines_printed and num(total) and abs(lb + lv - total) <= tol:
        return take(lb, lv, total, "vat_lines")
    b, v = (lb, lv) if lines_printed else (base, vat)
    if num(b) and num(v) and num(total) and abs(total) < abs(b + v) - tol and ADVANCE_DEDUCTED.search(text) \
            and on_doc(b + v):
        return take(b, v, b + v, "before_advance")
    if num(base) and num(total) and on_doc(total) and not consistent:
        # the base and the total agree through exactly one VAT rate: the VAT is the difference
        w = round(total - base, 2)
        fits = [r for r in rates if abs(base * r / 100 - w) <= max(CENT, abs(base) * 0.0015)]
        if len(fits) == 1 and abs(w) > 0:
            if lines:
                f["vat_lines"] = [{"rate": float(fits[0]), "base": round(base, 2), "vat": w}]
            return take(base, w, total, "rate")
    if num(total) and on_doc(total) and not (consistent and num(base) and (vat == 0 or rate_fits(base, vat, rates))):
        t = round(abs(total), 2)
        pairs = {(a, round(t - a, 2)) for a in printed if 0 < a < t and round(t - a, 2) in printed
                 and rate_fits(a, round(t - a, 2), rates)}
        if len(pairs) == 1:
            (a, w), = pairs
            sign = -1 if total < 0 else 1
            # the table Gemma read contradicted these amounts: replace it with the one line that was found
            r = min(rates, key=lambda r: abs(a * r / 100 - w))
            f["vat_lines"] = [{"rate": float(r), "base": round(sign * a, 2), "vat": round(sign * w, 2)}]
            return take(sign * a, sign * w, total, "rate")
    return []

# invoices without VAT: supplier is not a VAT payer, or reverse charge / exempt supply
NO_VAT = re.compile(r"nie\s+(?:sme|som|je)\s+plat[ci]|neplat[ci]te[lľ]|nepl[aá]tc|nen[ií]\s+pl[aá]tc|prenesenie\s+da[nň]ovej"
                    r"|p[rř]enesen[ií]\s+da[nň]ov|reverse\s+charge|osloboden[éeá]\s+od\s+dph|osvobozen", re.I)

NOT_VAT_PAYER = re.compile(r"nie\s+(?:som|sme|je)\s+plat[ci]te[lľ]|neplat[ci]te[lľ]\s+dph", re.I)

VAT_RATE_PRINTED = re.compile(r"(?<![\d,.])(?:5|10|12|15|19|20|21|23)\s?%")

def settle_amounts(f, text=None, only_empty=False):
    """VAT is 0 when the amounts with and without VAT are equal; fills the gaps that follow from that.
    only_empty: never overwrite a value (used while editing by hand). Returns notes about what was changed."""
    num = lambda v: isinstance(v, (int, float))
    base, vat, total = (f.get(k) for k in AMOUNT_KEYS)
    notes = []
    if num(base) and num(total) and abs(base - total) < 0.005 and vat != 0 and not (only_empty and vat is not None):
        if num(vat):
            notes.append({"field": "vat_amount", "code": "vat_zeroed", "args": {"vat": vat}})
        f["vat_amount"] = 0.0
    elif vat == 0 and num(total) and base is None:
        f["total_without_vat"] = total
    elif vat == 0 and num(base) and total is None:
        f["total_amount"] = base
    elif not only_empty and vat is None and base is None and num(total) and text and (
            NO_VAT.search(text) or  # or a supplier without IČ DPH (not a VAT payer) and no VAT rate on the invoice
            (f.get("direction") == "incoming" and not f.get("partner_ic_dph") and not VAT_RATE_PRINTED.search(text))):
        f["total_without_vat"], f["vat_amount"] = total, 0.0
        notes.append({"field": "vat_amount", "code": "no_vat_invoice", "args": {}})
    return notes

def clean_value(key, v):
    """Normalise a value typed in the review screen."""
    t = FIELD[key].get("type")
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, str):
        v = v.strip()
    if t == "number":
        if isinstance(v, (int, float)):
            return round(float(v), 2)
        s = re.sub(r"[\s €]|EUR|CZK|Kč", "", v)
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        else:
            s = s.replace(",", ".")
        try:
            return round(float(s), 2)
        except ValueError:
            return v  # kept as typed, the checks flag it
    if t == "date":
        m = re.fullmatch(r"(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})", v)
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else v
    if key == "partner_iban":
        return squash(v).upper()
    if key == "currency":
        return v.upper()
    return v

# ---------- the whole pipeline ----------

def extract(path, company=None, *, history=None, doc=None, model=None, vision=None):
    """Read one invoice file. history(icos) -> fields of this partner's approved invoices, newest first (optional).
    doc: a read_document() result to reuse (the accuracy test caches OCR). Returns
    {fields, notes, warnings, confidence, doc, raw, t_read, t_llm}."""
    company = company or COMPANY
    t0 = time.perf_counter()
    doc = doc or read_document(path)
    t_read = time.perf_counter() - t0
    text = doc["text"]
    icos = label_candidates(text, company)["partner_ico"]
    past = history(icos) if history and icos else []
    example = {k: past[0].get(k) for k in ("partner_name", "partner_ico", "partner_dic", "partner_ic_dph")} if past else None
    use_vision = VISION if vision is None else vision
    images = page_images(path, invoice_part(text).count(PAGE_BREAK) + 1) if use_vision else None
    t1 = time.perf_counter()
    raw = extract_fields(text, company, model=model, images=images, example=example)
    t_llm = time.perf_counter() - t1
    fields, notes = build_fields(raw, text, company, past)
    notes += verify_online(fields, company)
    notes += convert_currency(fields, company)
    notes += [{"field": "invoice_number", "code": "turned", "args": {"page": p + 1, "deg": d}} for p, d in doc.get("turned", [])]
    warnings = check_fields(fields, text, company)
    return {"fields": fields, "notes": notes, "warnings": warnings, "confidence": confidence(fields, text, warnings, company),
            "doc": doc, "raw": raw, "t_read": t_read, "t_llm": t_llm}

# ---------- checks ----------

def amount_forms(v):
    v = abs(v)  # a credit note prints -69,60 or 69,60
    forms = {f"{v:.2f}".replace(".", ","), f"{v:.2f}", f"{v:,.2f}", f"{v:,.2f}".translate(str.maketrans(",.", ".,"))}
    if round(v, 2) == int(v):  # whole amounts are also written as 1098,- or 1098.-
        forms |= {a[:-2] + "-" for a in forms}
    return forms

def plain(s):
    # compare text without spaces, case and accents: OCR writes "Trenčin" where the name is "Trenčín"
    return "".join(c for c in unicodedata.normalize("NFD", squash(s).lower()) if not unicodedata.combining(c))

def amount_keys(v):
    # OCR often reads a decimal comma as a dot (165.395,00 -> 165.395.00), so "," and "." are compared as the same
    return {a.replace(",", ".") for a in amount_forms(v)}

def date_forms(iso):
    y, m, d = iso.split("-")
    forms = {f"{dd}.{mm}.{y}" for dd in {d, str(int(d))} for mm in {m, str(int(m))}}
    return forms | {f"{d}.{m}.{y[2:]}", iso, f"{d}/{m}/{y}"}

def same_id(a, b):
    return re.sub(r"[^0-9A-Za-z]", "", str(a or "")).lower() == re.sub(r"[^0-9A-Za-z]", "", str(b or "")).lower()

def names_match(a, b):
    a, b = C.core_name(a), C.core_name(b)
    return bool(a and b) and (a == b or a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)

def partner_country(f, company):
    if f.get("direction") == "outgoing":
        return company.country
    if f.get("partner_country") in VAT_RATES:
        return f["partner_country"]
    for v in (f.get("partner_ic_dph"), f.get("partner_iban")):
        c = squash(v)[:2].upper()
        if c in VAT_RATES:
            return c
    return company.country if (f.get("currency") or "EUR").upper() in ("EUR", "€") else None

def allowed_rates(country, on):
    rates = None
    for start, r in VAT_RATES.get(country, []):
        if on >= start:
            rates = r
    return rates

def check_fields(f, text, company=None):
    """Problems to look at in the review screen: [{field, code, args}], worded by the interface in its language.
    Never changes the values. Works offline: online answers are read from the fields (_register, _vies)."""
    company = company or COMPANY
    out = []
    warn = lambda k, code, **args: out.append({"field": k, "code": code, "args": args})
    squashed = squash(text)
    low = plain(text)
    amounts_text = squashed.replace(",", ".")
    dates_text = squash(numeric_dates(text)).replace(",", ".")  # OCR reads "28.04.2022" as "28.04, 2022"
    stamp_exact, _ = company.stamp_regexes()
    ours = company.ids
    # a total that is only the sum of printed VAT table lines is printed too (146,15 + 2,55 -> 148,70)
    lines = f.get("vat_lines") or []
    line_sums = {}
    if lines and all(ln[x] == 0 or any(a in amounts_text for a in amount_keys(ln[x])) for ln in lines for x in ("base", "vat")):
        line_sums = {"total_without_vat": round(sum(ln["base"] for ln in lines), 2),
                     "vat_amount": round(sum(ln["vat"] for ln in lines), 2)}
    for fd in FIELDS:
        k, t, v = fd["key"], fd.get("type"), f.get(fd["key"])
        if v is None:
            # an invoice without VAT gets 0 (settle_amounts), so an empty VAT is always something not read
            if fd.get("required") or k == "vat_amount":
                warn(k, "missing")
            continue
        if k == "invoice_number" and stamp_exact and stamp_exact.fullmatch(squash(v)):
            warn(k, "invoice_is_df")
            continue
        if t == "number" and not isinstance(v, (int, float)):
            warn(k, "not_number", value=str(v))
        elif t == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
            warn(k, "bad_date")
        elif k.startswith("partner_") and squash(v).upper() in ours:
            warn(k, "own_id", company=company.name)
        elif t == "number":
            if v != 0 and not k.startswith("home_") and not any(a in amounts_text for a in amount_keys(v)) \
                    and not (k in line_sums and abs(line_sums[k] - v) < 0.005):
                warn(k, "amount_not_printed")  # a zero VAT is often not printed
        elif t == "date":
            if not fd.get("manual") and not any(d in dates_text for d in date_forms(v)):
                warn(k, "date_not_printed")
        elif t is None and k not in ("currency", "partner_country") and \
                not all(plain(part) in low for part in str(v).split(",")):  # several job numbers: "26137, 26073"
            warn(k, "text_not_found")
    clash = direction_clash(f, text, company)
    if clash:
        warn("direction", "direction_unclear", reason=clash)
    vat_id = squash(f.get("partner_ic_dph")).upper()
    read = f.get("_country_read")
    # a Slovak or Czech VAT ID that passes its checksum settles the country; others are only compared
    if read and re.fullmatch(r"[A-Z]{2}\d.*", vat_id) and COUNTRY_ALIASES.get(vat_id[:2], vat_id[:2]) != read \
            and not (vat_id[:2] in ("SK", "CZ") and dic_valid(vat_id)):
        warn("origin", "country_unclear", vat=vat_id[:2], read=read)  # the address says one country, the VAT ID another
    if f.get("due_date") is None and f.get("doc_type") != "receipt":  # nearly every invoice has one
        warn("due_date", "missing")
    name = f.get("partner_name") or ""
    words = C.fold(name).split()
    # "Andrej poZ": OCR of a stylised logo: the last word ends in a capital after a small letter ("AspeN Eco" and
    # degrees like "PhD" are fine)
    last = [w for w in re.findall(r"\w+", name) if w not in ("PhD", "CSc", "DrSc", "ArtD", "MSc", "BSc")][-1:]
    garbled = bool(last) and len(last[0]) >= 2 and last[0][-1].isupper() and last[0][-2].islower()
    # "Nie som platiteľom DPH": a supplier who is not a VAT payer charges no VAT, so a VAT read is from another column
    if f.get("direction") == "incoming" and isinstance(f.get("vat_amount"), (int, float)) and f["vat_amount"] > 0 \
            and NOT_VAT_PAYER.search(text or ""):
        warn("vat_amount", "vat_not_payer")
    if (len(words) >= 2 and len(words[-1]) == 1 and C.core_name(name) == C.fold(name)) or garbled:
        warn("partner_name", "name_suspicious")  # "Andre Z": a person's name cut off (a company has a legal form)
    if f.get("partner_ico") and not ico_valid(squash(f["partner_ico"])):
        warn("partner_ico", "ico_checksum")
    for k in ("partner_dic", "partner_ic_dph"):
        v = squash(f.get(k)).upper()
        if v and re.match(r"(SK|CZ)?\d", v) and not dic_valid(v):
            warn(k, "dic_checksum")
    iban = squash(f.get("partner_iban")).upper()
    if iban and not (re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban) and iban_valid(iban)):
        warn("partner_iban", "iban_checksum")
    elif not iban and f.get("direction") == "incoming" and f.get("doc_type") not in ("receipt", "credit_note"):
        warn("partner_iban", "iban_missing")
    known = f.get("_known_ibans") or []
    if iban and known and iban not in known:
        warn("partner_iban", "iban_changed", iban=iban, known=", ".join(known))
    if f.get("partner_name") and company.is_us(f["partner_name"]):
        warn("partner_name", "partner_is_us", company=company.name)
    base, vat, total = (f.get(k) for k in AMOUNT_KEYS)
    num = lambda x: isinstance(x, (int, float))
    if all(num(x) for x in (base, vat, total)) and abs(base + vat - total) > sum_tolerance(text):
        warn("total_amount", "sum_mismatch", vat=vat, sum=round(base + vat, 2), total=total)
    cur = (f.get("currency") or "").upper().replace("€", "EUR")
    if cur and cur != company.home_currency.upper() and not num(f.get("home_total_amount")):
        warn("total_amount", "currency_not_eur", currency=f["currency"], home=company.home_currency)
    check_vat_lines(f, warn, company, text)
    check_labels(f, text, warn, company)
    check_online(f, warn)
    if f.get("doc_type") in ("advance_invoice", "proforma"):
        warn("doc_type", "not_tax_document", type=f["doc_type"])
    numbers = invoices_in_file(text, company)
    if len(numbers) > 1:
        warn("invoice_number", "several_invoices", numbers=", ".join(numbers))
    return [w for w in out if not FIELD.get(w["field"], {}).get("hidden") or w["code"] in SHOWN_ALWAYS]

def direction_clash(f, text, company):
    """A second opinion on received / sent that does not come from Gemma: our registration stamp is only put on
    invoices we received, and our own IBAN is the account to pay only on invoices we sent. Returns why the document
    contradicts the direction, or None."""
    _, stamp_ocr = company.stamp_regexes()
    # a real stamp has 3+ digits or its year ("DF0153/26"); "D D10" in a cost table is not one
    stamped = bool(stamp_ocr) and any(re.search(r"\d{3}|/\s*\d{2}", m.group()) for m in stamp_ocr.finditer(text))
    ours = {squash(i).upper() for i in company.ibans}
    ibans = set(find_ibans(text))
    our_iban, other_iban = bool(ibans & ours), bool(ibans - ours)
    if f.get("direction") == "outgoing" and stamped:
        return "stamp"          # our DF stamp is on it: we received it
    if f.get("direction") == "outgoing" and other_iban and not our_iban:
        return "their_iban"     # only someone else's account to pay into
    if f.get("direction") == "incoming" and our_iban and not other_iban and not stamped:
        return "our_iban"       # only our account to pay into, and no stamp of ours
    return None

def check_vat_lines(f, warn, company, text=""):
    """Each VAT rate's base × rate must give its VAT, the lines must add up to the totals, and the rates must exist
    in the supplier's country on the supply date."""
    lines = f.get("vat_lines") or []
    if not lines:
        return
    reverse_charge = bool(text and NO_VAT.search(text))  # "23 %" in the item line, VAT 0: the customer pays it
    for ln in lines:
        if reverse_charge and ln["vat"] == 0:
            continue
        expected = round(ln["base"] * ln["rate"] / 100, 2)
        if abs(expected - ln["vat"]) > max(0.05, abs(ln["base"]) * 0.0015):  # rounding per item line
            warn("vat_amount", "vat_line_mismatch", rate=ln["rate"], base=ln["base"], vat=ln["vat"], expected=expected)
    base, vat = f.get("total_without_vat"), f.get("vat_amount")
    sum_base, sum_vat = round(sum(ln["base"] for ln in lines), 2), round(sum(ln["vat"] for ln in lines), 2)
    if isinstance(base, (int, float)) and abs(sum_base - base) > CENT:
        warn("total_without_vat", "vat_lines_base", sum=sum_base, value=base)
    if isinstance(vat, (int, float)) and abs(sum_vat - vat) > CENT:
        warn("vat_amount", "vat_lines_vat", sum=sum_vat, value=vat)
    country, on = partner_country(f, company), f.get("supply_date") or f.get("issue_date")
    rates = allowed_rates(country, on) if country and on else None
    if rates:
        for ln in lines:
            if ln["rate"] not in rates and (ln["base"] or ln["vat"]):
                warn("vat_amount", "vat_rate_unusual", rate=ln["rate"], country=country,
                     rates=", ".join(f"{r} %" for r in sorted(rates)))

LABEL_CHECKED = ("invoice_number", "variable_symbol", "partner_ico", "partner_dic", "partner_ic_dph",
                 "issue_date", "due_date", "supply_date", "delivery_date", "order_number")

def check_labels(f, text, warn, company):
    """A value that differs from the one printed next to its label: one of the two readings is wrong."""
    found = label_candidates(text, company)
    # an invoice that prints only one of the two dates uses it for both: check against that one
    unclear = X.unclear_date_rows(strip_stamp(numeric_dates(invoice_part(text)), company))
    for a, b in (("supply_date", "delivery_date"), ("delivery_date", "supply_date")):
        if not found.get(a) and found.get(b):
            found[a] = found[b]
        if b in unclear and not found.get(a):
            unclear.add(a)
    for k in sorted(unclear):  # OCR lost a date under a row of date labels: Gemma had to guess which is which
        if f.get(k) and not found.get(k):
            warn(k, "date_unclear")
    for k in LABEL_CHECKED:
        v, cands = f.get(k), found.get(k) or []
        if v is None or not cands or any(same_id(v, c) for c in cands):
            continue
        if FIELD[k].get("type") == "date" or len(cands) == 1:  # several labelled numbers: no basis to object
            warn(k, "label_differs", value=cands[0] if FIELD[k].get("type") != "date" else fmt_date(cands[0]))

def check_online(f, warn):
    reg = f.get("_register") or {}
    if reg and same_id(reg.get("ico"), f.get("partner_ico")):
        if reg.get("not_found"):
            warn("partner_ico", "ico_not_found")
        elif reg.get("name") and f.get("partner_name") and \
                not any(names_match(f["partner_name"], n) for n in reg.get("names") or [reg["name"]]):
            warn("partner_name", "name_differs_register", name=reg["name"])
    v = f.get("_vies") or {}
    if v and same_id(v.get("id"), f.get("partner_ic_dph")) and v.get("valid") is False:
        warn("partner_ic_dph", "vat_id_invalid", value=v["id"])

def invoices_in_file(text, company):
    """Different invoice numbers on different pages that each have their own amount to pay: several invoices were
    scanned into one file."""
    numbers = []
    for page in text.split(PAGE_BREAK):
        if AMOUNT_TO_PAY.search(page):
            for n in X.find_invoice_numbers(strip_stamp(page, company))[:1]:
                if not any(same_id(n, m) for m in numbers):
                    numbers.append(n)
    return numbers if len(numbers) > 1 else []

def fmt_date(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}"

def confidence(f, text, warnings, company=None):
    """Per shown field: 'verified' (a second, independent reading or a register agrees), 'ok' (printed on the
    document, no objection), 'check' (has a warning) or 'missing'."""
    company = company or COMPANY
    flagged = {w["field"] for w in warnings}
    found = label_candidates(text or "", company)
    reg, base, vat, total = f.get("_register") or {}, *(f.get(k) for k in AMOUNT_KEYS)
    num = lambda x: isinstance(x, (int, float))
    sums_ok = all(num(x) for x in (base, vat, total)) and abs(base + vat - total) <= sum_tolerance(text)
    lines = f.get("vat_lines") or []
    lines_ok = bool(lines) and sums_ok and abs(sum(ln["base"] for ln in lines) - base) <= CENT \
        and abs(sum(ln["vat"] for ln in lines) - vat) <= CENT
    out = {}
    for fd in FIELDS:
        k, v = fd["key"], f.get(fd["key"])
        if fd.get("hidden") or fd.get("manual") or fd.get("type") == "enum":
            continue
        if v is None:
            out[k] = "missing"
        elif k in flagged:
            out[k] = "check"
        elif any(same_id(v, c) for c in found.get(k) or []) \
                or (k == "partner_name" and reg.get("name") and same_id(reg.get("ico"), f.get("partner_ico"))) \
                or (k in AMOUNT_KEYS and lines_ok) \
                or (k == "total_amount" and sums_ok and any(abs(abs(v) - abs(c)) < 0.005 for c in found["total_amount"])):
            out[k] = "verified"
        else:
            out[k] = "ok"
    return out

def locate(key, value, items, limit=8):
    """Where a field's value is printed: [[page, x1, y1, x2, y2], ...] in 0..1 page coordinates."""
    if value is None or value == "" or FIELD[key].get("manual"):  # a payment date is not on the invoice
        return []
    t = FIELD[key].get("type")
    prep = plain
    if t == "number":
        if not isinstance(value, (int, float)):
            return []
        needles = amount_keys(value)
        prep = lambda s: squash(s).lower().replace(",", ".")
    elif t == "date":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
            return []
        needles = date_forms(value)
        prep = lambda s: squash(numeric_dates(s)).lower().replace(",", ".")
    elif t in ("enum", "textarea", "rate"):
        return []
    else:
        needles = {plain(value)}
    needles = [n.lower() for n in needles if len(n) >= 2]
    hits = []
    for i in range(len(items)):
        joined = ""
        for j in range(i, min(i + 6, len(items))):  # a value can be split over neighbouring pieces of one row
            if items[j][0] != items[i][0] or items[j][6] != items[i][6]:
                break
            joined += prep(items[j][5])
            if any(n in joined for n in needles):
                rest = "".join(prep(it[5]) for it in items[i + 1:j + 1])
                if not any(n in rest for n in needles):  # tightest window only
                    span = items[i:j + 1]
                    hits.append([items[i][0], min(s[1] for s in span), min(s[2] for s in span),
                                 max(s[3] for s in span), max(s[4] for s in span)])
                break
        if len(hits) >= limit:
            break
    return hits
