"""Invoice Desk: desktop app for importing, extracting and reviewing invoices.

Start with the "Invoice Desk" shortcut, or:  pythonw app.py   (add --debug for developer tools)
"""
import ctypes, faulthandler, json, os, queue, sys, threading, time
from datetime import date
from pathlib import Path

from store import DATA, SUPPORTED, Store

if sys.stdout is None:  # pythonw has no console: keep library output in a log file instead of crashing
    DATA.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(DATA / "app.log", "a", encoding="utf-8", buffering=1)
faulthandler.enable(sys.stderr)  # if a native library (pdfium, Paddle) crashes the app, the reason ends up in app.log

import httpx
import webview
from webview.dom import DOMEventHandler

import pipeline as P

ROOT = Path(__file__).parent
UI = ROOT / "ui" / "index.html"
ICON = ROOT / "ui" / "icon.ico"
PAGES = DATA / "pages"  # cached page images for the viewer

class Worker(threading.Thread):
    """Processes imported invoices one at a time (OCR and Gemma share one GPU)."""

    def __init__(self, store):
        super().__init__(daemon=True)
        self.store = store
        self.jobs = queue.Queue()
        self.state = "starting"
        self.current = None

    def run(self):
        for inv_id in self.store.pending():  # resume what was left when the app was closed
            self.jobs.put(inv_id)
        self.state = "loading"
        try:
            P.warm_up()
        except Exception as e:
            print("warm-up failed:", e)
        self.state = "ready"
        while True:
            inv_id = self.jobs.get()
            self.current = inv_id
            try:
                self.process(inv_id)
            except httpx.HTTPError as e:
                self.store.set_status(inv_id, "error", f"ollama|{e}")  # the interface words "ollama|" in its language
            except Exception as e:
                self.store.set_status(inv_id, "error", f"{type(e).__name__}: {e}")
            finally:
                self.current = None

    def process(self, inv_id):
        rec = self.store.get(inv_id)
        if rec is None:
            return
        self.store.set_status(inv_id, "processing")
        res = P.extract(self.store.path(rec), history=self.store.partner_history)
        self.store.save_result(inv_id, res["doc"], res["fields"], res["notes"], res["t_read"], res["t_llm"])

class Api:
    """Functions the interface calls (window.pywebview.api.*). Each call runs in its own thread."""

    def __init__(self, store, worker):
        self._store, self._worker, self._window = store, worker, None

    def schema(self):
        return {"fields": P.FIELDS, "our_company": P.COMPANY.name, "home_currency": P.COMPANY.home_currency,
                "model": P.LLM_MODEL}

    def health(self):
        if self._store.excel_error is not None:
            self._store.sync_excel()
        return {**P.ollama_status(), "excel_error": self._store.excel_error, "worker": self._worker.state, "current": self._worker.current,
                "queued": self._worker.jobs.qsize()}

    def invoices(self):
        return self._store.summaries()

    def get(self, inv_id):
        rec = self._store.get(inv_id)
        if rec:
            rec["locations"] = self._store.locations(rec)
            rec["confidence"] = P.confidence(rec["fields"], rec["text"] or "", rec["warnings"]) if rec["fields"] else {}
        return rec

    def page(self, inv_id, n):
        """File URL of page n's image, rendered once and cached."""
        out = PAGES / f"{inv_id}_{n}.webp"
        if not out.exists():
            PAGES.mkdir(parents=True, exist_ok=True)
            img = P.render_preview(self._store.path(self._store.get(inv_id)), n)
            tmp = out.with_suffix(f".{threading.get_ident()}.tmp")  # two calls may render the same page at once
            img.save(tmp, "WEBP", quality=88)
            os.replace(tmp, out)
        return out.as_uri()

    def update(self, inv_id, values):
        self._store.update_fields(inv_id, values)
        return self.get(inv_id)

    def set_status(self, inv_id, status):
        if status in ("approved", "review"):
            self._store.set_status(inv_id, status)
        return self.get(inv_id)

    def reprocess(self, inv_id):
        self._store.requeue(inv_id)
        self._worker.jobs.put(inv_id)

    def delete(self, inv_id):
        self._store.delete(inv_id)
        for f in PAGES.glob(f"{inv_id}_*.webp"):
            f.unlink(missing_ok=True)

    def import_paths(self, paths):
        files = []
        for p in map(Path, paths):
            if p.is_dir():
                files += sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in SUPPORTED)
            elif p.is_file():
                files.append(p)
        results = []
        for f in files:
            status, inv_id = self._store.import_file(f)
            if status == "added":
                self._worker.jobs.put(inv_id)
            results.append({"name": f.name, "status": status, "id": inv_id})
        return results

    def choose_files(self):
        picked = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True,
            file_types=("Invoices (*.pdf;*.jpg;*.jpeg;*.png;*.tif;*.tiff;*.webp;*.bmp)", "All files (*.*)"))
        return self.import_paths(picked or [])

    def choose_folder(self):
        picked = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return self.import_paths(picked or [])

    def stats(self, year, include_review):
        return self._store.stats(year, include_review)

    def export(self, which, lang="en", direction="incoming"):
        statuses = ("approved",) if which == "approved" else ("approved", "review")
        name = {"incoming": "Dodávateľské faktúry", "outgoing": "Odberateľské faktúry"}.get(direction, "Faktúry") \
            if lang == "sk" else {"incoming": "Supplier invoices", "outgoing": "Customer invoices"}.get(direction, "Invoices")
        name = f"{name} {date.today()}.xlsx"
        target = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                                 file_types=("Excel (*.xlsx)",))
        if not target:
            return None
        target = target if isinstance(target, str) else target[0]
        if not target.lower().endswith(".xlsx"):
            target += ".xlsx"
        return {"path": target, "count": self._store.export_xlsx(target, statuses, lang, direction)}

    def open_file(self, path):
        os.startfile(path)

    def open_original(self, inv_id):
        os.startfile(self._store.path(self._store.get(inv_id)))

def make_icon():
    if ICON.exists():
        return
    from PIL import Image, ImageDraw
    s = 256
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, s - 8, s - 8), radius=56, fill=(42, 120, 214, 255))
    d.rounded_rectangle((70, 46, 178, 206), radius=14, fill=(255, 255, 255, 255))
    for i, w in enumerate((70, 70, 44)):
        d.rounded_rectangle((92, 84 + i * 30, 92 + w, 98 + i * 30), radius=7, fill=(42, 120, 214, 255))
    d.ellipse((146, 146, 226, 226), fill=(12, 163, 12, 255), outline=(42, 120, 214, 255), width=6)
    d.line([(166, 187), (181, 202), (207, 170)], fill="white", width=11, joint="curve")
    img.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

def set_window_icon(window):
    try:  # the WinForms window shows python's icon otherwise
        from System import Action
        from System.Drawing import Icon
        form = window.native
        form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ICON)))))
    except Exception as e:
        print("could not set window icon:", e)

def main():
    store = Store()
    store.recheck_all()  # apply the current checks and VAT rule to invoices imported by an older version
    store.sync_excel()
    worker = Worker(store)
    api = Api(store, worker)
    make_icon()
    try:  # own taskbar group and icon instead of Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TDS.InvoiceDesk")
    except Exception:
        pass
    window = webview.create_window("Invoice Desk", UI.as_uri(), js_api=api, width=1480, height=940,
                                   min_size=(1100, 700), background_color="#f3f3f0",
                                   hidden="--smoke-test" in sys.argv)
    api._window = window
    bound = []

    def on_drop(e):
        paths = [f.get("pywebviewFullPath") for f in e.get("dataTransfer", {}).get("files", [])]
        results = api.import_paths([p for p in paths if p])
        window.evaluate_js(f"window.onImported && window.onImported({json.dumps(results)})")

    def on_loaded():
        if bound:
            return
        bound.append(True)
        window.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        set_window_icon(window)
        if "--smoke-test" in sys.argv:  # used to verify the app starts: print what the interface rendered, then quit
            for _ in range(40):
                ok = window.evaluate_js("window.__ready === true")
                if ok:
                    break
                time.sleep(0.25)
            print("SMOKE", json.dumps(window.evaluate_js(
                "({ready: window.__ready === true, nav: document.querySelectorAll('.nav a').length, "
                "title: document.querySelector('h1') && document.querySelector('h1').textContent})")))
            window.destroy()

    window.events.loaded += on_loaded
    worker.start()
    webview.start(debug="--debug" in sys.argv, private_mode=False, storage_path=str(DATA / "webview"),
                  icon=str(ICON))

if __name__ == "__main__":
    main()
