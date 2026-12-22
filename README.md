# Invoice Desk – automatický export do Excelu

Po spustení aplikácie a po každom úspešnom spracovaní faktúry sa v priečinku s databázou obnoví `Faktury.xlsx`. Predvolená cesta je `data/Faktury.xlsx`. Vlastný priečinok určuje `INVOICE_DESK_DATA`.

Každá prijatá aj vydaná faktúra má jeden riadok. Stav **Na kontrolu** označuje údaje, ktoré ešte nikto neschválil. Sumy v mene dokladu a prepočítané sumy v domácej mene sú v samostatných stĺpcoch.

Opravy robte v aplikácii. Zmeny, schválenie aj vymazanie sa premietnu do prehľadu. Pri opätovnom spracovaní sa riadok vráti po úspešnom načítaní. Ručné úpravy generovaného zošita sa pri obnovení prepíšu. Na vlastné úpravy použite kópiu alebo pôvodný ručný export.

Ak Excel blokuje zápis, zatvorte zošit. Spustená aplikácia zápis zopakuje pri najbližšej kontrole stavu. Podrobnosti chyby zobrazíte prejdením myšou nad stavom. Ak už máte v priečinku vlastný súbor Faktury.xlsx, premenujte ho.

## Spustenie

Pri existujúcej inštalácii zachovajte pôvodné prostredie, profil firmy a priečinok s databázou. Stačí aktualizovať súbory `app.py`, `store.py` a `ui/app.js` pri vypnutej aplikácii. Openpyxl je už v requirements.txt.

Pri novej inštalácii použite prostredie podľa requirements.txt a nastavte Ollama s modelom podľa pipeline.py. Vyberte profil podľa companies/README.md. Príklad pre PowerShell s aktívnym prostredím a profilom tds:

```powershell
$env:INVOICE_DESK_COMPANY = "tds"
python app.py
```

Druhý dostupný profil je `tn_servis`. Test zápisu spustíte cez `python test_excel.py`. Používa dočasnú databázu a očakávané hodnoty zo vzorových faktúr, bez spustenia OCR a modelu.
