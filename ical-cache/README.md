# iCal-Cache für beds24

Ein PHP-Dienst ohne Composer für mehrere buchbare Einheiten. Er liest den iCal-Feed jeder Einheit, setzt An- und Abreise auf Uhrzeiten und speichert das Ergebnis je Einheit. PHP 8 genügt. Zum Abruf wird curl verwendet, sonst `file_get_contents`.

Der Dienst liegt neben der Home-Assistant-Integration und spricht sie nicht an.

## Deployment

Document Root des vHost ist `ical-cache/public/`. Damit ist `index.php` der Dienst. Konfiguration und Cache liegen daneben, ausserhalb dieses Verzeichnisses.

```text
ical-cache/config.ini
ical-cache/cache/torre.ics
ical-cache/cache/casa.ics
ical-cache/public/index.php
```

`config.example.ini` nach `ical-cache/config.ini` kopieren und ausfüllen. Die Datei `config.ini` wird nicht eingecheckt. Das Cache-Verzeichnis legt der Cron beim ersten erfolgreichen Schreiben an.

Hängt der vHost das Verzeichnis `public/` zum Beispiel unter `/service` ein, haben die Aufrufe diese Form. `room` ist der Name aus `unit_parameter`. Der Token im Beispiel ist ein Platzhalter.

```text
http://server/service?room=torre&token=IHR_TOKEN
http://server/service?room=casa&token=IHR_TOKEN
http://server/service?cron=1&token=IHR_TOKEN
http://server/service?room=torre&cron=1&token=IHR_TOKEN
```

```bash
curl -fsS "http://server/service?cron=1&token=IHR_TOKEN"
```

Ein normaler Aufruf mit gültigem Token und bekannter Einheit liefert nur die letzte erfolgreich geschriebene Cache-Datei dieser Einheit, `text/calendar`. Liegt für sie noch kein Cache, antwortet der Dienst mit 503. beds24 wird dabei nicht gefragt.

`cron=1` auf derselben Adresse verlangt denselben Token. Ohne Einheiten-Parameter werden alle konfigurierten Einheiten nacheinander geholt. Mit Einheiten-Parameter nur diese eine. Schlägt der Abruf einer Einheit fehl, bleibt ihr bisheriger Cache stehen. Einheiten, deren Abruf geklappt hat, werden trotzdem ersetzt. Der Cache wird je Datei über eine temporäre Datei im selben Verzeichnis per `rename` geschrieben.

Ein falscher Token antwortet mit 403, eine unbekannte Einheit mit 404. Beide Antworten sind ein kurzer Text und enthalten keinen Kalender und keine anderen Einheiten.

## Konfiguration

Eine Datei, Abschnitt `[global]` und je Einheit ein eigener Abschnitt. Der Abschnittsname ist der Wert des Einheiten-Parameters.

```ini
[global]
token = "..."
unit_parameter = "room"
timezone = "Europe/Berlin"
cache_dir = "cache"

[torre]
source_url = "https://beds24.example/ical/torre.ics"
color = "#1A73E8"
default_arrival = "15:00"
default_departure = "10:00"
arrival_field = "ARRIVAL-TIME"
departure_field = "DEPARTURE-TIME"
```

| Schlüssel | Wo | Bedeutung |
| --- | --- | --- |
| `token` | global | Geheimnis, Pflichtparameter `token` in jeder URL |
| `unit_parameter` | global | Name des Einheiten-Parameters, Voreinstellung `room` |
| `timezone` | global | Zeitzone für `TZID`, zum Beispiel `Europe/Berlin` |
| `cache_dir` | global | Verzeichnis der Cache-Dateien, relativ zu `ical-cache/` oder absolut, nicht unter `public/` |
| `source_url` | Einheit | iCal-URL dieser Einheit bei beds24 |
| `color` | Einheit | Kalenderfarbe `#RRGGBB`, gesetzt als `COLOR` und `X-APPLE-CALENDAR-COLOR` |
| `default_arrival` | Einheit | Ankunft, wenn das Feld fehlt oder keine gültige Uhrzeit ist |
| `default_departure` | Einheit | Abreise, wenn das Feld fehlt oder keine gültige Uhrzeit ist |
| `arrival_field` | Einheit | Feldname der Ankunft im Export-Template |
| `departure_field` | Einheit | Feldname der Abreise im Export-Template |

Die Cache-Datei einer Einheit heisst `{cache_dir}/{abschnitt}.ics`, also `cache/torre.ics`.

Die Feldnamen müssen zum iCal-Export-Template in beds24 passen. Die Namen setzt man dort in der Konfiguration des iCal-Exports, je Einheit so, wie sie im Abschnitt stehen. In der Terminbeschreibung steht je eine eigene Zeile:

```text
ARRIVAL-TIME: 11:30
DEPARTURE-TIME: 09:15
```

## So werden die Zeiten gesetzt

beds24 liefert Ganztagestermine. `DTSTART;VALUE=DATE` ist der Anreisetag. `DTEND;VALUE=DATE` ist der Abreisetag: das exclusive Ende eines Ganztagstermins, also der Morgen der Abreise.

Der Dienst faltet RFC-5545-Zeilen auf und löst in `DESCRIPTION` die Folge `\n` zu einem Zeilenumbruch auf. Er sucht den Feldnamen der Einheit am Zeilenanfang, dann einen Doppelpunkt, dann `HH:MM`. Eine fehlende oder ungültige Uhrzeit wird durch `default_arrival` beziehungsweise `default_departure` dieser Einheit ersetzt. Die Beschreibung bleibt im Termin erhalten. Ihr Text wird nicht protokolliert, weil dort ein PIN stehen kann.

Aus dem Beispiel wird, mit der globalen Zeitzone `Europe/Berlin`:

```text
DTSTART;VALUE=DATE:20260501
DTEND;VALUE=DATE:20260503
```

```text
DTSTART;TZID=Europe/Berlin:20260501T113000
DTEND;TZID=Europe/Berlin:20260503T091500
```

Die Abreisezeit liegt auf dem Datum von `DTEND`, hier dem 3. Mai. Liegt der so entstandene Endzeitpunkt nicht nach dem Anfang, rückt das Ende um einen Tag weiter. Das trifft zu, wenn beide Datumswerte gleich sind und die Abreiseuhrzeit nicht nach der Ankunft liegt, etwa Anreise 18:00 und Abreise 10:00 am selben Datum: Ende wird der nächste Tag um 10:00. Ein normaler Aufenthalt über eine Nacht hat bei beds24 als `DTEND` bereits den nächsten Morgen, dafür bleibt das Enddatum stehen.

## Selbsttest

```bash
php ical-cache/src/rewrite.php
```

Der Test enthält einen Ganztagstermin mit `ARRIVAL-TIME` und `DEPARTURE-TIME` und einen ohne diese Felder.
