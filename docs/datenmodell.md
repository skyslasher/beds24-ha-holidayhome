# Konfigurierbares Modell

Alle Listen entstehen im Konfigurationsfluss der Integration. Eine kombinierte Einheit ist keine eigene Art: eine buchbare Einheit, die mehr als eine Zone belegt, ist kombiniert.

## Zonen

Eine Zone ist ein physikalisch getrennt belegbarer Bereich. Buchungen, Türen und Kreise beziehen sich auf Zonen, nicht auf fest verdrahtete Räume.

## Buchbare Einheiten

Jede Einheit entspricht einem Raum in beds24.

| Feld | Bedeutung |
| --- | --- |
| Anzeigename | Name der Kalenderentität |
| beds24-Raum | `roomId` der API, in der Oberfläche als Raumname aus `GET /properties` |
| Zonen | eine oder mehrere Zonen, die eine Buchung dieser Einheit belegt |

Eine Buchung belegt alle Zonen ihrer Einheit für das wirksame Zeitfenster. Überlappt eine Buchung einer kombinierten Einheit eine Buchung einer darin enthaltenen Zone, bleibt der letzte Stand erhalten und es wird gemeldet. Es wird kein zweiter Besucher angelegt und keine Phase still überschrieben.

## Türen

| Feld | Bedeutung |
| --- | --- |
| Anzeigename | Name in Status und Meldungen |
| UniFi-Ressource | Tür oder Türgruppe aus UniFi Access, ausgewählt mit Namen |
| Zonen | Zonen, deren Belegung diese Tür öffnet |

Eine Buchung erhält jede Tür, deren Zonenliste sich mit den Zonen der Einheit schneidet. Eine gemeinsame Tür wird allen betreffenden Zonen zugeordnet. Eine Tür nur eines Bereichs nur dessen Zone. Die Gruppe „Alle Türen“ aus UniFi ist keine einzelne Tür und wird nicht verwendet. Ohne Schnittmenge entsteht kein Besucher.

## Heizkreise

| Feld | Bedeutung |
| --- | --- |
| Anzeigename | Name des Anforderungssignals |
| Wärmeerzeuger | Anlage, die diesem Kreis folgt, optional |
| Zonen | Zonen, deren Belegung diesen Kreis anfordert |
| Vorlauf | Helfer mit der Vorheizdauer in Stunden. Die Phase liest den Wert etwa einmal pro Minute. |
| Frostschalter | optionaler Schalter, der Frost erzwingt, solange der Kreis nicht in Komfort oder Vorheizen steht |
| Leerstand in Stunden | optionaler Helfer. Frost, wenn seit der letzten und bis zur nächsten Buchung mindestens so viele Stunden liegen |

Der Kreis fordert Wärme an, sobald mindestens eine seiner Zonen in Vorheizen oder Komfort steht. Getrennte Kreise dürfen getrennte Vorlaufzeiten haben. Ein Kreis, der mehrere Zonen versorgt, läuft auch dann für alle diese Zonen, wenn nur eine davon belegt ist. Das bildet gemeinsame Verteiler ab, die sich nicht je Einheit absperren lassen.

## Wärmeerzeuger

Ein Wärmeerzeuger bündelt Heizkreise. Sein Signal `angefordert` ist an, sobald mindestens ein zugeordneter Kreis Wärme braucht, und aus, sobald alle zugeordneten Kreise auf Absenken oder Frost stehen. Die Automation zum Aufwecken und Abschalten wird später in der Oberfläche an dieses Signal gebunden.

## Warmwasserkreise

| Feld | Bedeutung |
| --- | --- |
| Anzeigename | Name des Phasensignals |
| Zonen | Zonen, deren Belegung diesen Kreis in Bereitschaft bringt |
| Vorlauf, Frostschalter, Leerstand | dieselben Helfer wie beim Heizkreis |

Ein Speicher für mehrere Zonen ist ein Warmwasserkreis mit genau diesen Zonen. Getrennte Speicher sind mehrere Kreise. Die Automation setzt die Solltemperatur des Kreises auf den KNX-Regler. Die Integration stellt die Phase bereit und schreibt den Regler nicht selbst.

## Anwesenheitssignale

| Feld | Bedeutung |
| --- | --- |
| Anzeigename | Name des binären Signals |
| Zonen | Buchungen, die dieses Signal setzen |

Das Signal ist an jedem lokalen Kalendertag an, der zwischen dem Anreisetag und dem Abreisetag einer gezählten Buchung liegt, beide Tage eingeschlossen. Am folgenden lokalen Tag ist es aus. Die Uhrzeiten der An- und Abreise ändern das nicht. Überlappende oder anschließende Buchungen lassen das Signal an. Die Zeitzone ist die von Home Assistant.

Heizphasen und Anwesenheit sind unabhängig. Ein Kreis kann vor dem Anreisetag vorheizen. Das Anwesenheitssignal wechselt erst am Anreisetag. Außenbeleuchtung und Bewegungsmelder werden in der Oberfläche an das jeweilige Signal gebunden.

## Info-Codes und Notiz

Die Codenamen der Zusatzfelder sind konfigurierbar, weil beds24 sie je Konto vergibt.

| Verwendung | Quelle |
| --- | --- |
| PIN | Info-Code |
| abweichende Anreisezeit | Info-Code, sonst `arrivalTime`, sonst die konfigurierte Standardzeit |
| abweichende Abreisezeit | Info-Code, sonst die konfigurierte Standardzeit |
| Privatnutzung | eines der Prüfworte in `notes`, oder das Vorhandensein des Info-Codes, auch ohne Text |
| Gästesprache | Feld `lang` der Buchung, Template-Variable `GUESTLANGUAGE` |
| weitere Merkmale, zum Beispiel ein Kinderbett | konfigurierter Text in `notes` oder ein eigener Info-Code |

Merkmale werden gespeichert und stehen Automationen zur Verfügung. Die erste Umsetzung löst daraus keine Geräteaktion aus.

## Wirksames Zeitfenster

Das Datum kommt aus `arrival` und `departure`. Die Uhrzeit kommt aus dem jeweiligen Info-Code, sobald dort ein Wert steht, sonst aus `arrivalTime` beziehungsweise der konfigurierten Standardzeit. Phasen, Anwesenheitstage und das UniFi-Zeitfenster verwenden dieses Fenster.
