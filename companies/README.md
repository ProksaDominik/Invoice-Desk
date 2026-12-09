# Company profiles

Every client company gets one file here: `<name>.json`, copied from `_template.json`.
The app reads the invoices from that company's point of view: "we" are this company, and the partner is the other party.

Choose the company with the environment variable `INVOICE_DESK_COMPANY` (for example `tds`, or a path to a `.json` file).
If it is not set and there is exactly one profile in this folder, that one is used.

| Setting | Meaning |
|---|---|
| `name` | Company name as it should appear in the app |
| `aliases` | Other spellings printed on invoices, e.g. `["TDS", "T.D.S. Slovakia"]`. Legal forms (s.r.o., a.s., GmbH…) are ignored automatically |
| `ico`, `dic`, `ic_dph` | The company's IDs. They are never accepted as the partner's |
| `ibans` | All of the company's bank accounts |
| `country` | `SK` or `CZ`: decides how VAT IDs are formed and which VAT rates are expected |
| `home_currency` | Currency of the bookkeeping. Invoices in other currencies are converted when `exchange_rates` is on |
| `stamp_prefix` | The company's own numbering stamped on received invoices, e.g. `DF` for "DF 1234/25", or a list of series such as `["DF", "DPF", "DD"]` (invoices, advance invoices, credit notes). Empty if it has none. The stamp is removed before Gemma reads the text, so it is never taken for the invoice number |
| `job_pattern` | The form of the company's own job numbers (číslo zákazky) as a regular expression, e.g. `\d{3}-\d{5}\|\d{5}` for 099-25001 or 26122. Only numbers of this form are taken, because a supplier's own job numbers mean nothing in the company's books. Empty: any printed job number is taken |
| `supply_from_issue` | `true`: an invoice that prints no supply or delivery date (advance invoices) gets its issue date as the supply date, with a note. `false`: the field stays empty |
| `online_checks.registers` | Look the partner's IČO up in the Slovak (RPO) and Czech (ARES) business registers. Sends the partner's IČO to those public services |
| `online_checks.vies` | Check the partner's VAT ID in the EU VIES service. Sends the partner's IČ DPH to the European Commission |
| `online_checks.exchange_rates` | Get the ECB exchange rate for invoices in a foreign currency. Sends only the currency and date |
| `credit_notes_negative` | Keep credit notes (dobropisy) with negative amounts |
| `export_columns` | Excel columns in order, by field key (see `FIELDS` in `pipeline.py`). Empty: the default layout. `null` leaves an empty column |

Online checks are off by default: no invoice data leaves the computer unless they are switched on.
