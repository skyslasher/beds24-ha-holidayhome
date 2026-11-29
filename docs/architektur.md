# Architektur

## Aufgabe

beds24 ist die Quelle der Buchungen. Home Assistant hält davon eine lokale Kopie und leitet daraus Signale ab. KNX führt Heizung und Warmwasser. UniFi Access führt die Türfreigaben. Die Verknüpfung mit konkreten Geräten entsteht in der Home-Assistant-Oberfläche, nicht in YAML-Dateien der Anlage.

Anzahl der Einheiten, kombinierte Einheiten, Türen sowie Zuordnung von Heizanlage, Heizkreisen und Warmwasserkreisen sind Konfiguration. Die Integration enthält keine fest eingebauten Grundrisse.

## Schichten

```mermaid
flowchart LR
  quelle[beds24 API]
  modul[Integration]
  speicher[Lokaler Speicher]
  signale[Kalender Phasen Anwesenheit]
  gui[Helfer und Automationen]
  knx[KNX]
  unifi[UniFi Access Controller]

  quelle --> modul
  speicher --> modul
  modul --> speicher
  speicher --> signale
  signale --> gui
  gui --> knx
  modul --> unifi
```

Die Integration ist eine eigene Home-Assistant-Komponente mit Konfigurationsfluss. Ein Update der Komponente lässt Konfiguration, lokalen Buchungsstand, Helfer und Automationen bestehen.

## Was die Integration besitzt

- den Abruf und die Prüfung der Buchungen
- den Abgleich je Buchung
- den lokalen Speicher
- eine Kalenderentität je buchbarer Einheit
- Phasen- und Anforderungssignale je Heiz- und Warmwasserkreis
- Anwesenheitssignale je konfigurierter Gruppe
- die Zuordnung Buchung zu UniFi-Besucher und den Soll-Ist-Abgleich der Besucher

## Was in der Oberfläche bleibt

Vorlaufzeiten, Komfort-, Absenk- und Frostwerte sowie Schalter zum vorübergehenden Abschalten einer Regelung sind Helfer. Automationen schreiben bei Phasenwechsel die vorhandenen KNX-Entitäten und können dasselbe Signal langsam wiederholen, damit ein verlorenes Telegramm nachgezogen wird. Das Aufwecken und Abschalten einer Wärmeerzeugung wird später an das Anforderungssignal des Wärmeerzeugers gehängt. Die Integration sendet selbst keine KNX-Telegramme.

## Ausfälle

Ein fehlgeschlagener beds24-Abruf verändert weder den Speicher noch die Signale und legt keinen Besucher an oder löscht ihn. Home Assistant arbeitet mit dem letzten vollständigen Stand und der lokalen Uhr weiter.

Fällt Home Assistant aus, bleiben die zuletzt geschriebenen KNX-Sollwerte in den Reglern stehen. Besucher, die bereits auf dem UniFi-Controller stehen, behalten PIN und Zeitfenster. Änderungen, die während des Ausfalls in beds24 entstehen, erreichen KNX und UniFi erst nach dem nächsten erfolgreichen Abgleich.

Kalenderstand und Zutrittsstand werden getrennt gemeldet. Eine gelesene Buchung wird auch dann gespeichert, wenn UniFi gerade nicht antwortet. Der Zutritt bleibt dann ausstehend und wird nachgezogen.
