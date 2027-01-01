# Infinite Rails Extended 0.2.0

Eigenständige Mod für die offizielle Mod-API 1. Entwickelt gegen Infinite Rails 0.8.2.
Die Mod stellt lokale Telemetrie über TCP bereit und verarbeitet im Einzelspieler auch Fahr- und Weichenbefehle. Sie enthält keine Weboberfläche und startet keine externen Programme.

## Installation

1. Spiel beenden. Den Ordner `ExtendedTcp` aus `dist/ExtendedTcp.zip` in den lokalen Mods-Ordner entpacken. Darin liegen direkt `mod.json` und `ExtendedTcp.dll`.
2. Im Mods-Menü die bisherige Extended-Mod deaktivieren, damit keine zwei Steuerungen gleichzeitig eingreifen. Infinite Rails Extended aktivieren und das Spiel neu starten.
3. Im Spielprotokoll nach `session key file` suchen. Dieser Eintrag enthält den Pfad zur Schlüsseldatei. Pro Spielstart entsteht ein neuer Schlüssel. Den Datenordner nur für das Spielkonto zugänglich machen. Unter Linux mit privater umask 077 starten.
4. Optional für den Verbindungstest eine Welt laden und im Verzeichnis `infinity-rails-extended` `python observe.py "Pfad/zur/session.key"` aufrufen. Unter Linux ggf. `python3` verwenden. Der Beispielclient benötigt nur die Standardbibliothek und liest ausschließlich Daten. Mit Strg+C beenden.

Die Mod benötigt weder Python noch BepInEx. Infinite Rails über Steam starten. [start-webapp.cmd](../start-webapp.cmd) startet den Kartenserver mit TCP-Unterstützung. Den Beispielclient und den Kartenstream einzeln verwenden.

## Schnittstelle v1

[OpenAPI 3.1 mit TCP-Ablauf und Nachrichtenschemas](docs/openapi/openapi.yaml) · [Zugriffe und Beispiele](docs/openapi/README.md)

Ein Client auf demselben Rechner verbindet sich mit 127.0.0.1 Port 65005. Keine Portfreigabe einrichten. Die Verbindung ist unverschlüsselt. Wer den Schlüssel besitzt, darf im Einzelspieler auch steuern.

- UTF-8, eine Nachricht pro Zeile, Abschluss LF. Die erste Zeile enthält den Schlüssel als Klartext ohne Anführungszeichen. Die Antwort lautet `{"protocol":1}`.
- Bei verfügbarer Welt folgt ungefähr alle 500 ms ein JSON-Objekt mit `trains`, `switches`, `network`, `dedicated` und `duplex`. Nur `switches.control == true` erlaubt Befehle.
- Innerhalb von drei Sekunden pro Datensatz genau eine Zeile zurücksenden. Leere Zeile für reine Beobachtung oder ein JSON-Objekt mit maximal 65536 Zeichen. Nach einem Verbindungsabbruch erneut anmelden.
- Weichenbefehl mit `worldId`, `id` (Gleis-ID als String), `expected` (aktuelle Stellung), `target` (Zielstellung), eindeutiger `nonce` (String) und `expires` (kurzfristiges Ablaufdatum in Unix-Millisekunden). Rückmeldung unter `switches.result` anhand der nonce prüfen.
- Lokbefehle verwenden dieselben Felder für Welt, ID, nonce und Ablauf. Lok-ID aus `switches.cabs`. Dazu `session` aus dem Führerstand oder leerer String und `mode` aus manual, cruise, stop, gear, release, openDoors, closeDoors. Für manual ist value −100 bis 100 (Bremse bis Leistung), für cruise 1 bis 120 km/h, für gear 0 bis 2.
- Bei aktiver Fahrt regelmäßig `{"worldId":123,"pulse":["aktuelle-session"]}` mit tatsächlichen Werten senden. Ohne Erneuerung bremst die Steuerung nach rund vier bis fünf Sekunden. Vor dem Trennen anhalten und Stillstand prüfen.

## Welt und Beladung ab Version 0.2.0

Jeder angemeldete lokale TCP-Client erhält auch den Weltnamen, den lokalen Kontostand und die Namen von Bahnhöfen und Signalen. Die Mod liest diese Angaben zur Laufzeit. Sie legt weder eine Kopie des Spielstands noch eine Transaktionsliste an. Vor der Weitergabe eigener TCP-Mitschnitte diese Angaben prüfen.

[Welt, Wetter und Ladung im TCP-Protokoll](docs/openapi/README.md#welt-und-beladung)

## Plattformen und Tests

Die DLL nutzt System.Net.Sockets. Windows und Linux sind Zielplattformen. Dedicated Server und Multiplayer haben keinen Schreibzugriff. Ob der jeweilige Server die Mod lädt und alle Fahrzeugdaten bereitstellt, muss am Server geprüft werden.

`python build.py` verwendet standardmäßig die vorhandene lokale Spielkopie. Alternativ `python build.py "Pfad/zu/InfiniteRails_Data/Managed"`. Compiler unter Windows ist csc, unter Linux mcs. Über CSC lässt sich ein anderer Compilerpfad angeben.

`python test_tcp.py` prüft unter Windows die TCP-Klasse mit Testdaten, Anmeldung, Ablehnung ungültiger Schlüssel, Antworten und Wiederverbindung. Spielphysik und Serverbetrieb sind davon nicht abgedeckt.

## Orientierung im Quellcode

Die Teile von `ExtendedTcpMod` teilen sich den Zustand einer Mod-Instanz. Der Einstieg liegt in `ExtendedTcpMod.cs`. Pro Frame aktualisiert `Update` die Fahrsteuerung. Alle 500 ms verarbeitet es anschließend die wartende Antwort und veröffentlicht einen neuen Datensatz.

| Datei | Aufgabe |
| --- | --- |
| LocalEndpoint.cs | TCP-Verbindung, Anmeldung und Austausch von JSON-Zeilen |
| ExtendedTcpMod.Commands.cs | Übergabe vom TCP-Thread an den Spielthread, Befehlsprüfung, Quittungen und Weichen |
| ExtendedTcpMod.Driving.cs | Führerstand, Türen, Fahrregler und Überwachung der Sitzung |
| ExtendedTcpMod.Telemetry.cs | Daten für Züge, Fahrzeuge, Führerstände und Weichen zusammenstellen |
| ExtendedTcpMod.World.cs | Uhrzeit, Wetter, lokales Konto und Infrastruktur |
| ExtendedTcpMod.Load.cs | Fahrgastzahl und Fracht je Fahrzeug |
| ExtendedTcpMod.Network.cs | Gleisnetz, Detektoren und weitere Streckendaten erfassen |

Der TCP-Thread darf keine Spielobjekte auslesen. Er übergibt Befehle über `Receive` und versendet die auf dem Spielthread erstellten Momentaufnahmen. Der TCP-Test lässt das Betriebssystem einen freien lokalen Port wählen.
