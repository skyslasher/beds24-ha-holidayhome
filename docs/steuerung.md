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

## Vorlauf, Frostschalter, Leerstand

Die drei Felder an Heiz- und Warmwasserkreis verweisen auf Helfer. Die Integration liest nur deren Zustand und setzt daraus die Phase. Temperaturen schreibt sie nicht. Die Phase wird etwa einmal pro Minute neu gelesen. Komfort geht vor Vorheizen, beides geht vor Frost.

| Feld | Helfer | Wirkung |
| --- | --- | --- |
| Vorlauf | Zahl in Stunden, Pflicht | So viele Stunden vor dem Anfang des wirksamen Fensters ist die Phase Vorheizen. Ist der Helfer unbekannt, entfällt das Vorheizen. |
| Frostschalter | Schalter, optional | Ist er an, ist die Phase Frost, außer der Kreis steht gerade in Komfort oder Vorheizen. |
| Leerstand in Stunden | Zahl in Stunden, optional | Die Phase ist Frost, wenn die letzte Buchung mindestens so viele Stunden zurückliegt und die nächste frühestens in so vielen Stunden beginnt. Ohne Buchung im betrachteten Bestand ebenfalls Frost. Liegt eine Buchung näher, bleibt es bei Absenken. |

Ohne Frostschalter und ohne Leerstand gibt es nur Komfort, Vorheizen und Absenken. Der Zahlenwert steht im Helfer, nicht im Dialog, damit er sich ändern lässt, ohne die Konfiguration neu zu öffnen.

Der Vorlauf darf von der Raumtemperatur abhängen. Dafür liefert ein Template-Sensor die Stundenzahl, und der Kreis verweist auf diesen Sensor. Beispiel: bis 3 Grad unter dem Komfort-Soll 4 Stunden, bis 6 Grad 12 Stunden, bis 12 Grad 24 Stunden, bei größerem Abstand 48 Stunden. Liegt der Raum auf oder über dem Soll, ist der Vorlauf 0. Fehlt eine Messung, liefert die Vorlage 48 Stunden, damit nicht versehentlich gar nicht vorgeheizt wird.

Der Sensor entsteht unter Einstellungen, Geräte & Dienste, Helfer, Vorlage, Sensor, ohne Geräteklasse, mit der Einheit `h`. `sensor.raumtemperatur` und `sensor.komfort_soll` sind durch die eigenen Entitäten zu ersetzen.

```jinja
{% set room = states('sensor.raumtemperatur') | float(none) %}
{% set target = states('sensor.komfort_soll') | float(none) %}
{% if room is none or target is none %}
  48
{% else %}
  {% set gap = target - room %}
  {% if gap <= 0 %}
    0
  {% elif gap <= 3 %}
    4
  {% elif gap <= 6 %}
    12
  {% elif gap <= 12 %}
    24
  {% else %}
    48
  {% endif %}
{% endif %}
```

Fällt Home Assistant während eines Aufenthalts aus, bleiben die letzten KNX-Werte stehen. Ein Phasenwechsel während des Ausfalls wird nach dem Neustart nachgezogen.

## Anwesenheit

Jedes konfigurierte Anwesenheitssignal ist ein binärer Sensor. Es gilt tageweise in der Zeitzone von Home Assistant, vom Anreisetag bis einschließlich Abreisetag. Außenlicht und Bewegungsmelder wechseln darüber den Modus. Der Sensor wird aus dem lokalen Stand neu berechnet, auch ohne Internet und nach einem Neustart.

## Zutritt

Der Kalender einer Einheit zeigt den Gastnamen aus `firstName` und `lastName`. Fehlt er, steht dort die Buchungsnummer. Die Beschreibung des Eintrags enthält die Gästesprache aus dem Feld `lang` der Buchung, das ist die Template-Variable `GUESTLANGUAGE`, und jeden Info-Code mit seinem Text. Das Protokoll bleibt ohne die Info-Texte.

Der Besucher wird auf dem UniFi-Access-Controller angelegt, mit dem Gastnamen, der PIN, dem wirksamen Zeitfenster und den Türen seiner Einheit. Ein nachträgliches Ändern des Besuchers löscht dort die PIN. Die Integration setzt sie danach wieder. Ein neuer Name aus beds24 wird mitgeschrieben. Hat der Aufenthalt schon begonnen, beginnt das Fenster beim Controller ab jetzt. Ohne passende Tür wird kein Besucher angelegt: UniFi würde sonst alle Standorte freigeben. Die Türgruppe „Alle Türen“ (Typ building) wird nicht angeboten, weil sie genau diese Freigabe ist. Home Assistant speichert die Zuordnung von Buchungsnummer zu Besucher-ID. Die Tür prüft das Fenster danach ohne Home Assistant.

Buchungen liest die Integration im Abrufintervall, Vorgabe 15 Minuten, einstellbar von 1 bis 1440 unter Konfigurieren bei den Zeiten. Pro Einheit entsteht dabei ein Abruf. UniFi wird nicht in diesem Takt beschrieben. Ausstehende Besucher und manuell gelöschte Besucher prüft sie alle fünf Minuten, außerdem sofort beim Start und über „Jetzt abgleichen“. Heizung und Anwesenheit rechnet sie jede Minute aus dem lokalen Stand neu, ohne beds24 und ohne UniFi.

Der Token braucht `edit:visitor` und `view:credential`. Die Türressourcen kommen aus der Konfiguration.

| Lage | Aktion |
| --- | --- |
| neue bestätigte Buchung mit PIN | Besucher anlegen, ID speichern |
| geändertes Fenster, neue PIN oder neuer Name | denselben Besucher fortschreiben und die PIN neu setzen |
| Wechsel der Einheit | denselben Besucher behalten, Türen neu setzen |
| storniert oder gelöscht | diesen Besucher entfernen |
| unverändert | keine Anfrage |
| PIN leer und als privat gekennzeichnet | keinen Besucher anlegen |

Privat wird bei jedem Abruf neu bestimmt. Zuerst zählen die Prüfworte in der Notiz. Danach genügt das Vorhandensein des konfigurierten Info-Codes, auch ohne Text. Sein Inhalt wird nicht mit den Prüfwörtern verglichen.
| PIN leer bei Gästen | nichts schreiben, einmalig melden, keine PIN erfinden |
| Controller nicht erreichbar | Buchung speichern, Zutritt auf ausstehend setzen, später nachziehen |
| in Access manuell gelöscht | beim nächsten Fünf-Minuten-Lauf neu anlegen |
| keine Tür der Einheit | keinen Besucher anlegen, einmalig melden |

Ein fehlgeschlagener Schreibvorgang löscht keinen Besucher, der bereits gültig auf dem Controller steht.

Der Abgleich ist ein Soll-Ist-Vergleich, kein einmaliger Auslöser. Nach jedem erfolgreichen Lesen und zusätzlich im Takt vergleicht die Integration die gewünschten Besucher mit den gespeicherten IDs und holt ausstehende Vorgänge nach.

## Persönliche Daten

Namen, Kontaktfelder, Notizen und PIN liegen im lokalen Speicher von Home Assistant und in beds24. Die Integration schreibt PIN und Notiz nicht in das Protokoll.
