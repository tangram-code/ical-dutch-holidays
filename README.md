# Nederlandse feestdagenkalender

## Installatie

Plaats de bestanden uit deze map in de hoofdmap van je GitHub-repository. Installeer lokaal met:

```bash
python -m pip install -r requirements.txt
python dutch_holidays.py
```

De uitvoer is `dutch_holidays.ics`.

## Islamitische datums

- RHCN is de Nederlandse referentiebron wanneer een maandstart in de feed staat.
- AlAdhan UAQ en Diyanet worden gebruikt voor berekeningen en vergelijking.
- Bij overeenstemming blijft een toekomstige datum voorlopig; bij verschil wordt het verschil vermeld.
- Datums in het verleden worden bij de eerste run automatisch vastgezet in `data/islamic_dates.json`. Nieuwe bronupdates wijzigen ze daarna niet meer.
- Een datum kan handmatig worden vastgezet of gecorrigeerd via `data/islamic_overrides.json`. Gebruik als sleutel `HIJRI-JAAR-MAAND-DAG` en als waarde de Gregoriaanse datum (`JJJJ-MM-DD`). Voorbeelden van sleutels: `1447-09-01` (start Ramadan), `1447-10-01` (Suikerfeest) en `1447-12-10` (Offerfeest).
- Een handmatige override heeft voorrang op een automatisch vastgezette datum. Verwijder de override weer als je terug wilt naar de automatisch opgeslagen datum.

`data/islamic_dates.json` bewaart broncache en automatisch vastgezette historische datums. Dit bestand wordt door GitHub Actions meegecommit.

## Agendaweergave

Ramadan blijft één agenda-item. De titel bevat de periode en duur. Suikerfeest duurt twee dagen en Offerfeest vijf dagen. De beschrijving toont alleen status, Hijri-jaar, bron en referentieplaats (Amersfoort).

## Automatische updates

GitHub Actions controleert wekelijks op zondag om 20:17 UTC. AlAdhan-resultaten worden maximaal eens per 30 dagen opnieuw opgevraagd; de RHCN-feed wordt wekelijks gecontroleerd. De eerste run kan meer API-verzoeken doen om de cache op te bouwen.

De workflow commit alleen gewijzigde agenda- en cachebestanden. Zet GitHub Actions aan en geef de workflow `contents: write`-rechten. Start de eerste run via **Actions → Update Dutch holidays calendar → Run workflow**.

## Opmerking

Een historische datum wordt vastgezet op basis van de beste informatie die bij de eerste run beschikbaar is. Dat betekent niet automatisch dat er een officiële Nederlandse waarnemingsbevestiging is. Verschillende gemeenschappen kunnen verschillende methodes volgen.
