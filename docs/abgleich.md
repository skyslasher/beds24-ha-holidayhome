# Kalenderabgleich

## Quelle

Die Integration liest Buchungen über `GET /bookings` der API V2, mit `includeInfoItems=true`. Der Token braucht `read:bookings` und `read:bookings-personal`. Bestätigte und stornierte Buchungen werden gemeinsam gelesen. Stornierte liefert die API nur, wenn der Abruf sie ausdrücklich einschließt. Blindbuchungen, Status `black`, bleiben außen vor, bis die Option sie wie bestätigte Buchungen behandelt. Dann gelten Notiz, Info-Code, Kalender, Phasen, Anwesenheit und Zutritt unverändert.

Der iCal-Export ist keine Quelle. Seine UID hat die Form `{Anreisezeitpunkt}-b{Buchungsnummer}@beds24.com`. Der führende Zeitpunkt kann sich ändern, wenn die Anreise verschoben wird. Stabil ist die Buchungsnummer im Feld `id`. Dieselbe Nummer bleibt beim Wechsel der Einheit und bei einer geänderten Uhrzeit erhalten.

Die Beschreibung eines iCal-Termins ist ein frei gesetztes Textschema. Dieselben Angaben liegen in der API strukturiert:

| Inhalt | API |
| --- | --- |
| Buchungsnummer | `id` |
| Einheit | `roomId` |
| Status | `status` |
| An- und Abreisedatum | `arrival`, `departure` |
| Standard-Anreisezeit | `arrivalTime` |
| Notiz | `notes` |
| PIN, Zeiten, weitere Codes | `infoItems[].code`, `infoItems[].text` |

## Identität und Vergleich

Jede Buchung wird unter ihrer Buchungsnummer gespeichert, zusammen mit der Einheit, dem wirksamen Fenster, dem Status, der PIN, den konfigurierten Merkmalen und einer Prüfsumme dieser Felder.

| Ergebnis | Bedingung | Folge |
| --- | --- | --- |
| unverändert | Nummer bekannt, Prüfsumme gleich | kein Ereignis, kein Schreibvorgang an UniFi |
| neu | Nummer unbekannt, Status bestätigt | speichern, Ereignis, Besucher anlegen wenn eine PIN vorliegt |
| geändert | Nummer bekannt, Prüfsumme anders | speichern, Ereignis, vorhandenen Besucher nachführen |
| gelöscht | Status storniert, oder Nummer fehlt in einem vollständigen Abruf | entfernen, Ereignis, Besucher auf dem Controller entfernen |

Ein Wechsel der Einheit ist eine Änderung. Die Besucher-ID bleibt. Türen und Zonen werden neu gesetzt.

Ein Lauf startet beim Start von Home Assistant, im konfigurierten Intervall und über die Aktion „jetzt abgleichen“. Jede buchbare Einheit wird für sich bewertet. Ein Fehler einer Einheit lässt die übrigen unverändert.

## Ablauf

1. Abrufen. Timeout, HTTP-Fehler, unlesbare Antwort oder eine Buchung ohne Nummer beenden den Lauf dieser Einheit.
2. In die interne Liste überführen. Erst eine vollständige Liste wird verglichen.
3. Mit dem gespeicherten Stand vergleichen und die vier Ergebnisse bilden.
4. Den neuen Stand atomar speichern, die Kalenderentität aktualisieren und nur für neu, geändert und gelöscht je ein Ereignis auslösen.

Bei einem Fehler in den ersten beiden Schritten bleibt der Speicher unverändert. Es gibt kein Ereignis und keinen UniFi-Schreibvorgang. Der Status der Einheit wird auf „veraltet“ gesetzt, mit dem Zeitpunkt des letzten erfolgreichen Laufs. Eine Meldung geht einmalig hinaus.

## Schutz vor einem leeren oder ausgedünnten Abruf

Ein erfolgreich gelesener Abruf, in dem mehr bestätigte Buchungen fehlen als die konfigurierte Schwelle, wird wie ein Lesefehler behandelt. Eine einzelne Stornierung, die als `cancelled` zurückkommt, wird ausgeführt. Eine Nummer, die weder als bestätigt noch als storniert in einem vollständigen Abruf enthalten ist, zählt als Löschung, sofern der Schwellenwert nicht überschritten wird.

Verglichen wird nur das konfigurierte Fenster, zum Beispiel von gestern bis 18 Monate voraus. Was die API außerhalb dieses Fensters nicht liefert, gilt nicht als Löschung. Ältere Einträge entfernt eine eigene Aufbewahrungsfrist.

## Ereignisse

- `beds24_haussteuerung_booking_created`
- `beds24_haussteuerung_booking_updated`
- `beds24_haussteuerung_booking_removed`

Die Nutzlast enthält die Buchungsnummer, die Einheit und das wirksame Fenster, bei einer Änderung auch den vorherigen Stand. Unveränderte Buchungen erzeugen kein Ereignis.

Phasen, Anwesenheit und Zutritt werden zusätzlich zyklisch aus dem gespeicherten Stand abgeglichen. Ein verpasstes Ereignis oder ein Neustart stellt den Sollzustand damit wieder her.
