# beds24-haussteuerung

Home-Assistant-Integration für eine Ferienimmobilie, deren Buchungen in beds24 liegen und deren Geräte über KNX und UniFi Access erreichbar sind.

Die Integration spiegelt die Buchungen lokal, erkennt pro Buchung, ob sie neu, geändert, gelöscht oder unverändert ist, und stellt daraus Belegung, Heizphasen, Anwesenheit und Zutritt bereit. Automationen in der Home-Assistant-Oberfläche verbinden diese Signale mit den vorhandenen Geräten. Bei einem Ausfall von Internet oder Home Assistant bleibt der letzte gültige Stand wirksam: die Buchungen in Home Assistant, die bereits gesetzten KNX-Werte in den Reglern, die Besucher auf dem UniFi-Controller.

## Stand

Dokumentiert ist die vereinbarte Architektur. Der Integrationscode folgt in diesem Repository. Der QR-Code-Versand ist als spätere Idee festgehalten und nicht Teil der ersten Umsetzung.

## Dokumentation

- [Architektur](docs/architektur.md)
- [Konfigurierbares Modell](docs/datenmodell.md)
- [Kalenderabgleich](docs/abgleich.md)
- [Klima, Anwesenheit, Zutritt](docs/steuerung.md)
- [QR-Code, zurückgestellt](docs/qr-code.md)

## Grenzen der ersten Umsetzung

- Abruf über die beds24-API V2, lokaler Abgleich, Kalender- und Statusentitäten.
- Konfiguration von Zonen, buchbaren Einheiten, Türen, Heizkreisen, Warmwasserkreisen und Anwesenheitssignalen in der Oberfläche.
- Besucher mit PIN auf dem UniFi-Access-Controller.
- Kein Versand von QR-Codes und keine Wallet-Karten.
