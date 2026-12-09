"""Accuracy test: run the pipeline on a folder of invoices and compare every field with the correct values.

    python eval/run_eval.py                          # testset/ next to the app
    python eval/run_eval.py --testset path --name gemma12b --model gemma4:12b-it-qat
    python eval/run_eval.py --bootstrap "my sheet.xlsx"   # draft expected.csv from a filled-in Excel sheet

A test set is a folder with
    invoices/       the files (PDF, JPG, PNG, ...; subfolders are fine)
    expected.csv    or expected.xlsx: one row per file, a column "file" (path inside invoices/) and one column per
                    field. Column names may be field keys (invoice_number), or the English or Slovak names the app
                    uses (Číslo faktúry, Suma s DPH v €, Dodávateľ...). An empty cell is not graded; "-" means
                    "this field must be empty".

The number that matters most is "wrong and not flagged": a wrong value that the review screen did not mark.
Results go to eval/results/<time>[-name]/: report.md, results.csv (one row per file and field), summary.json.
OCR is cached in eval/cache/, so a change to the prompt or the checks only re-runs Gemma.
"""
import argparse, csv, difflib, hashlib, inspect, json, os, re, sys, time, traceback
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("INVOICE_DESK_DATA", str(ROOT / "data"))

import company as C  # noqa: E402
import extractors as X  # noqa: E402

HERE = Path(__file__).resolve().parent
SUPPORTED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
FILE_HEADERS = {"file", "filename", "subor", "nazov suboru", "soubor"}
PARTNER_HEADERS = {"odberatel", "customer", "partner", "dodavatel", "supplier"}
ID_LIKE = {"invoice_number", "variable_symbol", "partner_ico", "partner_dic", "partner_ic_dph", "partner_iban"}

# ---------- reading the expected values ----------

def header_map(P):
    """folded column name -> field key"""
    m = {}
    for fd in P.FIELDS:
        for name in (fd["key"], fd.get("label"), fd.get("sk"), fd.get("export"), fd.get("sk_export")):
            if name:
                m[C.fold(name)] = fd["key"]
    for h in PARTNER_HEADERS:
        m[h] = "partner_name"
    return m

def load_expected(path, P):
    import pandas as pd
    df = pd.read_excel(path, dtype=object) if path.suffix.lower() in (".xlsx", ".xlsm", ".xls") else \
        pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    hm = header_map(P)
    cols, file_col = {}, None
    for c in df.columns:
        f = C.fold(c)
        if f in FILE_HEADERS:
            file_col = c
        elif f in hm:
            cols[c] = hm[f]
    if file_col is None:
        raise SystemExit(f"{path.name} has no 'file' column. Run with --bootstrap to draft one from your sheet.")
    rows = {}
    for _, r in df.iterrows():
        name = str(r[file_col] or "").strip()
        if name and name.lower() != "nan":
            rows[name.replace("\\", "/")] = {k: r[c] for c, k in cols.items()}
    return rows, sorted(set(cols.values()))

def blank(v):
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip()) or str(v) == "NaT"

def norm_expected(key, v, P):
    """an expected cell -> the value the pipeline would produce; '-' means must be empty"""
    if isinstance(v, str) and v.strip() == "-":
        return None
    t = P.FIELD[key].get("type")
    if t == "date":
        if isinstance(v, (datetime, date)):
            return v.strftime("%Y-%m-%d")
        ds = X.dates(str(v))
        return ds[0] if ds else (str(v)[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", str(v)) else str(v))
    if t == "number":
        if isinstance(v, (int, float)):
            return round(float(v), 2)
        a = X.parse_amount(str(v).replace("€", "").strip())
        return a if a is not None else str(v)
    if isinstance(v, float) and v == int(v):  # 2025104.0 from Excel
        v = int(v)
    s = str(v).strip()
    if key == "currency":
        return s.upper().replace("€", "EUR")
    if key in ("direction", "doc_type"):
        return s.lower()
    return s

def compare(key, want, got, P):
    """'correct', 'close' (names that differ only a little) or 'wrong'"""
    if want is None:
        return "correct" if got in (None, "") else "wrong"
    if got in (None, ""):
        return "wrong"
    t = P.FIELD[key].get("type")
    if t == "number":
        return "correct" if isinstance(got, (int, float)) and isinstance(want, float) and abs(got - want) < 0.005 else "wrong"
    if key in ID_LIKE:
        return "correct" if P.same_id(want, got) else "wrong"
    if key == "partner_name":
        a, b = C.core_name(want), C.core_name(got)
        if a == b:
            return "correct"
        return "close" if difflib.SequenceMatcher(None, a, b).ratio() >= 0.85 or (a and b and (a in b or b in a)) else "wrong"
    if t == "date":
        return "correct" if str(want) == str(got) else "wrong"
    return "correct" if C.fold(want) == C.fold(got) else "wrong"

# ---------- running the pipeline ----------

def reader_version(P):
    """changes whenever the reading code changes, so cached OCR is only reused while it is still valid"""
    src = "".join(inspect.getsource(fn) for fn in (P.read_document, P.ocr_page, P.ocr_quality, P.ocr_runs, P.layout,
                                                    P.join_row, P.text_layer_runs, P.load_paddleocr, P.unturn))
    return hashlib.sha1(src.encode()).hexdigest()[:10]

def read_cached(P, path, fresh):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
    cache = HERE / "cache" / f"{sha}-{reader_version(P)}.json"
    if cache.exists() and not fresh:
        return json.loads(cache.read_text(encoding="utf-8")), 0.0, True
    t = time.perf_counter()
    doc = P.read_document(path)
    took = time.perf_counter() - t
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return doc, took, False

def run_files(P, company, files, folder, args):
    out = {}
    for i, path in enumerate(files, 1):
        rel = path.relative_to(folder).as_posix()
        print(f"[{i}/{len(files)}] {rel}", end=" ", flush=True)
        try:
            doc, t_read, hit = read_cached(P, path, args.fresh_ocr)
            res = P.extract(path, company, doc=doc, model=args.model, vision=args.vision)
            res["t_read"] = t_read
            out[rel] = res
            print(f"({'cached OCR' if hit else f'read {t_read:.1f}s'}, Gemma {res['t_llm']:.1f}s)")
        except Exception as e:  # one broken file must not stop the test
            out[rel] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()}
            print("ERROR", out[rel]["error"])
    return out

# ---------- report ----------

def grade(P, expected, graded_keys, results):
    rows = []
    for rel, want_row in expected.items():
        res = results.get(rel)
        for key in graded_keys:
            if key not in P.FIELD or blank(want_row.get(key)):
                continue
            want = norm_expected(key, want_row[key], P)
            if res is None or "error" in res:
                rows.append({"file": rel, "field": key, "expected": want, "got": None, "result": "error",
                             "flagged": False, "confidence": "", "warnings": res["error"] if res else "file not found"})
                continue
            got = res["fields"].get(key)
            msgs = [w for w in res["warnings"] if w["field"] == key]
            conf = res["confidence"].get(key, "")
            rows.append({"file": rel, "field": key, "expected": want, "got": got, "result": compare(key, want, got, P),
                         "flagged": bool(msgs) or conf == "check", "confidence": conf,
                         "warnings": "; ".join(f"{w['code']} {json.dumps(w.get('args', {}), ensure_ascii=False)}"
                                               for w in msgs)})
    return rows

def summarize(P, rows, results, args):
    shown = [fd["key"] for fd in P.FIELDS if not fd.get("hidden")]
    per_field = {}
    for r in rows:
        s = per_field.setdefault(r["field"], {"graded": 0, "correct": 0, "close": 0, "wrong_flagged": 0,
                                              "wrong_unflagged": 0, "false_alarms": 0, "verified": 0,
                                              "verified_wrong": 0, "errors": 0})
        s["graded"] += 1
        if r["result"] == "error":
            s["errors"] += 1
            continue
        ok = r["result"] in ("correct", "close")
        s["correct" if r["result"] == "correct" else "close" if r["result"] == "close" else
          "wrong_flagged" if r["flagged"] else "wrong_unflagged"] += 1
        s["false_alarms"] += ok and r["flagged"]
        s["verified"] += r["confidence"] == "verified"
        s["verified_wrong"] += r["confidence"] == "verified" and not ok
    tot = lambda keys, col: sum(per_field.get(k, {}).get(col, 0) for k in keys)
    files = {r["file"] for r in rows}
    bad_files = {r["file"] for r in rows if r["field"] in shown and r["result"] == "wrong" and not r["flagged"]}
    perfect = {f for f in files if all(r["result"] in ("correct", "close") for r in rows if r["file"] == f and r["field"] in shown)}
    ok = [v for v in results.values() if "error" not in v]
    return {
        "when": datetime.now().isoformat(timespec="seconds"), "name": args.name, "model": args.model or P.LLM_MODEL,
        "vision": bool(args.vision if args.vision is not None else P.VISION), "files": len(results),
        "files_failed": len(results) - len(ok),
        "shown_fields": {"graded": tot(shown, "graded"), "correct": tot(shown, "correct") + tot(shown, "close"),
                         "wrong_unflagged": tot(shown, "wrong_unflagged"), "wrong_flagged": tot(shown, "wrong_flagged"),
                         "false_alarms": tot(shown, "false_alarms"), "verified_wrong": tot(shown, "verified_wrong")},
        "files_all_correct": len(perfect), "files_with_unflagged_error": len(bad_files),
        "avg_seconds": {"read": round(sum(v["t_read"] for v in ok) / max(len(ok), 1), 2),
                        "gemma": round(sum(v["t_llm"] for v in ok) / max(len(ok), 1), 2)},
        "per_field": per_field,
    }

def pct(a, b):
    return f"{100 * a / b:.1f} %" if b else "–"

def report(P, summary, rows, previous):
    s, sf = summary, summary["shown_fields"]
    lines = [f"# Accuracy test {s['when']}" + (f" ({s['name']})" if s["name"] else ""), "",
             f"Model `{s['model']}`, vision {'on' if s['vision'] else 'off'}, {s['files']} files"
             + (f", **{s['files_failed']} failed**" if s["files_failed"] else ""), "",
             "## Fields in the review form", "",
             f"- **Wrong and not flagged: {sf['wrong_unflagged']}** (the goal is 0)",
             f"- Correct: {sf['correct']} of {sf['graded']} ({pct(sf['correct'], sf['graded'])})",
             f"- Wrong but flagged: {sf['wrong_flagged']}",
             f"- False alarms (correct but flagged): {sf['false_alarms']} ({pct(sf['false_alarms'], sf['graded'])} of fields to look at for nothing)",
             f"- Marked verified but wrong: {sf['verified_wrong']} (must stay 0)",
             f"- Files with every field right: {s['files_all_correct']} of {s['files']}; "
             f"files with an unflagged error: {s['files_with_unflagged_error']}",
             f"- Average time per file: reading {s['avg_seconds']['read']} s (0 when cached), Gemma {s['avg_seconds']['gemma']} s", ""]
    if previous:
        p = previous["shown_fields"]
        lines += [f"Compared with {previous['when']}" + (f" ({previous['name']})" if previous.get("name") else "") + ": "
                  f"wrong and not flagged {p['wrong_unflagged']} → {sf['wrong_unflagged']}, "
                  f"correct {p['correct']} → {sf['correct']}, false alarms {p['false_alarms']} → {sf['false_alarms']}", ""]
    lines += ["## Per field", "", "| Field | Graded | Correct | Wrong, flagged | **Wrong, not flagged** | False alarms | Verified |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for fd in P.FIELDS:
        f = s["per_field"].get(fd["key"])
        if f:
            lines.append(f"| {fd['label']}{' (hidden)' if fd.get('hidden') else ''} | {f['graded']} | "
                         f"{f['correct'] + f['close']} ({pct(f['correct'] + f['close'], f['graded'])}) | {f['wrong_flagged']} | "
                         f"**{f['wrong_unflagged']}** | {f['false_alarms']} | {f['verified']}"
                         + (f" ({f['verified_wrong']} wrong!)" if f["verified_wrong"] else "") + " |")
    shown = {fd["key"] for fd in P.FIELDS if not fd.get("hidden")}
    miss = [r for r in rows if r["result"] == "wrong" and not r["flagged"]]
    miss.sort(key=lambda r: (r["field"] not in shown, r["field"], r["file"]))
    lines += ["", "## Wrong and not flagged (fix these first)", ""]
    lines += [f"- `{r['file']}` **{r['field']}**: expected `{r['expected']}`, got `{r['got']}`" for r in miss] or ["None."]
    alarms = [r for r in rows if r["result"] in ("correct", "close") and r["flagged"] and r["field"] in shown]
    lines += ["", "## False alarms", ""]
    lines += [f"- `{r['file']}` {r['field']}: {r['warnings'] or 'confidence: check'}" for r in alarms] or ["None."]
    return "\n".join(lines) + "\n"

# ---------- bootstrap: match a filled-in sheet to the files ----------

def bootstrap(P, company, sheet, folder, files, args):
    import pandas as pd
    df = pd.read_excel(sheet, dtype=object) if sheet.suffix.lower() in (".xlsx", ".xlsm", ".xls") else \
        pd.read_csv(sheet, dtype=str, keep_default_na=False)
    hm = header_map(P)
    cols = {c: hm[C.fold(c)] for c in df.columns if C.fold(c) in hm}
    if not cols:
        raise SystemExit("No known column names in the sheet.")
    print(f"Sheet columns used: {', '.join(f'{c} -> {k}' for c, k in cols.items())}")
    results = run_files(P, company, files, folder, args)
    sheet_rows = [{k: norm_expected(k, r[c], P) for c, k in cols.items() if not blank(r[c])} for _, r in df.iterrows()]
    scores = []
    for i, row in enumerate(sheet_rows):
        for rel, res in results.items():
            if "error" in res:
                continue
            got, s = res["fields"], 0
            s += 3 * (compare("invoice_number", row.get("invoice_number"), got.get("invoice_number"), P) == "correct") \
                if row.get("invoice_number") else 0
            s += 2 * (compare("total_amount", row.get("total_amount"), got.get("total_amount"), P) == "correct") \
                if row.get("total_amount") is not None else 0
            s += (row.get("supply_date") == got.get("supply_date")) if row.get("supply_date") else 0
            s += (compare("partner_name", row.get("partner_name"), got.get("partner_name"), P) != "wrong") \
                if row.get("partner_name") else 0
            if s >= 3:
                scores.append((s, i, rel))
    used_rows, used_files, match = set(), set(), {}
    for s, i, rel in sorted(scores, reverse=True):
        if i not in used_rows and rel not in used_files:
            used_rows.add(i), used_files.add(rel)
            match[i] = (rel, s)
    out = folder.parent / "expected_draft.csv"
    keys = list(dict.fromkeys(cols.values()))
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "match_score", *keys])
        for i, row in enumerate(sheet_rows):
            rel, s = match.get(i, ("", 0))
            w.writerow([rel, s, *[("" if row.get(k) is None else row[k]) for k in keys]])
    print(f"\n{len(match)} of {len(sheet_rows)} rows matched to a file; {len(files) - len(used_files)} files without a row.")
    print(f"Wrote {out}. Check the 'file' column (score 6+ is a sure match), fill in the rest, and save it as expected.csv.")

# ---------- main ----------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", default=str(ROOT / "testset"))
    ap.add_argument("--company", help="company profile (default: INVOICE_DESK_COMPANY or the only one)")
    ap.add_argument("--model", help="Ollama model, e.g. gemma4:12b-it-qat")
    ap.add_argument("--vision", action=argparse.BooleanOptionalAction, default=None, help="send page images to Gemma")
    ap.add_argument("--only", help="only files whose path contains this text")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--name", default="", help="a label for this run, e.g. 'prompt v2'")
    ap.add_argument("--fresh-ocr", action="store_true", help="ignore the OCR cache")
    ap.add_argument("--bootstrap", metavar="SHEET", help="match a filled-in Excel sheet to the files")
    args = ap.parse_args()
    if args.company:
        os.environ["INVOICE_DESK_COMPANY"] = args.company
    import pipeline as P
    company = P.COMPANY
    ts = Path(args.testset)
    folder = ts / "invoices"
    if not folder.is_dir():
        raise SystemExit(f"No folder {folder}. Put the invoices there (see eval/README.md).")
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
    if args.only:
        files = [p for p in files if args.only.lower() in p.relative_to(folder).as_posix().lower()]
    if args.limit:
        files = files[:args.limit]
    print(f"Company {company.name}, model {args.model or P.LLM_MODEL}, {len(files)} files")
    if args.bootstrap:
        return bootstrap(P, company, Path(args.bootstrap), folder, files, args)
    exp_path = next((ts / n for n in ("expected.csv", "expected.xlsx") if (ts / n).exists()), None)
    if exp_path is None:
        raise SystemExit(f"No expected.csv or expected.xlsx in {ts}.")
    expected, graded = load_expected(exp_path, P)
    names = {p.relative_to(folder).as_posix() for p in files}
    expected = {k: v for k, v in expected.items() if k in names}
    missing = sorted(names - set(expected))
    if missing:
        print(f"Not graded (no row in {exp_path.name}): {', '.join(missing[:10])}{' ...' if len(missing) > 10 else ''}")
    files = [p for p in files if p.relative_to(folder).as_posix() in expected]
    results = run_files(P, company, files, folder, args)
    rows = grade(P, expected, graded, results)
    summary = summarize(P, rows, results, args)

    summary["testset"] = str(ts.resolve())
    runs = HERE / "results"
    previous = None
    for old in sorted(runs.glob("*/summary.json"), reverse=True) if runs.exists() else []:
        s = json.loads(old.read_text(encoding="utf-8"))
        if s.get("testset", str((HERE / "selftest").resolve())) == summary["testset"]:  # same invoices only
            previous = s
            break
    out = runs / (datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{re.sub(r'[^A-Za-z0-9._-]+', '_', args.name)}" if args.name else ""))
    out.mkdir(parents=True)
    with (out / "results.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "field", "expected", "got", "result", "flagged", "confidence", "warnings"])
        w.writeheader()
        w.writerows(rows)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "raw.json").write_text(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "doc"} for k, v in results.items()},
                                             ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    text = report(P, summary, rows, previous)
    (out / "report.md").write_text(text, encoding="utf-8")
    print("\n" + text)
    print(f"Saved in {out}")

if __name__ == "__main__":
    main()
