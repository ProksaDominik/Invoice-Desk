"""Online checks against public registers, used only when the company profile switches them on.

- Slovak business register RPO (api.statistics.sk) and Czech ARES: official name (and Czech DIČ) for an IČO
- EU VIES: is a VAT ID (IČ DPH) valid, and whose is it
- ECB: exchange rates for invoices in a foreign currency

Answers are cached in data/cache/lookups.json (registers for 30 days, exchange rates for ever), so each partner is
asked about once. A service that does not answer never stops an invoice from being read: the check is just skipped.
"""
import json, os, threading, time
from datetime import date, timedelta
from pathlib import Path

import httpx

DATA = Path(os.environ.get("INVOICE_DESK_DATA", Path(__file__).parent / "data"))
CACHE = DATA / "cache" / "lookups.json"
TIMEOUT = 8
MONTH = 30 * 24 * 3600
_lock = threading.Lock()
_cache = None

def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache = {}
    return _cache

def cached(key, max_age, fetch):
    """fetch() once per max_age seconds; None (service down) is not cached"""
    with _lock:
        hit = _load().get(key)
    if hit and (max_age is None or time.time() - hit["t"] < max_age):
        return hit["v"]
    try:
        value = fetch()
    except (httpx.HTTPError, ValueError, KeyError):
        return hit["v"] if hit else None  # an old answer is better than none
    if value is not None:
        with _lock:
            _load()[key] = {"t": time.time(), "v": value}
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE.with_suffix(".tmp")
            tmp.write_text(json.dumps(_cache, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, CACHE)
    return value

# ---------- business registers ----------

def rpo(ico):
    """Slovak register of legal entities: {'name', 'names', 'country'} or {} when the IČO is not there"""
    def fetch():
        r = httpx.get("https://api.statistics.sk/rpo/v1/search", params={"identifier": ico}, timeout=TIMEOUT)
        r.raise_for_status()
        res = r.json().get("results") or []
        if not res:
            return {}
        names = res[0].get("fullNames") or []
        current = [n["value"] for n in names if not n.get("validTo")] or [n["value"] for n in names[-1:]]
        return {"name": current[0] if current else None, "names": [n["value"] for n in names], "country": "SK"}
    return cached(f"rpo:{ico}", MONTH, fetch)

def ares(ico):
    """Czech register ARES: {'name', 'dic', 'country'} or {} when the IČO is not there"""
    def fetch():
        r = httpx.get(f"https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/{ico}", timeout=TIMEOUT)
        if r.status_code == 404:
            return {}
        r.raise_for_status()
        d = r.json()
        return {"name": d.get("obchodniJmeno"), "names": [d.get("obchodniJmeno")], "dic": d.get("dic"), "country": "CZ"}
    return cached(f"ares:{ico}", MONTH, fetch)

def register(ico, country_hint=None):
    """Look an IČO up in the register of the likely country first (SK and CZ IČOs look the same)."""
    order = [ares, rpo] if country_hint == "CZ" else [rpo, ares]
    for look in order:
        found = look(ico)
        if found:
            return found
    return None

def vies(vat_id):
    """{'valid': bool, 'name': str|None} for an EU VAT ID like SK2020273893, or None if VIES did not answer"""
    vat_id = vat_id.replace(" ", "").upper()
    if len(vat_id) < 4 or not vat_id[:2].isalpha():
        return None
    country = "EL" if vat_id[:2] == "GR" else vat_id[:2]
    def fetch():
        r = httpx.get(f"https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{country}/vat/{vat_id[2:]}",
                      timeout=TIMEOUT)
        r.raise_for_status()
        d = r.json()
        if d.get("userError") not in ("VALID", "INVALID"):  # MS_UNAVAILABLE, TIMEOUT...: ask again next time
            return None
        name = d.get("name")
        return {"valid": bool(d.get("isValid")), "name": None if name in (None, "", "---") else name}
    return cached(f"vies:{vat_id}", MONTH, fetch)

# ---------- exchange rates ----------

def ecb_rate(currency, on):
    """Units of `currency` for 1 EUR from the ECB, the last rate published *before* the date `on` (YYYY-MM-DD).
    Slovak VAT law (§ 26) converts with the ECB rate of the day before the tax liability arises.
    Returns (rate, rate_date) or None."""
    currency = currency.upper()
    if currency == "EUR":
        return 1.0, on
    day = date.fromisoformat(on)
    start, end = (day - timedelta(days=10)).isoformat(), (day - timedelta(days=1)).isoformat()
    def fetch():
        r = httpx.get(f"https://data-api.ecb.europa.eu/service/data/EXR/D.{currency}.EUR.SP00.A",
                      params={"startPeriod": start, "endPeriod": end, "format": "csvdata"}, timeout=TIMEOUT)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        lines = r.text.strip().splitlines()
        head = lines[0].split(",")
        t, v = head.index("TIME_PERIOD"), head.index("OBS_VALUE")
        rows = [(l.split(",")[t], float(l.split(",")[v])) for l in lines[1:] if l.split(",")[v]]
        return [rows[-1][1], rows[-1][0]] if rows else None
    found = cached(f"ecb:{currency}:{on}", None, fetch)
    return tuple(found) if found else None

def convert(amount, currency, home, on):
    """amount in `currency` -> (amount in `home`, rate as 'units of currency per 1 home', rate date) or None"""
    a, b = ecb_rate(currency, on), ecb_rate(home, on)
    if not a or not b:
        return None
    rate = a[0] / b[0]
    return round(amount / rate, 2), round(rate, 6), a[1]
