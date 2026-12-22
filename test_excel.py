"""Integration test using the supplied expected extraction results, without OCR or Ollama."""
import csv
import os
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

os.environ.setdefault("INVOICE_DESK_COMPANY", "tds")
from store import Store, P

FIXTURES = Path(__file__).parent / "eval" / "selftest"


class ExcelTest(unittest.TestCase):
    def test_sync(self):
        with TemporaryDirectory() as folder:
            store = Store(folder)
            try:
                self.check_workbook(store)
            finally:
                store.db.close()

    def check_workbook(self, store):
        def rows():
            wb = load_workbook(store.excel_path)
            values = list(wb.active.values)
            wb.close()
            return {r[1]: dict(zip(values[0], r)) for r in values[1:]}

        with (FIXTURES / "expected.csv").open(encoding="utf-8-sig") as src:
            for record in csv.DictReader(src):
                filename = record.pop("file")
                _, key = store.import_file(FIXTURES / "invoices" / filename)
                fields = {k: P.clean_value(k, v) for k, v in record.items()}
                doc = dict(text="", pages=1, source="fixture", items=[])
                store.save_result(key, doc, fields, [], 0, 0)
        data = rows()
        self.assertEqual(len(data), 4)
        self.assertEqual(data[filename]["Suma s DPH"], -123)
        self.assertEqual(data["01_digital.pdf"]["Splatnosť"], datetime(2025, 11, 17))
        self.assertEqual(data[filename]["Stav"], "Na kontrolu")
        store.set_status(key, "approved")
        self.assertEqual(rows()[filename]["Stav"], "Schválená")
        manual = store.folder / "manual.xlsx"
        self.assertEqual(store.export_xlsx(manual), 1)
        self.assertEqual(load_workbook(manual).active.max_column, len(P.EXPORT_COLUMNS))
        before = store.excel_path.read_bytes()
        with patch("store.os.replace", side_effect=PermissionError("locked")):
            store.update_fields(key, {"invoice_number": "000123", "partner_name": "=1+2"})
        self.assertIsNotNone(store.excel_error)
        self.assertEqual(store.excel_path.read_bytes(), before)
        store.sync_excel()
        self.assertIsNone(store.excel_error)
        self.assertEqual(rows()[filename]["Číslo faktúry"], "000123")
        self.assertEqual(len(rows()), 4)
        self.assertFalse(any(c.data_type == "f" for row in load_workbook(store.excel_path).active for c in row))
        store.delete(key)
        self.assertEqual(len(rows()), 3)


if __name__ == "__main__":
    unittest.main()
