"""Company profiles: who "we" are on the invoices. One JSON file per client company in companies/.

The active company is chosen by the environment variable INVOICE_DESK_COMPANY (a name from companies/ or a path to
a .json file); without it, the only profile in companies/ is used. See companies/README.md for the fields.
"""
import json, os, re, unicodedata
from dataclasses import dataclass, field
from pathlib import Path

FOLDER = Path(__file__).parent / "companies"

# legal forms are left out when names are compared: "TDS s.r.o." and "TDS, spol. s r.o." are the same company
LEGAL_FORMS = re.compile(r"\b(?:spol s r o|s r o|sro|sp z o o|v o s|k s|a s|z s|s p|gmbh|ag|kg|kft|zrt|bt|ltd|limited|"
                         r"inc|llc|bv|nv|sa|sas|sarl|spa|srl|se|oy|ab|as)\b")
# letters OCR mixes up at the start of a stamp ("DF 12/25" read as "JF 12/25")
OCR_LOOKALIKE = {"D": "DJ", "O": "O0", "I": "I1l", "S": "S5", "B": "B8"}

def fold(s):
    """lower case, no accents, only letters and digits separated by single spaces"""
    s = "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())

def core_name(s):
    """a company name without its legal form: 'TDS, s.r.o.' -> 'tds'"""
    return " ".join(LEGAL_FORMS.sub(" ", fold(s)).split())

@dataclass
class Company:
    name: str
    aliases: list = field(default_factory=list)  # other spellings that appear on invoices
    ico: str = ""
    dic: str = ""
    ic_dph: str = ""
    ibans: list = field(default_factory=list)
    country: str = "SK"
    home_currency: str = "EUR"
    # the company's own numbering stamped on received invoices: "DF" for "DF 1234/25", or a list of series
    # (["DF", "DPF", "DD"]: invoices, advance invoices, credit notes)
    stamp_prefix: str | list = ""
    # the company's own job numbers (číslo zákazky), as a regular expression: "\\d{3}-\\d{5}|\\d{5}" for 099-25001 or
    # 26122. Only numbers of this form are taken: a supplier's own job numbers mean nothing in our books
    job_pattern: str = ""
    online_checks: dict = field(default_factory=dict)  # registers, vies, exchange_rates: true/false
    # when an invoice prints no supply or delivery date (advance invoices), book it on the issue date
    supply_from_issue: bool = True
    credit_notes_negative: bool = True  # credit notes (dobropisy) are kept with negative amounts
    export_columns: list = field(default_factory=list)  # empty: the default layout
    source: str = ""

    @property
    def ids(self):
        """every form in which our IDs can be printed; never the partner's"""
        out = set()
        for v in (self.ico, self.dic, self.ic_dph, *self.ibans):
            v = re.sub(r"\s", "", v or "").upper()
            if v:
                out.add(v)
        if self.dic:  # a VAT ID is the country code + DIČ (SK) or + IČO (CZ)
            out.add(self.country.upper() + self.dic)
        if self.ico and self.country.upper() == "CZ":
            out.add("CZ" + self.ico)
        return out

    @property
    def names(self):
        return [n for n in {core_name(x) for x in [self.name, *self.aliases]} if n]

    def is_us(self, name):
        """True when a name is our company: one of our names appears in it as whole words"""
        f = core_name(name)
        return bool(f) and any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", f) for n in self.names)

    def online(self, what):
        return bool(self.online_checks.get(what))

    @property
    def stamp_example(self):
        ps = sorted(self.stamp_prefixes, key=len)
        return " / ".join(f"{p} 1234/25" for p in ps)

    @property
    def stamp_prefixes(self):
        """the stamp series, longest first, so "DPF" is tried before "DF\""""
        p = self.stamp_prefix
        return sorted({x.strip() for x in ([p] if isinstance(p, str) else p or []) if x and x.strip()},
                      key=lambda x: (-len(x), x))

    def is_job(self, v):
        """a job number of ours: matches job_pattern (any value when the profile sets none)"""
        v = re.sub(r"\s", "", str(v or ""))
        return bool(v) and (not self.job_pattern or re.fullmatch(self.job_pattern, v) is not None)

    def stamp_regexes(self):
        """(exact, as OCR reads it) patterns of our registration stamp, or (None, None) without one"""
        ps = self.stamp_prefixes
        if not ps:
            return None, None
        alt = "|".join(re.escape(p) for p in ps)
        exact = re.compile(rf"(?:{alt})\d{{2,5}}(?:[/-]\d{{2}})?", re.I)  # matched against text without spaces
        ocr_alt = "|".join(r"\s?".join(f"[{OCR_LOOKALIKE.get(c.upper(), c.upper())}]" if c.isalpha() else re.escape(c)
                                       for c in p) for p in ps)
        ocr = re.compile(rf"(?<![A-Za-y])(?:{ocr_alt})\s*[-.]?\s*\d{{2,5}}(?:\s*[/|\\Il1-]?\s*\d{{2}})?(?!\d)")
        return exact, ocr

def load(name=None):
    name = name or os.environ.get("INVOICE_DESK_COMPANY", "").strip()
    if name:
        path = Path(name) if name.lower().endswith(".json") else FOLDER / f"{name}.json"
    else:
        found = sorted(p for p in FOLDER.glob("*.json") if not p.name.startswith("_"))
        if len(found) != 1:
            raise RuntimeError(f"{len(found)} company profiles in {FOLDER}: set INVOICE_DESK_COMPANY to choose one")
        path = found[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    known = Company.__dataclass_fields__
    unknown = set(data) - set(known) - {"_comment"}
    if unknown:
        raise ValueError(f"{path.name}: unknown settings {', '.join(sorted(unknown))}")
    return Company(**{k: v for k, v in data.items() if k in known}, source=str(path))
