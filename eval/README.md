# Accuracy test

Measures how well Invoice Desk reads invoices, so that every change to OCR, the prompt or the checks can be judged by
numbers instead of impressions.

## The number that matters

**Wrong and not flagged**: a value that is wrong *and* the review screen did not mark it. That is the error that ends
up in the bookkeeping. The goal is 0. A wrong value that *is* flagged costs a person a few seconds.

The report also counts **false alarms** (correct values that were flagged). Too many of them, and people stop reading
the warnings.

## 1. Put the invoices in `testset/`

```
testset/
  invoices/        all the files: PDF, JPG, PNG, TIFF... (subfolders are fine)
  expected.xlsx    or expected.csv: the correct values
```

Use as many different kinds as you can: digital PDFs, scans, phone photos, multi-page invoices, Czech ones, foreign
currencies, invoices without VAT, reverse charge, credit notes (dobropis), advance invoices (zálohová faktúra),
receipts, handwritten notes, stamps. 30 to 100 files is a good start. Rare kinds matter more than many of the same.

## 2. The correct values

**Easiest: your existing Excel sheet.** If the invoices are in a sheet you filled in by hand (like "tuzemské
dodávateľské faktúry"), the test can match the sheet's rows to the files by itself:

```
python eval/run_eval.py --bootstrap "path\to\sheet.xlsx"
```

That writes `testset/expected_draft.csv` with a `file` column. Check the matches (a score of 6 or more is a sure match),
fill in the rows it could not match, and save it as `testset/expected.csv`.

**Or by hand:** one row per file, a column `file` with the file name, and a column per field. Column names may be the
field keys or the names the app uses, in English or Slovak:

| file | Číslo faktúry | Dodávateľ | Zdaniteľné plnenie | Splatnosť | Suma bez DPH | DPH | Suma s DPH |
|---|---|---|---|---|---|---|---|
| 2025-11 Stavmat.pdf | 2025104 | Stavmat s.r.o. | 01.11.2025 | 17.11.2025 | 1091,93 | 251,14 | 1343,07 |

An empty cell is not graded. A `-` means "this field must be empty". Other columns the test understands:
`partner_ico`, `partner_dic`, `partner_ic_dph`, `partner_iban`, `variable_symbol`, `issue_date`, `delivery_date`,
`currency`, `direction` (incoming/outgoing), `doc_type` (invoice, credit_note, advance_invoice, proforma, receipt).

## 3. Run it

```
python eval/run_eval.py                         # everything in testset/
python eval/run_eval.py --only stavmat          # only files whose name contains "stavmat"
python eval/run_eval.py --name "prompt v2"      # a label for this run
python eval/run_eval.py --model gemma4:12b-it-qat --name "12b"   # compare another model
python eval/run_eval.py --vision --name vision  # also show Gemma the page images
```

The report is printed and saved in `eval/results/<time>/report.md`, with a comparison to the previous run.
`eval/explore.ipynb` (open it in VS Code) shows the results as tables and charts, and what Gemma saw for any file.

OCR results are cached in `eval/cache/`, so a second run only asks Gemma again (a few seconds per invoice). The cache
is renewed by itself when the reading code changes.

## Self-test

`eval/selftest/` holds four made-up invoices (`python eval/make_selftest.py` rebuilds them). They check that the
whole chain works; they say nothing about accuracy on real invoices.

```
python eval/run_eval.py --testset eval/selftest --name selftest
```

## Privacy

`testset/`, `eval/cache/` and `eval/results/` contain real invoice data. Keep them out of Git and out of Docker images.
