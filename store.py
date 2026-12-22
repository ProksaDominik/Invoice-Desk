"""Local storage: SQLite database + copies of the imported files, statistics and Excel export."""
import hashlib, json, os, re, sqlite3, threading
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import pipeline as P

DATA = Path(os.environ.get("INVOICE_DESK_DATA", Path(__file__).parent / "data"))
SUPPORTED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
JSON_COLS = ("fields", "extracted", "notes", "warnings", "items")
SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    filename TEXT, stored TEXT, sha256 TEXT UNIQUE, size INTEGER,
    status TEXT,              -- queued, processing, review, approved, error
    error TEXT, source TEXT, pages INTEGER,
    fields TEXT,              -- current values (JSON), edited in the review screen
    extracted TEXT,           -- what the pipeline read, to show what was changed by hand
    notes TEXT, warnings TEXT, text TEXT, items TEXT,
    t_read REAL, t_llm REAL,
    created_at TEXT, processed_at TEXT, approved_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);  -- one-time updates already done
"""

def now():
    return datetime.now().isoformat(timespec="seconds")

def upgrade_note(n):
    # notes saved by the first version were English sentences; turn them into codes the interface can translate
    if "code" in n:
        return n
    m = re.search(r"own number (\S+) here", n.get("msg", ""))
    if m:
        return {"field": n.get("field"), "code": "own_id_removed", "args": {"value": m[1]}}
    m = re.match(r"Other IBANs on the invoice: (.+)", n.get("msg", ""))
    if m:
        return {"field": n.get("field"), "code": "other_ibans", "args": {"ibans": m[1]}}
    return n

class Store:
    def __init__(self, folder=DATA):
        self.folder = Path(folder)
        self.excel_path = self.folder / "Faktury.xlsx"
        self.excel_lock = threading.Lock()
        self.excel_error = None
        self.files = self.folder / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()  # the GUI and the worker thread share one connection
        self.db = sqlite3.connect(self.folder / "invoices.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def _q(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.fetchall(), cur.lastrowid

    def _row(self, r):
        d = dict(r)
        for c in JSON_COLS:
            if c in d:
                d[c] = json.loads(d[c]) if d[c] else ([] if c in ("notes", "warnings", "items") else {})
        return d

    def path(self, rec):
        return self.files / rec["stored"]

    # ---------- import & processing ----------

    def import_file(self, src):
        """Copy a file into the store. Returns ("added" | "duplicate" | "unsupported", id or None)."""
        src = Path(src)
        if src.suffix.lower() not in SUPPORTED:
            return "unsupported", None
        data = src.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        rows, _ = self._q("SELECT id FROM invoices WHERE sha256=?", (sha,))
        if rows:
            return "duplicate", rows[0]["id"]
        stored = sha[:16] + src.suffix.lower()
        (self.files / stored).write_bytes(data)
        pages = P.count_pages(self.files / stored)
        _, inv_id = self._q(
            "INSERT INTO invoices (filename, stored, sha256, size, status, pages, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)", (src.name, stored, sha, len(data), pages, now(), now()))
        return "added", inv_id

    def pending(self):
        rows, _ = self._q("SELECT id FROM invoices WHERE status IN ('queued', 'processing') ORDER BY id")
        return [r["id"] for r in rows]

    def set_status(self, inv_id, status, error=None):
        approved = now() if status == "approved" else None
        self._q("UPDATE invoices SET status=?, error=?, approved_at=?, updated_at=? WHERE id=?",
                (status, error, approved, now(), inv_id))
        if status != "processing":
            self.sync_excel()

    def save_result(self, inv_id, doc, fields, notes, t_read, t_llm):
        old = self.get(inv_id)
        if old is None:  # deleted while processing
            return
        fields["payment_date"] = old["fields"].get("payment_date")  # typed by hand: survives reading the invoice again
        warnings = self.evaluate(inv_id, fields, doc["text"])
        self._q("UPDATE invoices SET status='review', error=NULL, source=?, pages=?, fields=?, extracted=?, notes=?, "
                "warnings=?, text=?, items=?, t_read=?, t_llm=?, processed_at=?, approved_at=NULL, updated_at=? "
                "WHERE id=?",
                (doc["source"], doc["pages"], json.dumps(fields, ensure_ascii=False),
                 json.dumps(fields, ensure_ascii=False), json.dumps(notes, ensure_ascii=False),
                 json.dumps(warnings, ensure_ascii=False), doc["text"], json.dumps(doc["items"], ensure_ascii=False),
                 round(t_read, 2), round(t_llm, 2), now(), now(), inv_id))
        self.sync_excel()

    def requeue(self, inv_id):
        self._q("UPDATE invoices SET status='queued', error=NULL, updated_at=? WHERE id=?", (now(), inv_id))
        self.sync_excel()

    def delete(self, inv_id):
        rec = self.get(inv_id)
        if rec:
            self._q("DELETE FROM invoices WHERE id=?", (inv_id,))
            self.path(rec).unlink(missing_ok=True)
            self.sync_excel()

    # ---------- reading ----------

    def get(self, inv_id):
        rows, _ = self._q("SELECT * FROM invoices WHERE id=?", (inv_id,))
        return self._row(rows[0]) if rows else None

    def summaries(self):
        rows, _ = self._q("SELECT id, filename, status, error, source, fields, warnings, created_at, approved_at "
                          "FROM invoices ORDER BY id DESC")
        out = []
        for r in rows:
            d = self._row(r)
            f = d.pop("fields")
            d.update({k: f.get(k) for k in ("direction", "partner_name", "partner_ico", "invoice_number",
                                            "variable_symbol", "supply_date", "due_date", "payment_date",
                                            "total_amount", "currency")})
            d["warning_count"] = len(d.pop("warnings"))
            out.append(d)
        return out

    def locations(self, rec):
        return {k: P.locate(k, v, rec["items"]) for k, v in rec["fields"].items() if k in P.FIELD}

    def partner_history(self, icos, limit=5):
        """Fields of approved invoices from partners with one of these IČOs, newest first (pipeline.extract uses
        them to keep the partner's name the same and to notice a changed bank account)."""
        icos = {P.squash(i) for i in icos if i}
        rows, _ = self._q("SELECT fields FROM invoices WHERE status='approved' AND fields IS NOT NULL "
                          "ORDER BY approved_at DESC, id DESC")
        out = []
        for r in rows:
            f = json.loads(r["fields"])
            if P.squash(f.get("partner_ico")) in icos:
                out.append(f)
                if len(out) >= limit:
                    break
        return out

    # ---------- editing ----------

    def update_fields(self, inv_id, values):
        rec = self.get(inv_id)
        fields = {**rec["fields"], **{k: P.clean_value(k, v) for k, v in values.items() if k in P.FIELD}}
        base, total = fields.get("total_without_vat"), fields.get("total_amount")
        if (base, total) != (rec["fields"].get("total_without_vat"), rec["fields"].get("total_amount")) and \
                fields.get("vat_amount") == rec["fields"].get("vat_amount") and \
                isinstance(base, (int, float)) and isinstance(total, (int, float)):
            fields["vat_amount"] = round(total - base, 2)  # a VAT you did not touch follows the amounts you corrected
        P.settle_amounts(fields, only_empty=True)  # e.g. equal amounts with and without VAT -> VAT 0
        if fields.get("fx_rate"):
            P.apply_rate(fields)  # amounts in the home currency follow a corrected amount
        warnings = self.evaluate(inv_id, fields, rec["text"] or "")
        self._q("UPDATE invoices SET fields=?, warnings=?, updated_at=? WHERE id=?",
                (json.dumps(fields, ensure_ascii=False), json.dumps(warnings, ensure_ascii=False), now(), inv_id))
        self.sync_excel()
        return self.get(inv_id)

    def evaluate(self, inv_id, fields, text):
        warnings = P.check_fields(fields, text)
        number = P.squash(fields.get("invoice_number")).lower()
        if number:
            rows, _ = self._q("SELECT id, filename, fields FROM invoices WHERE id != ? AND fields IS NOT NULL",
                              (inv_id,))
            for r in rows:
                g = json.loads(r["fields"])
                same_partner = (fields.get("partner_ico") and g.get("partner_ico") == fields.get("partner_ico")) or \
                    P.squash(g.get("partner_name")).lower() == P.squash(fields.get("partner_name")).lower()
                if P.squash(g.get("invoice_number")).lower() == number and same_partner:
                    warnings.append({"field": "invoice_number", "code": "duplicate",
                                     "args": {"id": r["id"], "file": r["filename"]}, "duplicate_of": r["id"]})
        return warnings

    def recheck_all(self):
        """Run at start-up: re-run the checks with the current rules, and apply the VAT rule to invoices that are
        still waiting for review and whose amounts were not edited by hand."""
        rows, _ = self._q("SELECT id, filename, status, fields, extracted, notes, text FROM invoices "
                          "WHERE fields IS NOT NULL")
        amounts = ("total_without_vat", "vat_amount", "total_amount")
        for r in rows:
            fields, extracted = json.loads(r["fields"]), json.loads(r["extracted"] or "{}")
            notes = [upgrade_note(n) for n in json.loads(r["notes"] or "[]")]
            if "supply_date" not in fields:  # read before "zdaniteľné plnenie" and "dátum dodania" were separate
                for d in (fields, extracted):
                    d["supply_date"] = d.get("delivery_date")
            if r["status"] == "review" and all(fields.get(k) == extracted.get(k) for k in amounts):
                added = P.settle_amounts(fields, r["text"])
                P.settle_amounts(extracted, r["text"])  # same change in "what was read", so it is not marked as edited
                notes += [n for n in added if n not in notes]
            warnings = self.evaluate(r["id"], fields, r["text"] or "")
            self._q("UPDATE invoices SET fields=?, extracted=?, notes=?, warnings=? WHERE id=?",
                    (json.dumps(fields, ensure_ascii=False), json.dumps(extracted, ensure_ascii=False),
                     json.dumps(notes, ensure_ascii=False), json.dumps(warnings, ensure_ascii=False), r["id"]))
        if self._first_time("reread_df_stamp_vat_dates"):
            # read again what the older version got wrong (DF stamp as invoice number, "dátum vzniku daňovej
            # povinnosti", decimal dots), but only invoices still waiting for review that nobody has edited
            for r in rows:
                rec = self.get(r["id"])
                codes = {(w["field"], w.get("code")) for w in rec["warnings"]}
                unedited = all(rec["fields"].get(k) == rec["extracted"].get(k) for k, fd in P.FIELD.items()
                               if not fd.get("manual"))
                if rec["status"] == "review" and unedited and codes & {
                        ("invoice_number", "missing"), ("supply_date", "missing"), ("total_amount", "sum_mismatch")}:
                    self.requeue(rec["id"])
            failed, _ = self._q("SELECT id FROM invoices WHERE status = 'error'")  # cut-off answers, pdfium crash
            for r in failed:
                self.requeue(r["id"])
        if self._first_time("reread_invoice_pages"):
            # multi-page invoices were read together with their attachments, which misled Gemma
            for r in rows:
                rec = self.get(r["id"])
                unedited = all(rec["fields"].get(k) == rec["extracted"].get(k) for k, fd in P.FIELD.items()
                               if not fd.get("manual"))
                if rec["status"] == "review" and (rec["pages"] or 1) > 1 and rec["warnings"] and unedited:
                    self.requeue(rec["id"])

    def _first_time(self, key):
        rows, _ = self._q("SELECT 1 FROM meta WHERE key=?", (key,))
        if rows:
            return False
        self._q("INSERT INTO meta (key, value) VALUES (?, ?)", (key, now()))
        return True

    # ---------- dashboard & export ----------

    def stats(self, year="all", include_review=True):
        rows, _ = self._q("SELECT status, fields FROM invoices")
        counts = Counter(r["status"] for r in rows)
        counts["total"] = len(rows)
        wanted = ("approved", "review") if include_review else ("approved",)
        docs = [json.loads(r["fields"]) for r in rows if r["status"] in wanted and r["fields"]]
        when = lambda d: d.get("supply_date") or d.get("issue_date") or ""  # VAT period follows the taxable supply
        years = sorted({when(d)[:4] for d in docs if when(d)}, reverse=True)
        if year != "all":
            docs = [d for d in docs if when(d).startswith(year)]
        currency = Counter((d.get("currency") or "EUR") for d in docs).most_common(1)
        currency = currency[0][0] if currency else "EUR"
        main = [d for d in docs if (d.get("currency") or "EUR") == currency]
        num = lambda v: v if isinstance(v, (int, float)) else 0

        totals, monthly = {}, defaultdict(lambda: {"incoming": 0.0, "outgoing": 0.0})
        partners = {"incoming": defaultdict(lambda: [0.0, 0]), "outgoing": defaultdict(lambda: [0.0, 0])}
        for direction in ("incoming", "outgoing"):
            sel = [d for d in main if d.get("direction") == direction]
            totals[direction] = {"total": sum(num(d.get("total_amount")) for d in sel),
                                 "vat": sum(num(d.get("vat_amount")) for d in sel), "count": len(sel)}
            for d in sel:
                if when(d):
                    monthly[when(d)[:7]][direction] += num(d.get("total_amount"))
                p = partners[direction][d.get("partner_name") or "(no name)"]
                p[0] += num(d.get("total_amount"))
                p[1] += 1
        months = []
        if monthly:  # continuous axis, months without invoices show as zero
            y, m = map(int, min(monthly).split("-"))
            last = max(monthly)
            while f"{y:04d}-{m:02d}" <= last:
                key = f"{y:04d}-{m:02d}"
                months.append({"month": key, **monthly.get(key, {"incoming": 0.0, "outgoing": 0.0})})
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        top = lambda d: [{"name": n, "total": t, "count": c}
                         for n, (t, c) in sorted(partners[d].items(), key=lambda x: -x[1][0])[:6]]
        return {"counts": dict(counts), "years": years, "currency": currency, "other_currency": len(docs) - len(main),
                "incoming": totals["incoming"], "outgoing": totals["outgoing"], "monthly": months,
                "top_in": top("incoming"), "top_out": top("outgoing")}

    def sync_excel(self):
        """Rebuild the generated workbook atomically. Excel may lock it on Windows."""
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        with self.excel_lock:
            try:
                if self.excel_path.exists():
                    with ZipFile(self.excel_path) as existing:
                        if b"InvoiceDeskAutoExport" not in existing.read("docProps/core.xml"):
                            raise ValueError("Faktury.xlsx already exists. Rename it before exporting.")
                with TemporaryDirectory(dir=self.folder) as tmp:
                    staged = Path(tmp) / self.excel_path.name
                    self.export_xlsx(staged, ("review", "approved"), "sk", "all", detailed=True)
                    os.replace(staged, self.excel_path)
                self.excel_error = None
            except Exception as exc:
                # The database write already succeeded. Retry on the next health check.
                self.excel_error = str(exc)
                print("Excel:", exc)

    def export_xlsx(self, target, statuses=("approved",), lang="en", direction="incoming", *, detailed=False):
        """Excel in the column layout of the sheet "tuzemské dodávateľské faktúry" (P.EXPORT_COLUMNS)."""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        rows, _ = self._q(f"SELECT * FROM invoices WHERE status IN ({','.join('?' * len(statuses))})", statuses)
        recs = [self._row(r) for r in rows]
        if direction != "all":
            recs = [r for r in recs if r["fields"].get("direction") == direction]
        recs.sort(key=lambda r: (r["fields"].get("supply_date") or "9999", r["id"]))  # by taxable supply date
        sk = lang == "sk"
        wb = Workbook()
        ws = wb.active
        ws.title = "Faktúry" if sk else "Invoices"
        cols = [P.FIELD[k] if k else None for k in P.EXPORT_COLUMNS]
        header = lambda fd: (fd.get("sk_export") or fd["sk"]) if sk else (fd.get("export") or fd["label"])
        partner = {"outgoing": "Odberateľ" if sk else "Customer", "all": "Partner"}.get(direction)
        if detailed:
            wb.properties.identifier = "InvoiceDeskAutoExport"
            cols = [{"key": "status", "sk": "Stav"}, {"key": "filename", "sk": "Súbor"}, *P.FIELDS]
            header = lambda fd: fd["sk"]
        ws.append([partner if fd and fd["key"] == "partner_name" and partner else header(fd) if fd else None
                   for fd in cols])
        for row_idx, rec in enumerate(recs, 2):
            line = []
            for fd in cols:
                v = rec["fields"].get(fd["key"]) if fd else None
                if detailed and fd["key"] == "status":
                    v = "Schválená" if rec["status"] == "approved" else "Na kontrolu"
                elif detailed and fd["key"] == "filename":
                    v = rec["filename"]
                elif not detailed and fd and fd["key"] in P.AMOUNT_KEYS and rec["fields"].get("home_" + fd["key"]) is not None:
                    v = rec["fields"]["home_" + fd["key"]]  # foreign currency: the sheet is kept in the home currency
                if fd and fd.get("type") == "date" and isinstance(v, str) and len(v) == 10:
                    try:
                        v = date.fromisoformat(v)
                    except ValueError:
                        pass
                line.append(v)
            ws.append(line)
            # Treat extracted text literally, even if it starts with "=".
            for col_idx in range(1, len(line) + 1):
                cell = ws.cell(row_idx, col_idx)
                if cell.data_type in ("f", "e"):
                    cell.data_type = "s"
        head = PatternFill("solid", fgColor="C9A3BD")  # the mauve header of the original sheet
        for i, fd in enumerate(cols, start=1):
            cell = ws.cell(1, i)
            cell.font, cell.fill, cell.alignment = Font(bold=True), head, Alignment(horizontal="center", vertical="center")
            letter = cell.column_letter
            fmt = {"date": "dd.mm.yyyy", "number": "#,##0.00"}.get((fd or {}).get("type"))
            if fmt:
                for c in ws[letter][1:]:
                    c.number_format = fmt
            width = max(len(str(c.value or "")) for c in ws[letter][:200])
            ws.column_dimensions[letter].width = min(max(12, width + 3), 40)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        wb.save(target)
        return len(recs)
