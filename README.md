# Infinite Rails Extended

Öffne den Gleisplan deiner **Infinite Rails**-Welt im Browser. Mit der Mod kannst du zusätzlich Züge live verfolgen und im Einzelspieler Weichen stellen.

## Voraussetzungen

| Was möchtest du tun? | Das brauchst du |
| --- | --- |
| Gespeicherte Karte ansehen | Windows oder Linux, einen lokalen Spielstand, einen Browser, **Python** (Windows 3.12, Linux 3), **Node.js 24** (Windows x64) und **pnpm 10** |
| Live-Daten anzeigen | Zusätzlich die mitgelieferte **Mod 0.2.0** und eine geladene Welt auf demselben Rechner |
| Weichen und Züge steuern | Zusätzlich eine freigegebene Einzelspielerwelt, aktuelle Live-Daten und den passenden lokalen Spielstand |

Die Mod wurde für **Infinite Rails 0.8.2** mit der offiziellen Mod-API 1 entwickelt. Sie läuft ohne BepInEx und benötigt für sich allein kein Python. Im Multiplayer und auf Dedicated Servern ist die Steuerung gesperrt.

## Installation und erster Start

### 1. Projekt vorbereiten

Lade das gesamte Repository als ZIP herunter und entpacke es oder klone es mit Git. Öffne den Ordner, in dem diese README und die beiden Startskripte liegen.

Installiere [Python](https://www.python.org/downloads/) und [Node.js 24](https://nodejs.org/en/download). Falls pnpm noch fehlt, führe im Terminal `npm install --global pnpm@10` aus. Prüfe mit `python --version` (Linux `python3 --version`), `node --version` und `pnpm --version`, ob die Programme verfügbar sind.

**Nur die Karte ansehen?** Speichere deine Welt mindestens einmal lokal und gehe direkt zu [Schritt 3](#3-webapp-starten). Das Spiel kann danach geschlossen bleiben.

### 2. Mod für Live-Daten installieren

1. Beende Infinite Rails. Öffne im Projekt die Datei [infinity-rails-extended/dist/ExtendedTcp.zip](infinity-rails-extended/dist/ExtendedTcp.zip).
2. Entpacke den enthaltenen Ordner `ExtendedTcp` in den lokalen `Mods`-Ordner des Spiels. Prüfe, dass `Mods/ExtendedTcp/mod.json` und `Mods/ExtendedTcp/ExtendedTcp.dll` direkt nebeneinander liegen.
3. Starte das Spiel über Steam. Deaktiviere im Mods-Menü eine eventuell vorhandene ältere Extended-Mod und aktiviere **Infinite Rails Extended**.
4. Starte das Spiel neu, lade eine lokale Welt und speichere sie. Lass die Welt für die Live-Anzeige geöffnet.

| System | Wo finde ich den Mods-Ordner? |
| --- | --- |
| Windows | `%USERPROFILE%\AppData\LocalLow\Intolm\InfiniteRails\Mods` in die Adresszeile des Explorers einfügen |
| Linux (nativ) | `~/.config/unity3d/Intolm/InfiniteRails/Mods` |
| Linux (Proton) | In der Steam-Bibliothek unter `steamapps/compatdata/3399920/pfx/drive_c/users/steamuser/AppData/LocalLow/Intolm/InfiniteRails/Mods` |

Halte die Sitzungsdatei `session.key` privat. Wer den Schlüssel besitzt, kann im Einzelspieler Befehle senden. Starte das Spiel unter Linux mit `umask 077`. Weitere Hinweise stehen in der [Mod-Anleitung](infinity-rails-extended/README.md#installation).

### 3. Webapp starten

- **Windows** – Doppelklick auf [start-webapp.cmd](start-webapp.cmd) oder in PowerShell `.\start-webapp.cmd` ausführen.
- **Linux** – Im Projektordner `./start-webapp.sh` ausführen. Fehlt nach dem Entpacken das Ausführungsrecht, verwende `sh start-webapp.sh`.

Beim ersten Start lädt das Skript die Webapp-Abhängigkeiten aus dem Internet, baut die Seite und startet das Python-Backend automatisch. Lass das Terminal geöffnet. Der Browser öffnet den [Gleisplan auf 127.0.0.1:65004](http://127.0.0.1:65004/). Mit dem Zusatz `--no-browser` kannst du die Seite selbst öffnen.

**So erkennst du, dass alles läuft** – Die Karte zeigt den gespeicherten Streckenverlauf. Bei aktiver Mod und geladener Welt aktualisieren sich zusätzlich Spielzeit und Zugpositionen. Speichere nach Änderungen am Gleisnetz erneut, damit die Karte den neuen Verlauf übernimmt.

## Was kann ich damit machen?

| Bestandteil | Funktionen |
| --- | --- |
| [Webapp](webapp/README.md) | Gleisplan durchsuchen, Details zu Gleisen und Fahrzeugen ansehen, Züge verfolgen, Signalzustände und belegte Abschnitte prüfen sowie freigegebene Weichen stellen. |
| [Mod](infinity-rails-extended/README.md) | Spielzustand etwa zweimal pro Sekunde lokal über TCP bereitstellen und im Einzelspieler Weichen- und Lokbefehle ausführen. Eigene Programme können die Schnittstelle nutzen. |
| [Backend](backend/server.py) | Spielstand und Live-Daten zusammenführen, belegte Abschnitte berechnen und über die lokale API Loks steuern sowie [Pendelfahrten](#pendelbetrieb-im-backend) prüfen, starten und überwachen. |

**Erste Schritte auf der Karte** – Ziehe die Karte zum Verschieben und zoome mit dem Mausrad. Öffne die Suche mit `Strg + K`. Ein Klick zeigt Details, ein Doppelklick auf einen Zug folgt ihm. **Ein Doppelklick auf eine freigegebene Weiche stellt sie um.**

Halte ferngesteuerte Züge vor dem Neuladen oder Schließen der Seite an und prüfe den Stillstand. Bei einem Verbindungsabbruch können die zuletzt bestätigten Positionen sichtbar bleiben. Beende den Kartenserver mit `Strg + C` im Terminal.

## Wenn etwas fehlt

- **Keine Karte** – Öffne den [gespeicherten Plan](http://127.0.0.1:65004/plan) und prüfe, ob die Welt lokal gespeichert ist. Unter Linux kannst du den Ordner mit `Worlds` und `Player.log` selbst angeben, etwa bei einer anderen Steam-Bibliothek.
  ```sh
  INFINITE_RAILS_DATA="/pfad/zu/Intolm/InfiniteRails" ./start-webapp.sh
  ```
- **Karte da, aber keine Live-Daten** – Lass die Karte geöffnet und prüfe den [API-Status](http://127.0.0.1:65003/api/v1/status). Kontrolliere, ob die Mod aktiv und die Welt geladen ist. Beende gegebenenfalls den Beispielclient `observe.py`, da die Mod nur eine TCP-Verbindung gleichzeitig annimmt.
- **Steuerung gesperrt** – Prüfe, ob du im Einzelspieler bist, die Live-Daten aktuell sind und der gespeicherte Plan zur geladenen Welt gehört.

## Betrieb und Entwicklung

Unter Linux kannst du mit `./restart-backend.sh --check` in einem zweiten Terminal prüfen, ob der Kartenserver erreichbar ist. `./restart-backend.sh` startet diesen Prozess samt integrierter TCP-Anbindung neu. Dabei werden Live-Verbindungen kurz unterbrochen. Ein separat laufender API-Server bleibt aktiv. Der Windows-Neustart mit Übergabe pausierter Pendelaufträge ist unter Linux nicht verfügbar.

### Passwort und Zugriff im LAN

1. Kopiere bei der ersten Einrichtung [config.example.json](backend/config.example.json) nach `backend/config.json`. Setze `controlPassword` auf ein eigenes Passwort und belasse `sessionTimeoutMinutes` bei 30 (zulässig sind 1 bis 1440 Minuten). Die Datei enthält das Passwort im Klartext. Beschränke die Leserechte auf das Serverkonto.
2. Starte den Kartenserver und gegebenenfalls die separate Steuerungs-API neu. Bei leerem Passwort oder fehlender bzw. ungültiger Konfiguration bleibt die Steuerung gesperrt.
3. Öffne `http://<IPv4-Adresse-des-Servers>:65004`. Der Kartenserver lauscht auf allen IPv4-Schnittstellen. Erlaube in der Firewall TCP 65004 nur für das vertrauenswürdige LAN. Ports 65003 und 65005 bleiben lokal. HTTP überträgt Passwort und Sitzungsschlüssel unverschlüsselt. Vermeide eine öffentliche Portweiterleitung.
4. Über das Schloss im Kopfbereich gibst du die Steuerung für deinen Browser-Tab frei. Die Anmeldung bleibt beim Neuladen erhalten. Nach 30 Minuten ohne angenommenen manuellen Steuerbefehl erscheint das Schloss erneut. Live-Daten, Keepalives und automatische Fahrten verlängern die Sitzung nicht.

Der Passwortschutz gilt für die Web-API. Die Mod muss die Steuerung der geladenen Welt ebenfalls freigeben. Direkte lokale TCP-Clients verwenden weiterhin den eigenen Mod-Schlüssel.

### Datenfluss

| Port und Bindung | Aufgabe |
| --- | --- |
| 65004 · HTTP · LAN | [gleisplan.py](backend/gleisplan.py) liefert die Nuxt-Webapp, den gespeicherten Plan unter `/plan` und Live-Daten als Server-Sent Events unter `/api/v1/events`. |
| 65003 · HTTP · lokal | [server.py](backend/server.py) verarbeitet Steuerbefehle der [Webapp](webapp/app/core/api/client.ts) unter `/api/v1/`. |
| 65005 · TCP · lokal | Die [C#-Mod](docs/MOD.md) liefert Spielzustände und nimmt Befehle entgegen. |

[viewer_events.py](backend/viewer_events.py) nutzt eine bereits laufende API auf Port 65003. Fehlt sie, stellt der Kartenserver bei aktivem Stream über [tcp_bridge.py](backend/tcp_bridge.py) die Verbindung zum Spiel her und betreibt die API selbst. Die Mod bedient jeweils einen TCP-Client. Vor dem Einsatz des Beispielclients den Kartenstream schließen.

[restart-backend.cmd](restart-backend.cmd) setzt eine separate Spielkopie unter `ExtendedGame` voraus und ist für den Steam-Start ungeeignet.

### Karte und Live-Daten

`current()` gleicht Name und Seed des letzten Ladeeintrags mit den lokalen Welten ab. Fehlt der Eintrag, verwendet es die zuletzt geänderte `world.json`. [topology.py](backend/topology.py) fasst zusammenhängende Gleisstücke bis zur nächsten Weiche oder zum Gleisende zusammen. Der Browser übernimmt einen neuen Plan, wenn sich `worldId` oder `saved` ändert.

Für die aktuelle Belegung ordnet [sectors.py](backend/sectors.py) die Melder dem Netz zu. [observation.py](backend/observation.py) berechnet daraus und aus den Fahrzeugpositionen die belegten Abschnitte.

## Pendelbetrieb im Backend

Bei `POST /api/v1/shuttle` mit `preview` oder `start` erzeugt `shuttle_request()` ein [Shuttle](backend/shuttle.py) aus Anfrage, Live-Daten und `gleisplan.current()`. Dabei importiert **server.py das Modul gleisplan.py direkt**. Der Plan wird in diesem Fall im API-Prozess gelesen. Nur `start` speichert den Auftrag für die weitere Ausführung.

Für die Fahrwegsuche ist `route()` in [shuttle.py](backend/shuttle.py) der Einstieg. Bei fehlender Bestätigung prüft `dispatch()` den letzten Befehl und kann den Pendelbetrieb pausieren. Manuelle Fahrbefehle kommen über `/api/v1/drive` und nutzen denselben Platz für `command`.

Die Vorschau prüft alle Teilstrecken einschließlich Auslauf. Beim nächsten Halt nutzt der Zug den vorab geprüften Fahrweg und bestimmt die Lage des gesamten Zuges anhand der Achsen. Der Bremsbeginn im letzten Abschnitt berücksichtigt den gemessenen Auslauf früherer Halte desselben Auftrags.

Der Aufenthalt beginnt mit dem gesicherten Stillstand. Die Automatik wartet die eingestellte Zeit und fährt bei freiem Fahrweg und geschlossenen Türen weiter. Sie sendet keine Türbefehle und löst keinen Fahrgastwechsel aus. Manuell geöffnete Türen müssen vor Abfahrt wieder geschlossen werden.

Bei einem Verbindungsabbruch bremst die Mod nach Ablauf der Steuerfreigabe. Die API fordert beim Wiederverbinden in derselben Welt einen Stopp an. Prüfe vor **Fortsetzen** Position und Zustand. Eine geänderte Welt verwirft die Aufträge.

Das Betriebsprotokoll lässt sich mit `Get-Content .\logs\betrieb.log -Encoding utf8 -Tail 30 -Wait` verfolgen.

Die API schreibt Zustandswechsel in `logs/pendelbetrieb.jsonl`. Bei Störungen enthält der Eintrag auch Achsen, Fahrweg, Weichenstellungen, Reservierungen und andere Fahrzeuge. Die Dateien bleiben lokal. Nach 5 MB beginnt eine neue Datei, bis zu vier Vorgänger bleiben erhalten.

## Tests

Im Hauptverzeichnis mit PowerShell ausführen. Die beiden Servertests verwenden eigene Ports und Pipes.

```powershell
python backend/tests/test_crossing.py
python backend/tests/test_tcp_snapshot.py
python backend/tests/test_observation.py
python backend/tests/test_shuttle.py
python backend/tests/test_diagnostics.py
python backend/tests/test_server.py
python backend/tests/test_control.py
```
