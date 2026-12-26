# Nederlandse feestdagenkalender

## Installatie

Pak de ZIP uit en plaats de inhoud rechtstreeks in de root van je GitHub-repository: `dutch_holidays.py`, `islamic_calendar.py`, `requirements.txt`, `README.md` en de map `.github/workflows/`. Upload niet alleen het ZIP-bestand zelf. De map `data/` wordt automatisch aangemaakt.

```bash
python -m pip install -r requirements.txt
python dutch_holidays.py
```

De uitvoer is `dutch_holidays.ics`.

## Islamitische datums: bronbeleid

- **RHCN**: de Nederlandse aankondiging van een Hijri-maand via de officiële openbare iCal-feed is leidend zodra deze beschikbaar is. De maandstart wordt gebruikt; voor 10 Dhul Hijjah wordt dag 10 afgeleid van de aangekondigde maandstart.
- **AlAdhan UAQ en DIYANET**: twee onafhankelijke kalenderberekeningen voor voorlopige datums en kruiscontrole.
- **Overeenstemming**: als UAQ en DIYANET dezelfde datum geven, wordt die als voorlopige berekende consensus opgeslagen. Dat is nadrukkelijk geen maanwaarnemingsbesluit.
- **Verschil**: als de berekeningen uiteenlopen en er geen RHCN-bekendmaking is, blijft UAQ de voorlopige basisdatum en wordt het verschil in de agendaomschrijving vermeld. De workflow kiest niet stilzwijgend een religieuze autoriteit namens alle gemeenschappen.
- **Fallback**: bij een tijdelijke netwerkstoring worden laatst bekende brondata gebruikt; waar die ontbreken, wordt `hijridate` als voorlopige Umm al-Qura-fallback gebruikt.

De cache in `data/islamic_dates.json` wordt meegecommit. Daardoor blijven de laatste succesvolle bronresultaten beschikbaar wanneer een API tijdelijk niet bereikbaar is.

## Ramadan-weergave

Ramadan blijft **één agenda-item van één kalenderdag**. De titel bevat de berekende duur, bijvoorbeeld `Ramadan (8 februari t/m 9 maart · 30 dagen)`. De volledige periode wordt dus niet als een meerdaags blok in de agenda weergegeven.

Suikerfeest blijft twee dagen en Offerfeest vijf dagen.

## Automatische updates

GitHub Actions controleert wekelijks op zondag om 20:17 UTC (21:17 Nederlandse wintertijd / 22:17 zomertijd). Daarmee wordt de RHCN-feed één keer per week opgehaald. AlAdhan-resultaten worden lokaal gecachet en normaal gesproken pas na 30 dagen opnieuw opgevraagd; historische resultaten blijven in de cache staan. De allereerste run vult de cache voor de volledige ingestelde periode en kan daardoor meer API-aanvragen doen dan de gewone wekelijkse runs.

De workflow commit alleen wanneer de ICS of broncache is gewijzigd. Geplande workflows draaien vanaf de default branch. Zorg dat GitHub Actions is ingeschakeld en dat de workflow `contents: write` mag gebruiken. Je kunt de workflow ook handmatig starten via **Actions → Update Dutch holidays calendar → Run workflow**.

## Belangrijke beperking

RHCN publiceert vaststellingen volgens de eigen Nederlandse waarnemingsmethode en gemeenschap. Andere Nederlandse moslimgemeenschappen kunnen andere keuzes volgen. Een berekende datum kan daarom nooit als universeel definitief worden gegarandeerd.
