"""Builds eval/selftest/: four made-up invoices (fictional companies, IDs made up to pass their checksums) and their
expected.csv. They test that the whole chain runs (PDF text layer, OCR, a sideways scan, a credit note, two VAT rates);
they say nothing about accuracy on real invoices.

    python eval/make_selftest.py
    python eval/run_eval.py --testset eval/selftest --name selftest
"""
import csv, sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import company as C  # noqa: E402

OUT = HERE / "selftest"
US = C.load()
plt.rcParams.update({"pdf.fonttype": 42, "font.family": "DejaVu Sans"})  # real text in the PDF, with diacritics

def us_block(x, y, role):
    return [(x, y, role, 9, "bold"), (x, y - 0.018, US.name, 10, "normal"),
            (x, y - 0.036, f"IČO: {US.ico}   DIČ: {US.dic}", 9, "normal"), (x, y - 0.054, f"IČ DPH: {US.ic_dph}", 9, "normal")]

INVOICES = [
    {"file": "01_digital.pdf", "kind": "pdf", "lines": [
        (0.06, 0.95, "FAKTÚRA - DAŇOVÝ DOKLAD č. 2025104", 15, "bold"),
        (0.06, 0.89, "Dodávateľ:", 9, "bold"), (0.06, 0.872, "Alfa Testovacia s.r.o.", 10, "normal"),
        (0.06, 0.854, "Hlavná 12, 811 01 Bratislava", 9, "normal"),
        (0.06, 0.836, "IČO: 51 234 564   DIČ: 2120000003", 9, "normal"), (0.06, 0.818, "IČ DPH: SK2120000003", 9, "normal"),
        *us_block(0.55, 0.89, "Odberateľ:"),
        (0.06, 0.76, "Dátum vystavenia: 03.11.2025", 9, "normal"), (0.06, 0.742, "Dátum splatnosti: 17.11.2025", 9, "normal"),
        (0.55, 0.76, "Dátum dodania: 01.11.2025", 9, "normal"), (0.55, 0.742, "Variabilný symbol: 2025104", 9, "normal"),
        (0.06, 0.70, "IBAN: SK59 1100 0000 0029 1234 5678", 9, "normal"),
        (0.06, 0.64, "Položka", 9, "bold"), (0.55, 0.64, "Množstvo", 9, "bold"), (0.80, 0.64, "Spolu bez DPH", 9, "bold"),
        (0.06, 0.62, "Montáž vzduchotechniky", 9, "normal"), (0.55, 0.62, "1 ks", 9, "normal"), (0.80, 0.62, "1 091,93", 9, "normal"),
        (0.06, 0.55, "Sadzba DPH", 9, "bold"), (0.30, 0.55, "Základ", 9, "bold"), (0.50, 0.55, "DPH", 9, "bold"),
        (0.06, 0.532, "23 %", 9, "normal"), (0.30, 0.532, "1 091,93", 9, "normal"), (0.50, 0.532, "251,14", 9, "normal"),
        (0.55, 0.47, "Celkom k úhrade:  1 343,07 €", 12, "bold"),
        (0.70, 0.30, "DF 0085/25", 14, "bold"),  # our registration stamp: must never become the invoice number
    ], "expected": {"direction": "incoming", "invoice_number": "2025104", "partner_name": "Alfa Testovacia s.r.o.",
                    "supply_date": "01.11.2025", "delivery_date": "01.11.2025", "due_date": "17.11.2025",
                    "total_without_vat": "1091.93", "vat_amount": "251.14", "total_amount": "1343.07",
                    "partner_ico": "51234564", "partner_ic_dph": "SK2120000003", "partner_iban": "SK5911000000002912345678",
                    "issue_date": "03.11.2025", "variable_symbol": "2025104", "doc_type": "invoice"}},
    {"file": "02_scan_two_rates.png", "kind": "scan", "lines": [
        (0.06, 0.95, "Faktúra číslo: FV-2025/0457", 15, "bold"),
        (0.06, 0.89, "Dodávateľ:", 9, "bold"), (0.06, 0.872, "Beta Servis s.r.o.", 10, "normal"),
        (0.06, 0.854, "IČO: 51234572   DIČ: 2120000014", 9, "normal"), (0.06, 0.836, "IČ DPH: SK2120000014", 9, "normal"),
        *us_block(0.55, 0.89, "Odberateľ:"),
        (0.06, 0.77, "Dátum vystavenia", 9, "bold"), (0.30, 0.77, "Dátum vzniku daňovej povinnosti", 9, "bold"),
        (0.70, 0.77, "Dátum splatnosti", 9, "bold"),
        (0.06, 0.752, "15.10.2025", 9, "normal"), (0.30, 0.752, "14.10.2025", 9, "normal"), (0.70, 0.752, "29.10.2025", 9, "normal"),
        (0.06, 0.71, "Účet: SK61 0900 0000 0050 1234 5671     VS: 20250457", 9, "normal"),
        (0.06, 0.60, "Rekapitulácia DPH", 9, "bold"), (0.30, 0.60, "Základ", 9, "bold"), (0.50, 0.60, "DPH", 9, "bold"),
        (0.06, 0.582, "23 %", 9, "normal"), (0.30, 0.582, "200,00", 9, "normal"), (0.50, 0.582, "46,00", 9, "normal"),
        (0.06, 0.564, "5 %", 9, "normal"), (0.30, 0.564, "100,00", 9, "normal"), (0.50, 0.564, "5,00", 9, "normal"),
        (0.06, 0.546, "Spolu", 9, "bold"), (0.30, 0.546, "300,00", 9, "normal"), (0.50, 0.546, "51,00", 9, "normal"),
        (0.55, 0.49, "Suma na úhradu: 351,00 EUR", 12, "bold"),
    ], "expected": {"direction": "incoming", "invoice_number": "FV-2025/0457", "partner_name": "Beta Servis s.r.o.",
                    "supply_date": "14.10.2025", "due_date": "29.10.2025", "total_without_vat": "300.00",
                    "vat_amount": "51.00", "total_amount": "351.00", "partner_ico": "51234572",
                    "partner_ic_dph": "SK2120000014", "partner_iban": "SK6109000000005012345671",
                    "issue_date": "15.10.2025", "variable_symbol": "20250457", "doc_type": "invoice"}},
    {"file": "03_sideways_no_vat.png", "kind": "sideways", "lines": [
        (0.06, 0.95, "Faktúra č. 7/2025", 15, "bold"),
        (0.06, 0.89, "Dodávateľ:", 9, "bold"), (0.06, 0.872, "Gama Remeslá s.r.o.", 10, "normal"),
        (0.06, 0.854, "IČO: 51234581", 9, "normal"), (0.06, 0.836, "Nie sme platiteľ DPH.", 9, "normal"),
        *us_block(0.55, 0.89, "Odberateľ:"),
        (0.06, 0.77, "Dátum vystavenia: 05.09.2025", 9, "normal"), (0.06, 0.752, "Dátum dodania: 04.09.2025", 9, "normal"),
        (0.06, 0.734, "Dátum splatnosti: 19.09.2025", 9, "normal"),
        (0.06, 0.68, "Oprava strechy skladu", 9, "normal"), (0.80, 0.68, "480,00", 9, "normal"),
        (0.55, 0.60, "Celkom k úhrade: 480,00 €", 12, "bold"),
    ], "expected": {"direction": "incoming", "invoice_number": "7/2025", "partner_name": "Gama Remeslá s.r.o.",
                    "supply_date": "04.09.2025", "due_date": "19.09.2025", "total_without_vat": "480.00",
                    "vat_amount": "0", "total_amount": "480.00", "partner_ico": "51234581", "issue_date": "05.09.2025",
                    "doc_type": "invoice"}},
    {"file": "04_credit_note.png", "kind": "scan", "lines": [
        (0.06, 0.95, "DOBROPIS - opravný daňový doklad č. D2025/012", 14, "bold"),
        (0.06, 0.92, "k faktúre č. 2025104", 9, "normal"),
        (0.06, 0.87, "Dodávateľ:", 9, "bold"), (0.06, 0.852, "Alfa Testovacia s.r.o.", 10, "normal"),
        (0.06, 0.834, "IČO: 51234564   IČ DPH: SK2120000003", 9, "normal"),
        *us_block(0.55, 0.87, "Odberateľ:"),
        (0.06, 0.77, "Dátum vystavenia: 20.11.2025", 9, "normal"), (0.06, 0.752, "Dátum dodania: 20.11.2025", 9, "normal"),
        (0.06, 0.734, "Dátum splatnosti: 04.12.2025", 9, "normal"),
        (0.06, 0.68, "Zľava za oneskorenú montáž", 9, "normal"),
        (0.06, 0.62, "Sadzba", 9, "bold"), (0.30, 0.62, "Základ", 9, "bold"), (0.50, 0.62, "DPH", 9, "bold"),
        (0.06, 0.602, "23 %", 9, "normal"), (0.30, 0.602, "-100,00", 9, "normal"), (0.50, 0.602, "-23,00", 9, "normal"),
        (0.55, 0.55, "Celkom: -123,00 €", 12, "bold"),
    ], "expected": {"direction": "incoming", "invoice_number": "D2025/012", "partner_name": "Alfa Testovacia s.r.o.",
                    "supply_date": "20.11.2025", "due_date": "04.12.2025", "total_without_vat": "-100.00",
                    "vat_amount": "-23.00", "total_amount": "-123.00", "partner_ico": "51234564",
                    "issue_date": "20.11.2025", "doc_type": "credit_note"}},
]

def draw(inv):
    fig = plt.figure(figsize=(8.27, 11.69))
    for x, y, s, size, weight in inv["lines"]:
        fig.text(x, y, s, fontsize=size, fontweight=weight)
    return fig

def as_scan(fig, turn=0):
    fig.canvas.draw()
    img = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[:, :, :3]).convert("L")
    img = img.rotate(0.6, resample=Image.BICUBIC, fillcolor=255, expand=False)  # a little skew, like a scanner
    img = img.filter(ImageFilter.GaussianBlur(0.5))
    noise = np.random.default_rng(1).normal(0, 6, (img.height, img.width))
    img = Image.fromarray(np.clip(np.asarray(img, dtype=float) + noise, 0, 255).astype("uint8"))
    return img.rotate(90, expand=True) if turn else img

def main():
    (OUT / "invoices").mkdir(parents=True, exist_ok=True)
    keys = sorted({k for inv in INVOICES for k in inv["expected"]})
    for inv in INVOICES:
        fig = draw(inv)
        path = OUT / "invoices" / inv["file"]
        if inv["kind"] == "pdf":
            fig.savefig(path)
        else:
            fig.set_dpi(200)
            as_scan(fig, turn=inv["kind"] == "sideways").save(path)
        plt.close(fig)
    with (OUT / "expected.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["file", *keys])
        for inv in INVOICES:
            w.writerow([inv["file"], *[inv["expected"].get(k, "") for k in keys]])
    print(f"Wrote {len(INVOICES)} invoices and expected.csv to {OUT}")

if __name__ == "__main__":
    main()
