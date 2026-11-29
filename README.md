# beds24-haussteuerung

Home-Assistant-Integration für eine Ferienimmobilie, deren Buchungen in beds24 liegen und deren Geräte über KNX und UniFi Access erreichbar sind.

Die Integration spiegelt die Buchungen lokal, erkennt pro Buchung, ob sie neu, geändert, gelöscht oder unverändert ist, und stellt daraus Belegung, Heizphasen, Anwesenheit und Zutritt bereit. Automationen in der Home-Assistant-Oberfläche verbinden diese Signale mit den vorhandenen Geräten. Bei einem Ausfall von Internet oder Home Assistant bleibt der letzte gültige Stand wirksam: die Buchungen in Home Assistant, die bereits gesetzten KNX-Werte in den Reglern, die Besucher auf dem UniFi-Controller.

## Stand

Die Integration liegt in `custom_components/beds24_haussteuerung` und wird über den Home-Assistant-Marketplace installiert. Sie holt Buchungen über die API V2, gleicht sie lokal ab und stellt Kalender, Phasen, Anwesenheit und den UniFi-Besucherabgleich bereit. Der QR-Code-Versand bleibt ausgenommen.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=skyslasher&repository=beds24-ha-holidayhome&category=integration)

Der Link öffnet dieses Repository im Marketplace. Wer noch Home Assistant vor 2026.11 nutzt, landet damit in HACS. Dort lässt sich dasselbe Repository auch von Hand eintragen: HACS, Integrationen, Menü, Benutzerdefiniertes Repository, `https://github.com/skyslasher/beds24-ha-holidayhome`, Kategorie Integration.

Im Marketplace selbst: Einstellungen, Marketplace, Über Link hinzufügen, `https://github.com/skyslasher/beds24-ha-holidayhome`. GitHub muss dafür verbunden sein, das Repository öffentlich.
<!-- ha-marketplace:exclude-end -->

Nach dem Installieren die Integration unter Einstellungen, Geräte & Dienste hinzufügen. Token, Controller und Zeiten eintragen. Zonen, Einheiten, Türen, Kreise und Anwesenheit danach über Konfigurieren pflegen. Token und UniFi-Adresse später über das Drei-Punkte-Menü, Neu konfigurieren.

Ein veröffentlichtes GitHub-Release, dessen Tag der Version in `manifest.json` entspricht, erscheint unter Einstellungen, Updates. Ein bloßes Tag reicht nicht.

Der beds24-Token braucht `read:bookings`, `read:bookings-personal` und `read:properties`. Der UniFi-Token braucht `edit:visitor`, `view:credential` und `view:space`. Die Aktion „Jetzt abgleichen“ stößt einen Lauf sofort an.

Die Prüfungen der Abgleichsregeln laufen mit `python3 -m pytest`.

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
