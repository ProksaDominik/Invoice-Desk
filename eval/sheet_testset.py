"""Build a test set from the company's own bookkeeping sheets, matched to the files by file name only.

    python eval/sheet_testset.py --source "C:/.../faktury" --sheet "TDS s.r.o. - DF 2026.xlsx" --sheet "TDS s.r.o. - OF 2026.xlsx"
                                 --out testset_sheets --sample 80

Why not --bootstrap: bootstrap matches sheet rows to files by what the pipeline read, so a file the pipeline gets badly
wrong is never matched and never graded. Here a file is matched by its name (DF0153 - X.pdf -> row DF0153/yy,
Faktúra 20260067.pdf -> row 20260067), and the match is confirmed in the OCR text, never in what Gemma read: the
sheet's invoice number or its total has to be printed in the file. That settles the year too (DF0153 could be /25 or /26).

Writes <out>/invoices/ (copies), <out>/expected.csv and <out>/sheet_report.md (unmatched files, sheet rows that look
mistyped). Files whose name says nothing (scanner names, contracts) are never touched.
"""
import argparse, csv, random, re, shutil, sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import company as C  # noqa: E402
import extractors as X  # noqa: E402

# a file name -> (kind, number). kind is the sheet's numbering series.
NAME_PATTERNS = [
    (re.compile(r"^(zDPF|zDF|zDD|DPF|DF|DD)\s*[-_]?\s*(\d{1,4})(?:\s*[-_/]\s*(\d{2}))?(?!\d)", re.I), None),  # DF0153, DF1223-26
    (re.compile(r"^(OPF)\s*(\d{5,8})", re.I), None),                                     # pro forma
    (re.compile(r"^(?:Fa\w*|OF)\s*[-_]?\s*(20\d{6})(?!\d)", re.I), "OF"),               # Faktúra 20260067, OF 20260067
]
COLS = {  # folded sheet header -> key
    "cislo fa nase": "stamp", "cislo faktury": "invoice_number", "dodavatel": "partner_name",
    "odberatel": "partner_name", "suma bez dph v": "total_without_vat", "suma s dph v": "total_amount",
    "zdanitelne plnenie": "supply_date", "splatnost": "due_date", "zakazka": "order_number",
}
LEGAL = re.compile(r"s\.?\s?r\.?\s?o|a\.\s?s\.|spol\.|k\.\s?s\.|v\.\s?o\.\s?s|ltd|gmbh|limited|sp\. z|inc\b", re.I)

def name_key(filename):
    stem = Path(filename).stem.strip()
    for rx, kind in NAME_PATTERNS:
        m = rx.match(stem)
        if m:
            if kind == "OF":
                return "OF", m.group(1), int(m.group(1)[:4])
            s = m.group(1)
            year = 2000 + int(m.group(3)) if m.lastindex >= 3 and m.group(3) else None
            return ("z" + s[1:].upper() if s[0] in "zZ" else s.upper()), str(int(m.group(2))), year
    return None

def clean_partner(s):
    """'ADDM s.r.o., Bratislava' -> 'ADDM s.r.o.': the sheet adds the town after the last comma"""
    s = " ".join(str(s or "").split())
    parts = [p.strip() for p in s.split(",")]
    if len(parts) > 1 and not LEGAL.search(parts[-1]):
        s = ", ".join(parts[:-1])
    return s

def tab_kind(title):
    t = C.fold(title)
    doc = "advance_invoice" if "preddavk" in t else "credit_note" if "dobropis" in t else \
        "proforma" if "predfakt" in t else "invoice"
    return doc, ("zahrani" in t or t.startswith("zof"))

def cell_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    ds = X.dates(str(v or ""))
    return date.fromisoformat(ds[0]) if ds else None

def cell_amount(v):
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return X.parse_amount(str(v)) if v not in (None, "") else None

def read_sheets(paths):
    """-> list of rows {series, number, year, doc_type, foreign, direction, sheet, tab, row, fields...}"""
    import openpyxl
    rows = []
    for p in paths:
        direction = "outgoing" if re.search(r"\bOF\b", p.stem) else "incoming"
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        for ws in wb.worksheets:
            doc_type, foreign = tab_kind(ws.title)
            header, cols, year = None, {}, None
            for i, r in enumerate(ws.iter_rows(values_only=True), 1):
                if header is None:
                    folded = [C.fold(c) for c in r]
                    if any(f.startswith("cislo") for f in folded):
                        header = i
                        for j, f in enumerate(folded):
                            for name, key in COLS.items():
                                if f.startswith(name) and key not in cols.values():
                                    cols[j] = key
                    continue
                if not any(c not in (None, 0, "") for c in r):
                    continue
                v = {key: r[j] if j < len(r) else None for j, key in cols.items()}
                if "stamp" in v:
                    m = re.match(r"(zDPF|zDF|zDD|DPF|DF|DD)\s*(\d+)\s*/\s*(\d{2})", str(v["stamp"] or ""), re.I)
                    if not m:
                        continue
                    series, number, year = m.group(1), str(int(m.group(2))), 2000 + int(m.group(3))
                else:
                    num = str(v.get("invoice_number") or "").strip()
                    if isinstance(v.get("invoice_number"), float):
                        num = str(int(v["invoice_number"]))
                    m = re.fullmatch(r"(OPF)(\d+)", num, re.I)
                    series, number = ("OPF", str(int(m.group(2)))) if m else ("OF", num)
                    if not number:
                        continue
                    year = int(num[:4]) if re.fullmatch(r"20\d{6}", num) else None
                inv = v.get("invoice_number")
                if inv in (None, "") and cell_amount(v.get("total_amount")) in (None, 0):
                    continue  # numbered in advance, not filled in yet
                if isinstance(inv, float) and inv == int(inv):
                    inv = int(inv)
                rows.append({"series": series, "number": number, "year": year, "doc_type": doc_type,
                             "foreign": foreign, "direction": direction, "sheet": p.name, "tab": ws.title, "row": i,
                             "invoice_number": str(inv).strip() if inv not in (None, "") else "",
                             "partner_name": clean_partner(v.get("partner_name")),
                             "total_without_vat": cell_amount(v.get("total_without_vat")),
                             "total_amount": cell_amount(v.get("total_amount")),
                             "supply_date": cell_date(v.get("supply_date")),
                             "due_date": cell_date(v.get("due_date")),
                             "order_number": str(int(v["order_number"]) if isinstance(v.get("order_number"), float)
                                                 else v.get("order_number") or "").strip()})
    return rows

def sheet_problems(r):
    """values in a sheet row that look mistyped: graded as empty, listed in the report"""
    out = []
    for k in ("supply_date", "due_date"):
        d = r[k]
        if d and r["year"] and abs(d.year - r["year"]) > 1:
            out.append(f"{k} {d.isoformat()} (row is from {r['year']})")
    a, b = r["total_without_vat"], r["total_amount"]
    if a is not None and b is not None and abs(b) + 0.005 < abs(a):
        out.append(f"total {b} is smaller than the amount without VAT {a}")
    if r["supply_date"] and r["due_date"] and r["due_date"] < r["supply_date"] and \
            (r["supply_date"] - r["due_date"]).days > 60:
        out.append(f"due date {r['due_date']} long before the supply date {r['supply_date']}")
    return out

def confirmed(text, r):
    """the sheet row belongs to this file if its invoice number or its total is printed in the OCR text"""
    flat = re.sub(r"[\s/\-.]", "", text).upper()
    num = re.sub(r"[\s/\-.]", "", r["invoice_number"]).upper()
    if len(num) >= 4 and num in flat:
        return "number"
    total = r["total_amount"]
    if total is not None:
        found = {abs(a) for line in text.splitlines() for a in X.amounts(line)}
        if abs(total) in found:
            return "total"
    return None

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="the folder with the invoices and the sheets")
    ap.add_argument("--sheet", action="append", required=True, help="a bookkeeping sheet (several allowed)")
    ap.add_argument("--out", default=str(ROOT / "testset_sheets"))
    ap.add_argument("--company", help="company profile")
    ap.add_argument("--sample", type=int, help="how many files to take (spread over the series); default all")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--list", action="store_true", help="only show what matches, read nothing")
    ap.add_argument("--refresh", action="store_true",
                    help="keep the files already in <out>/expected.csv and rewrite their expected values")
    args = ap.parse_args()
    import os
    if args.company:
        os.environ["INVOICE_DESK_COMPANY"] = args.company
    src, out = Path(args.source), Path(args.out)
    sheets = [Path(s) if Path(s).is_absolute() else src / s for s in args.sheet]
    rows = read_sheets(sheets)
    by_key = {}
    for r in rows:
        by_key.setdefault((r["series"], r["number"]), []).append(r)

    files = sorted(p for p in src.iterdir() if p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"))
    candidates, no_name, no_row = [], [], []
    for p in files:
        k = name_key(p.name)
        if not k:
            no_name.append(p.name)
            continue
        k, year = k[:2], k[2]
        if k in by_key and (year is None or any(r["year"] in (year, None) for r in by_key[k])):
            candidates.append((p, k))
        else:
            no_row.append(p.name)
    print(f"{len(rows)} sheet rows; {len(files)} files: {len(candidates)} named like a sheet row, "
          f"{len(no_row)} named like one but not in the sheets (other years), {len(no_name)} with other names")
    series_count = {}
    for _, k in candidates:
        series_count[k[0]] = series_count.get(k[0], 0) + 1
    print("by series:", series_count)
    if args.list:
        return

    if args.refresh:  # the same files as before, so a new run is comparable with the old one
        with (out / "expected.csv").open(encoding="utf-8-sig") as fh:
            keep = {row["file"] for row in csv.DictReader(fh)}
        candidates = [c for c in candidates if c[0].name in keep]
        args.sample = None
    rnd = random.Random(args.seed)
    rnd.shuffle(candidates)
    if args.sample:  # spread over the series, so advance invoices and credit notes are in it too
        by_series = {}
        for c in candidates:
            by_series.setdefault(c[1][0], []).append(c)
        order = []
        while any(by_series.values()):
            for s in sorted(by_series):
                if by_series[s]:
                    order.append(by_series[s].pop())
        candidates = order

    import pipeline as P
    import run_eval as R
    chosen, unconfirmed = [], []
    for p, k in candidates:
        if args.sample and len(chosen) >= args.sample:
            break
        doc, took, hit = R.read_cached(P, p, False)
        text = doc.get("text") or ""
        hits = [(r, how) for r in by_key[k] if (how := confirmed(text, r))]
        print(f"  {p.name}: {'cached' if hit else f'read {took:.0f}s'}, "
              f"{'confirmed by ' + hits[0][1] if len(hits) == 1 else 'NOT confirmed' if not hits else 'ambiguous'}")
        if len(hits) == 1:
            chosen.append((p, hits[0][0], text))
        else:
            unconfirmed.append((p.name, k, len(hits)))

    company = P.COMPANY
    (out / "invoices").mkdir(parents=True, exist_ok=True)
    keys = ["direction", "origin", "doc_type", "invoice_number", "order_number", "partner_name", "supply_date",
            "due_date", "total_without_vat", "vat_amount", "total_amount"]
    problems = []
    with (out / "expected.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["file", *keys, "sheet_row"])
        for p, r, text in chosen:
            shutil.copy2(p, out / "invoices" / p.name)
            bad = sheet_problems(r)
            if bad:
                problems.append((p.name, r, bad))
            bad_keys = {b.split()[0] for b in bad}
            sign = -1 if r["doc_type"] == "credit_note" and company.credit_notes_negative else 1
            amt = {k: (None if r[k] is None else round(sign * abs(r[k]), 2)) for k in ("total_without_vat", "total_amount")}
            if bad and any(b.startswith("total") for b in bad):
                amt = {"total_without_vat": None, "total_amount": None}
            vat = None if None in amt.values() else round(amt["total_amount"] - amt["total_without_vat"], 2)
            if r["doc_type"] == "advance_invoice" and vat == 0:
                # the sheet books most advance invoices with base = total (not a tax document): no VAT split to grade
                amt["total_without_vat"], vat = None, None
            if r["foreign"]:  # the sheet has euros, a foreign invoice may be in another currency: grade the total only
                amt["total_without_vat"], vat = None, None
            # job number: our sent invoices print it; on a received one it is graded only when the supplier printed it
            # (the sheet's job is mostly our own booking). "RE.." (overhead) means: no job, so the field must be empty
            job = r["order_number"]
            if job.upper().startswith("RE"):
                job = "-"
            elif not company.is_job(job) or (r["direction"] == "incoming"
                                             and re.sub(r"\s", "", job) not in re.sub(r"\s", "", text)):
                job = ""
            # the advance tab holds advance invoices and proformas alike: the sheet cannot say which one it is
            doc_type = "" if r["doc_type"] == "advance_invoice" else r["doc_type"]
            vals = {"direction": r["direction"], "doc_type": doc_type, "invoice_number": r["invoice_number"],
                    "origin": "foreign" if r["foreign"] else "domestic", "order_number": job,
                    "partner_name": r["partner_name"],
                    "supply_date": "" if "supply_date" in bad_keys or not r["supply_date"] else r["supply_date"].isoformat(),
                    "due_date": "" if "due_date" in bad_keys or not r["due_date"] else r["due_date"].isoformat(),
                    "total_without_vat": amt["total_without_vat"], "vat_amount": vat, "total_amount": amt["total_amount"]}
            w.writerow([p.name, *["" if vals[k] is None else vals[k] for k in keys],
                        f"{r['sheet']} / {r['tab']} / row {r['row']}"])
    with (out / "sheet_report.md").open("w", encoding="utf-8") as fh:
        fh.write(f"# Test set from the sheets\n\n{len(chosen)} files matched and confirmed in the OCR text.\n\n")
        fh.write("## Sheet rows that look mistyped (not graded)\n\n" + ("".join(
            f"- `{n}` ({r['sheet']} / {r['tab']} / row {r['row']}): {'; '.join(b)}\n" for n, r, b in problems) or "None.\n"))
        fh.write("\n## Named like a sheet row, but the row's number and total are not in the file\n\n" + ("".join(
            f"- `{n}` ({k[0]}{k[1]}{', several rows' if c > 1 else ''})\n" for n, k, c in unconfirmed) or "None.\n"))
    print(f"\n{len(chosen)} files in {out}; {len(unconfirmed)} not confirmed; {len(problems)} sheet rows look mistyped.")
    print(f"See {out / 'sheet_report.md'}. Then: python eval/run_eval.py --testset \"{out}\"" +
          (f" --company {args.company}" if args.company else ""))

if __name__ == "__main__":
    main()
