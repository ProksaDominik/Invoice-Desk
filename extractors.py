"""Reading values by their printed labels, without the language model.

These readers are a second, independent opinion: when Gemma and a label agree, the value is trusted more; when they
disagree, the review screen asks a person. They only look at text the way it is laid out row by row (pipeline.layout),
and they prefer to find nothing over guessing.
"""
import re
from datetime import date

# ---------- checksums ----------

IBAN_LENGTHS = {"SK": 24, "CZ": 24, "AT": 20, "DE": 22, "HU": 28, "PL": 28, "SE": 24, "SI": 19, "IT": 27,
                "NL": 18, "FR": 27, "GB": 22, "CH": 21, "LU": 20, "BE": 16, "ES": 24, "DK": 18, "HR": 21,
                "RO": 24, "BG": 22, "IE": 22, "PT": 25, "FI": 18, "LT": 20, "LV": 21, "EE": 20, "UA": 29}

def squash(s):
    return re.sub(r"\s", "", str(s or ""))

def iban_valid(iban):
    try:
        return int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1
    except ValueError:
        return False

def find_ibans(text):
    # LLMs garble long digit strings, so IBANs are found by pattern and only kept if the checksum passes
    found = []
    for m in re.finditer(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}", text):
        s = m.group().replace(" ", "")
        n = IBAN_LENGTHS.get(s[:2])
        if n and len(s) >= n and iban_valid(s[:n]) and s[:n] not in found:
            found.append(s[:n])
    return found

def ico_valid(ico):
    # Slovak/Czech IČO: 8 digits, last one is a mod-11 check digit
    if not re.fullmatch(r"\d{8}", ico or ""):
        return False
    r = sum(int(d) * w for d, w in zip(ico, range(8, 1, -1))) % 11
    return int(ico[7]) == (11 - r) % 10

def dic_valid(dic):
    # Slovak DIČ is 10 digits divisible by 11; Czech DIČ/IČ DPH is CZ + IČO (companies) or CZ + birth number
    d = re.sub(r"^(SK|CZ)", "", dic)
    if dic.startswith("CZ") and len(d) == 8:
        return ico_valid(d)
    return bool(re.fullmatch(r"\d{10}", d)) and (int(d) % 11 == 0 or dic.startswith("CZ"))

# ---------- numbers and dates as printed ----------

AMOUNT = re.compile(r"(?<![\d.,])-?\d{1,3}(?:[ . ']\d{3})*(?:[.,]\d{2}|,-|\.-)(?![\d])|(?<![\d.,])-?\d+(?:[.,]\d{2}|,-|\.-)(?![\d])")
DATE = re.compile(r"(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4}|\d{2})(?!\d)")

def parse_amount(s):
    """'1 343,07' '1.343,07' '1,343.07' '69.60' '1098,-' -> float, or None"""
    s = re.sub(r"[\s ']", "", s)
    s = re.sub(r"[.,]-$", "", s)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    else:
        s = s.replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None

def amounts(line):
    return [a for a in (parse_amount(m.group()) for m in AMOUNT.finditer(line)) if a is not None]

def to_iso(d, m, y):
    y = int(y) + (2000 if len(y) == 2 else 0)
    try:
        return date(y, int(m), int(d)).isoformat() if 2000 <= y <= 2099 else None
    except ValueError:
        return None

def dates(segment):
    return [iso for iso in (to_iso(*m.groups()) for m in DATE.finditer(segment)) if iso]

# ---------- labels ----------

DATE_LABELS = {
    "issue_date": r"d[áa]tum\s+vystaveni[ae]|d[áa]tum\s+vyhotoveni[ae]|d[áa]tum\s+fakt[úu]ry|d[áa]tum\s+faktur[áa]cie|datum\s+vystaven[íi]|vystaven[éeáa]?\s+d[ňn]a|dňa\s+vystavenia|"
                  r"issue\s+date|invoice\s+date|date\s+of\s+issue|rechnungsdatum|kelte",
    "due_date": r"d[áa]tum\s+splatnosti|d[áa]tum\s+spla\.|datum\s+splatnosti|splatnos[tť]|splatn[áa]\s+d[ňn]a|due\s+date|payment\s+due|"
                r"f[äa]llig(?:keit|\s+am)|fizet[ée]si\s+hat[áa]rid[őo]",
    "supply_date": r"d[áa]tum\s+(?:uskuto[čc]neni[ae]\s+)?zdanite[ľl]n[ée]ho\s+plneni[ae]|datum\s+(?:uskute[čc]n[ěe]n[íi]\s+)?"
                   r"zdaniteln[ée]ho\s+pln[ěe]n[íi]|\bDUZP\b|\bDUZP\b|d[áa]tum\s+vzniku\s+da[ňn]ovej\s+povinnosti|"
                   r"d[áa]tum\s+vz\.?\s*da[ňn]\.?\s*pov\.?|tax\s+point|date\s+of\s+(?:taxable\s+)?supply|"
                   r"teljes[íi]t[ée]s\s+d[áa]tuma|leistungsdatum|"
                   r"d[áa]tum\s+uskut\.?\s*da[ňn]\.?\s*plnenia|"  # Dátum uskut. daň. plnenia
                   r"d[áa]tum\s+(?:registra\s+)?DPH(?![a-zá-ž])|"  # "Dátum DPH   21.9.2026", "Dátum registra DPH"
                   r"d[áa]tum\s+vzniku\s+da[ňn]ovej\s*$|"  # the label split over two rows: "...daňovej" / "povinnosti: 24.09.2026"
                   r"(?<![a-zá-ž])da[ňnñ]ov[áa]\s+povinnos[tť]",  # "DAŇOVÁ POVINNOSŤ 05.05.2026" (not "daňovej")
    "delivery_date": r"d[áa]tum\s+dodani[ae](?:\s+tovaru|\s+slu[žz]by)?|datum\s+dod[áa]n[íi]|delivery\s+date|"
                     r"lieferdatum|dodan[ée]\s+d[ňn]a|dodanie\s+tovaru(?:\s*/\s*slu[žz]by)?",
}
DATE_LABEL_RE = {k: re.compile(v, re.I) for k, v in DATE_LABELS.items()}

ICO_LABEL = re.compile(r"(?<![A-Za-z])(?:I[ČCĆ]O|I[ČCĆ](?!\s*(?:pre\s*)?DPH)|company\s+id|reg\.?\s*no)\.?\s*[:.]?\s*(\d[\d ]{6,10}\d)", re.I)
DIC_LABEL = re.compile(r"(?<![A-Za-z])DI[ČCĆ]\.?\s*[:.]?\s*((?:SK|CZ)?\s?\d[\d ]{7,11}\d)", re.I)
VAT_LABEL = re.compile(r"(?:I[ČCĆ]\s*(?:pre\s*)?DPH|VAT\s*(?:ID|No\.?|number|reg\.?\s*no\.?)|USt-?IdNr\.?|"
                       r"k[öo]z[öo]ss[ée]gi\s+ad[óo]sz[áa]m)\s*[:.]?\s*([A-Z]{2}\s?[0-9A-Z][0-9A-Z ]{6,13}[0-9A-Z])", re.I)
VAT_ANY = re.compile(r"(?<![A-Z0-9])((?:SK|CZ)\s?\d{8,10})(?![0-9])")
VS_LABEL = re.compile(r"(?:variabiln[ýyí]\s+symbol|var\.?\s*symb(?:ol)?\.?|(?<![A-Za-z])VS)\s*[:.]?\s*(\d{1,10})(?!\d)", re.I)
NUMBER_LABEL = re.compile(
    r"(?:(?:fakt[úu]ra|faktura|da[ňn]ov[ýy]\s+doklad|dobropis|invoice|rechnung)(?:\s*[-–]\s*da[ňn]ov[ýy]\s+doklad)?"
    r"\s*(?:[čc]\.|[čc][íi]slo|cislo|no\.?|nr\.?|number|#)"
    r"|[čc][íi]slo\s+(?:fakt[úu]ry|faktury|dokladu|da[ňn]ov[ée]ho\s+dokladu)|invoice\s+(?:no\.?|number)"
    r"|da[ňn]ov[ýy]\s+doklad\s+k\s+prijatej\s+platbe)"
    r"\s*[:.]?\s*([A-Z0-9][A-Z0-9/\-._]{1,24})", re.I)
TOTAL_LABEL = re.compile(r"spolu\s+(?:k\s+)?[úu]hrad[ea]|celkom\s+(?:k\s+[úu]hrade|s\s+dph)|celkov[áa]\s+(?:fakturovan[áa]\s+)?suma|"
                         r"suma\s+(?:celkom|spolu|s\s+dph|na\s+[úu]hradu)|k\s+[úu]hrad[ěe]|celkem(?:\s+k\s+[úu]hrad[ěe]|\s+s\s+dph)?|"
                         r"total(?:\s+amount)?(?:\s+due)?|amount\s+due|gesamtbetrag|[öo]sszesen", re.I)

DOC_TYPES = [  # looked for in the title area only: the body of a final invoice mentions "zálohová faktúra" when it deducts it
    # the tax document for a received advance payment is booked like an invoice
    ("invoice", re.compile(r"da[ňn]ov[ýy]\s+doklad\s+k\s+prijatej\s+platbe", re.I)),
    ("credit_note", re.compile(r"dobropis|opravn[ýy]\s+da[ňn]ov[ýy]\s+doklad|credit\s+note|gutschrift|storno\s*fakt", re.I)),
    ("proforma", re.compile(r"pro\s*-?\s*forma|predfakt[úu]ra|predbe[žz]n[áa]\s+fakt[úu]ra", re.I)),
    ("advance_invoice", re.compile(r"z[áa]lohov[áa]\s+fakt[úu]r|z[áa]lohov[ýy]\s+list|v[ýy]zva\s+(?:na|k)\s+(?:[úu]hrad|platb)|"
                                   r"advance\s+(?:payment\s+)?invoice|anzahlungsrechnung", re.I)),
    ("receipt", re.compile(r"pokladni[čc]n[ýy]\s+doklad|pokladn[ií]\s+doklad|e-?kasa|[úu][čc]tenka|paragon|"
                           r"(?<![a-z])receipt(?![a-z])", re.I)),
]

def _values(regex, text, clean=squash):
    out = []
    for m in regex.finditer(text):
        v = clean(m.group(1))
        if v and v not in out:
            out.append(v)
    return out

def find_ids(text, ours=()):
    """{'partner_ico': [...], 'partner_dic': [...], 'partner_ic_dph': [...]}: printed next to their labels, checksum
    valid, and not ours"""
    ours = {squash(x).upper() for x in ours}
    icos = [v for v in _values(ICO_LABEL, text) if ico_valid(v) and v not in ours]
    dics = [re.sub(r"^(SK|CZ)", "", v.upper()) for v in _values(DIC_LABEL, text)]
    dics = [v for v in dics if v not in ours and re.fullmatch(r"\d{8,10}", v) and dic_valid(v)]
    vats = [v.upper() for v in _values(VAT_LABEL, text) + _values(VAT_ANY, text)]
    vats = [v for i, v in enumerate(vats) if v not in vats[:i] and v not in ours
            and (not v.startswith(("SK", "CZ")) or dic_valid(v))]
    return {"partner_ico": icos, "partner_dic": dics, "partner_ic_dph": vats}

VS_HEADER = re.compile(r"variabiln[ýyí]\s+symbol|var\.?\s*symb(?:ol)?\.?", re.I)
SYMBOL_HEADER = re.compile(r"(?:variabiln[ýyí]|kon[šs]tantn[ýyí]|[šs]pecifick[ýyí])\s+symbol", re.I)

def find_variable_symbols(text):
    """VS printed after its label, or under it when the label row is a table header:
    'Variabilný symbol   Konštantný symbol   Špecifický symbol' / 'Konečný príjemca :   2026023   0308'.
    Below a header the digits-only cells are taken in the order of the symbol labels (VS, KS, SS)."""
    out = _values(VS_LABEL, text)
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        headers = [m.group() for m in SYMBOL_HEADER.finditer(line)]
        if len(headers) < 2 or VS_LABEL.search(line) or not VS_HEADER.search(headers[0]):
            continue
        cells = [squash(c) for c in re.split(r"\s{3,}", lines[i + 1])]
        digits = [c for c in cells if re.fullmatch(r"\d{1,10}", c)]
        # one number alone under three labels: a 4-digit one starting with 0 is a constant symbol (0308, 0008)
        if 1 <= len(digits) <= len(headers) and not (len(digits) == 1 and re.fullmatch(r"0\d{3}", digits[0])):
            if digits[0] not in out:
                out.append(digits[0])
    return out

# "Číslo zákazky: 099-25001", "zákazka 26122", "na zákazku 26219", "objednávky z.č. 276-26002", "Auftrag Nr. 123"
JOB_LABEL = re.compile(r"(?:[čc][íi]slo\s+z[áa]kazky|[čc]\.\s*z[áa]kazky|z[áa]kazk[ayue](?:\s+[čc]\.|\s+[čc][íi]slo)?|"
                       r"(?<![a-z])z\.\s?[čc]\.|job\s+(?:no\.?|number)|auftrag(?:s-?nummer|\s+nr\.?)?)"
                       r"\s*[:.\-–]?\s*(\d{3}\s[-–]\s\d{5}(?!\d)|[A-Z0-9][A-Z0-9/\-]{2,20})", re.I)  # "z.č.283 - 26002"

def find_job_numbers(text):
    return [v for v in _values(JOB_LABEL, text, lambda s: squash(s).strip(".-/")) if re.search(r"\d", v)]

def find_invoice_numbers(text):
    clean = lambda v: squash(v).strip(".-/")
    out = [v for v in _values(NUMBER_LABEL, text, clean) if re.search(r"\d", v)]
    for head, cell in header_table(text):
        v = clean(cell)
        if NUMBER_HEAD.match(head) and re.fullmatch(r"[A-Z0-9][A-Z0-9/\-._]{1,24}", v, re.I) and re.search(r"\d", v) \
                and not dates(cell) and v not in out:
            out.append(v)
    return out

# a date column whose label we do not know ("Dátum", "Dát. Dod. Tov./služ."): it still takes one date in the row below
DATE_COLUMN = re.compile(r"(?<![a-zá-ž])d[áa]t(?:um|\.)", re.I)

def date_labels(line):
    """[(start, end, field)] of the date labels in a row, in order, without overlaps"""
    found = sorted((m.start(), m.end(), k) for k, rx in DATE_LABEL_RE.items() for m in rx.finditer(line))
    return [f for j, f in enumerate(found) if not any(g[0] <= f[0] < g[1] for g in found[:j])]

def date_columns(line, found):
    """the labels plus the unknown date columns between them: [(start, field or None)]"""
    cols = [(a, k) for a, _, k in found]
    cols += [(m.start(), None) for m in DATE_COLUMN.finditer(line) if not any(a <= m.start() < b for a, b, _ in found)]
    return sorted(cols)

def values_row(lines, i):
    """the dates of the row that holds the values for a row of labels: the next row with dates, at most two rows down,
    unless a row with labels of its own comes first ('Dátum splatnosti:' / 'Dátum dodania: 30.06.2026')"""
    for x in lines[i + 1:i + 3]:
        if date_labels(x):
            return []
        ds = dates(x)
        if ds:
            return ds
    return []

def find_dates(text):
    """{field: [iso dates]} for dates printed after their label on the same row, or in the row below when a row holds
    only labels (table headers)"""
    out = {k: [] for k in DATE_LABELS}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        found = date_labels(line)
        if not found:
            continue
        same_row = []
        for j, (_, end, k) in enumerate(found):
            stop = found[j + 1][0] if j + 1 < len(found) else len(line)
            ds = dates(line[end:stop])
            same_row.append(ds)
            if ds and ds[0] not in out[k]:
                out[k].append(ds[0])
        if not any(same_row):  # "Dátum vystavenia   Dátum splatnosti" / "01.02.2025   15.02.2025"
            cols, below = date_columns(line, found), values_row(lines, i)
            if len(below) == len(cols):
                for (_, k), d in zip(cols, below):
                    if k and d not in out[k]:
                        out[k].append(d)
            elif not below and len(cols) == 1 and i > 0:
                d = date_above(lines[i - 1], line, found[0])
                if d and d not in out[found[0][2]]:
                    out[found[0][2]].append(d)
    return out

def date_above(prev, line, label):
    """OCR put the value one row above its label: '15.05.2026   Email: info@tds.sk' / 'Dátum dodania:'.
    Taken only when the label is alone on its row and the row above starts with a lone date and has no labels."""
    start, end, _ = label
    if line[:start].strip() or line[end:].strip(" :.") or date_labels(prev):
        return None
    first = re.split(r"\s{3,}", prev.strip())[0]
    ds = dates(first)
    return ds[0] if len(ds) == 1 and len(dates(prev)) == 1 and len(first) <= 12 else None

def header_table(text):
    """[(label cell, value cell)] for a row of labels followed by a row of values with as many cells:
    'Dátum faktúry   Dátum dodania tovaru   č. zákazníka   č. faktúry' / '04.09.2026   04.09.2026   4501184800   1442797345'"""
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines[:-1]):
        heads = [c.strip() for c in re.split(r"\s{3,}", line.strip())]
        if len(heads) < 3 or any(re.search(r"\d{3}", h) for h in heads):  # a label row has no numbers in it
            continue
        cells = [c.strip() for c in re.split(r"\s{3,}", lines[i + 1].strip())]
        if len(cells) == len(heads):
            out += list(zip(heads, cells))
        elif len(cells) == len(heads) + 1:  # OCR merged two labels into one cell: the cells after it still line up
            out += list(zip(heads[::-1], cells[::-1]))[:-1]
    return out

def unclear_date_rows(text):
    """date fields whose header row has a different number of dates below it: OCR lost or merged one, so which
    date belongs to which label cannot be told from the text"""
    out = set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        found = date_labels(line)
        cols = date_columns(line, found)
        if not found or len(cols) < 2 or dates(line):
            continue
        below = values_row(lines, i)
        if below and len(below) != len(cols):
            out |= {k for _, _, k in found}
    return out

NUMBER_HEAD = re.compile(r"^(?:[čc]\.?\s*fakt[úu]ry|[čc][íi]slo\s+fakt[úu]ry|fakt[úu]ra\s*[čc]\.?|[čc]\.?\s*dokladu|"
                         r"[čc][íi]slo\s+dokladu|invoice\s+(?:no\.?|number))\s*:?$", re.I)

def find_totals(text):
    """amounts printed on rows labelled as a total / amount to pay (last amount of each row)"""
    out = []
    for line in text.splitlines():
        m = TOTAL_LABEL.search(line)
        if m:
            a = amounts(line[m.end():])
            if a and a[-1] not in out:
                out.append(a[-1])
    return out

# a field label that names other document types, printed on every invoice of some templates (Money S3:
# "Pôvodná faktúra (pri dobropise / ťarchopise):"), so it says nothing about this document's type
TYPE_MENTION = re.compile(r"p[ôo]vodn[áa]\s+fakt[úu]ra[^\n]*|\(?\s*pri\s+dobropis\w*[^\n)]*\)?|\bk\s+dobropisu\b|"
                          r"[ťt]'?archopis\w*", re.I)

def find_doc_type(first_page):
    """document type named in the title area (first rows of the first page), or None"""
    head = TYPE_MENTION.sub(" ", "\n".join(first_page.splitlines()[:15]))
    for kind, rx in DOC_TYPES:
        if rx.search(head):
            return kind
    return None
