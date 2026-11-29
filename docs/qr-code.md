# QR-Code

Dieser Ablauf ist zurückgestellt. Die erste Umsetzung vergibt nur die PIN. Die Entscheidungen stehen hier, damit die spätere Umsetzung nicht neu verhandelt werden muss.

## Was festliegt

UniFi erzeugt den QR-Code. Ein aus der PIN selbst gebauter Code öffnet die Tür nicht. Der Controller liefert ein PNG. Die Nutzdaten werden einmal aus diesem Bild gelesen. Dieselben Bytes, wieder als QR-Code gezeichnet, sind der gültige Code. Zuweisen und Herunterladen setzt UniFi Access ab Version 3.3.10 voraus.

Das Zeitfenster steht am Besucher auf dem Controller, nicht zwingend in den Nutzdaten. Wer die Nutzdaten hat, kann den Code während des gesamten hinterlegten Zeitraums verwenden. Nach dem Entfernen des Besuchers wird derselbe Code ungültig.

Eine Verschiebung der Buchung behält die Nutzdaten. Der Controller erhält das neue Fenster. Eine neue Mail ist dafür nicht nötig.

beds24 kann in eine Auto-Action nur Text einsetzen und als Datei nur eine Rechnung oder eine Buchungsvorlage als PDF anhängen. Ein individuelles Bild wird dabei nicht eingebettet. Eine Bildadresse in der HTML-Mail lädt das Bild beim Ansehen nach. Bei Gmail läuft dieser Abruf über Google, die Nutzdaten stehen in der Adresse.

Eine Mail aus Home Assistant, an die Adresse im Feld `email`, kann das PNG als Inline-Teil enthalten (`cid`). Der Gast lädt danach nichts nach. Eine echte Gastadresse erhält das Bild im Posteingang. Eine Weiterleitungsadresse von Airbnb oder Booking.com wird zur Kanalnachricht. Dort bleibt der Text, das Bild wird verworfen. Die PIN ist für diese Gäste der zuverlässige Zugang.

Ist `email` leer, geht keine Mail hinaus.

## Offene Idee

Die Nutzdaten können URL-sicher in einem Info-Feld der Buchung stehen. Ein zustandsloser Webservice zeichnet daraus den QR-Code oder liefert eine Apple- oder Google-Wallet-Karte. Die beds24-Mail enthält dann einen Link, keinen automatischen Bildeinzug. Geladen wird, wenn der Gast den Link öffnet. Der Dienst muss in diesem Moment erreichbar sein, Home Assistant nicht.

Die Wallet-Karte zeigt einen Zeitraum und denselben Code. Die Tür prüft weiter nur den Controller. Eine schon gespeicherte Karte bleibt im neuen Zeitraum gültig. Nur der auf der Karte gedruckte Zeitraum wäre veraltet, bis sie neu geladen wird. Dafür braucht der Dienst ein öffentliches HTTPS-Zertifikat und die Entwicklerzertifikate von Apple beziehungsweise Google.

Ob die Nutzdaten in Info-Feld und Mailadresse passen, wird am ersten echten Bild aus dem Controller geprüft.
