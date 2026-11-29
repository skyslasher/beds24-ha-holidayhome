# Klima, Anwesenheit, Zutritt

## Phasen eines Kreises

Für jeden Heiz- und Warmwasserkreis berechnet die Integration aus den Buchungen seiner Zonen eine Phase:

| Phase | Bedingung |
| --- | --- |
| Komfort | jetzt liegt im wirksamen Fenster einer gezählten Buchung |
| Vorheizen | jetzt liegt in der Vorlaufzeit vor einem solchen Fenster |
| Absenken | keine der beiden Bedingungen |
| Frost | längere Leerstandszeit oder ein gesetzter Helfer, sobald diese Regel konfiguriert ist |

Die Automation der Oberfläche setzt beim Heizkreis die Wärmeanforderung des KNX-Reglers und beim Warmwasserkreis die Solltemperatur. Die Wärmeerzeugung folgt der Anforderung des Kreises. Das Signal des Wärmeerzeugers ist der spätere Auslöser zum Aufwecken und Abschalten.

Fällt Home Assistant während eines Aufenthalts aus, bleiben die letzten KNX-Werte stehen. Ein Phasenwechsel während des Ausfalls wird nach dem Neustart nachgezogen.

## Anwesenheit

Jedes konfigurierte Anwesenheitssignal ist ein binärer Sensor. Es gilt tageweise in der Zeitzone von Home Assistant, vom Anreisetag bis einschließlich Abreisetag. Außenlicht und Bewegungsmelder wechseln darüber den Modus. Der Sensor wird aus dem lokalen Stand neu berechnet, auch ohne Internet und nach einem Neustart.

## Zutritt

Der Besucher wird auf dem UniFi-Access-Controller angelegt, mit PIN, wirksamem Zeitfenster und den Türen seiner Einheit. Home Assistant speichert die Zuordnung von Buchungsnummer zu Besucher-ID. Die Tür prüft das Fenster danach ohne Home Assistant.

Der Token braucht `edit:visitor` und `view:credential`. Die Türressourcen kommen aus der Konfiguration.

| Lage | Aktion |
| --- | --- |
| neue bestätigte Buchung mit PIN | Besucher anlegen, ID speichern |
| geändertes Fenster oder neue PIN | denselben Besucher fortschreiben |
| Wechsel der Einheit | denselben Besucher behalten, Türen neu setzen |
| storniert oder gelöscht | diesen Besucher entfernen |
| unverändert | keine Anfrage |
| PIN leer und als privat gekennzeichnet | keinen Besucher anlegen |
| PIN leer bei Gästen | nichts schreiben, einmalig melden, keine PIN erfinden |
| Controller nicht erreichbar | Buchung speichern, Zutritt auf ausstehend setzen, später nachziehen |

Ein fehlgeschlagener Schreibvorgang löscht keinen Besucher, der bereits gültig auf dem Controller steht.

Der Abgleich ist ein Soll-Ist-Vergleich, kein einmaliger Auslöser. Nach jedem erfolgreichen Lesen und zusätzlich im Takt vergleicht die Integration die gewünschten Besucher mit den gespeicherten IDs und holt ausstehende Vorgänge nach.

## Persönliche Daten

Namen, Kontaktfelder, Notizen und PIN liegen im lokalen Speicher von Home Assistant und in beds24. Die Integration schreibt PIN und Notiz nicht in das Protokoll.
