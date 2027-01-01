# Infinite Rails Extended

Der Browser legt zwei Datenquellen übereinander. Der **Spielstand** liefert den Streckenverlauf. Das **laufende Spiel** liefert unter anderem Zugpositionen und Weichenstellungen. Deshalb kann der Gleisplan schon sichtbar sein, während die Live-Anzeige noch fehlt.

## Projektübersicht

[restart-backend.cmd](restart-backend.cmd) verbindet die API bei Verwendung von `ExtendedGame` erneut mit einem laufenden Spiel. Klicke vorher auf **Alle pausieren**, warte auf Stillstand und Bremsbestätigung und gib die manuelle Fernsteuerung ab. Das Skript prüft alle Aufträge vor dem Neustart. Nach der erneuten Verbindung mit demselben Spiel bleiben die Züge pausiert. Mit **Fortsetzen** gibst du jeden Zug einzeln frei. Für eine Prüfung ohne Neustart verwende `restart-backend.cmd -Check`. Die Übergabe gilt nur für den Neustart über das Skript bei laufendem Spiel.

| Ordner | Inhalt |
|---|---|
| [backend](backend) | Python-Server, Fahrwegplanung und Telemetrie |
| [frontend](frontend) | Weboberfläche, Gleisplan und Stellwerk |
| [config](config) | Zuordnung der Weichen im Stellwerk |
| [plugin](plugin) | C#-Quellcode, Buildskript und kompilierte DLL in `bin` |
| [tools](tools) | Neustartskript, Spielstandsanalyse und Tacho |
| [tests](tests) | Tests der Server und der Spiellogik |
| [docs](docs) | Mod, Weichen und Spiel-API |
| [dependencies](dependencies) | Loader und Archiv |
| `ExtendedGame` | Lokale Spielinstallation |

## Start unter Windows

1. Für Live-Daten einmalig [Infinite Rails Extended TCP installieren](infinity-rails-extended/README.md#installation) und im Mods-Menü aktivieren.
2. Infinite Rails über Steam starten. Eine lokale Welt laden und nach Änderungen am Gleisnetz speichern.
3. [start-webapp.cmd](start-webapp.cmd) prüft den Webapp-Build, baut ihn bei Bedarf neu und öffnet den [Gleisplan](http://127.0.0.1:65004/). Mit `start-webapp.cmd --no-browser` bleibt der Browser geschlossen.

Für die reine Kartenansicht reicht Schritt 3 mit einem lokalen Spielstand. Voraussetzungen, Bedienung und Entwicklung stehen in der [Webapp-Anleitung](webapp/README.md).

## Start unter Linux

Für den Build werden Python 3, Node.js 24 und pnpm 10 benötigt. Im Projektverzeichnis ausführen:

```sh
./start-webapp.sh
```

Der erste Start installiert die Webapp-Abhängigkeiten und baut die Seite. Mit `./start-webapp.sh --no-browser` bleibt der Browser geschlossen. Die [Webapp](http://127.0.0.1:65004/) läuft im Vordergrund. Strg+C beendet sie.

Für Live-Daten Infinite Rails mit aktivierter TCP-Mod starten und eine Welt laden. Die Webapp sucht die Spielstände im Unity-Verzeichnis und in den üblichen Steam- und Flatpak-Proton-Verzeichnissen. Bei einer anderen Steam-Bibliothek den Ordner angeben, der `Worlds` und `Player.log` enthält:

```sh
INFINITE_RAILS_DATA="/pfad/zu/Intolm/InfiniteRails" ./start-webapp.sh
```

In einem zweiten Terminal prüft `./restart-backend.sh --check` die Erreichbarkeit des Linux-Prozesses. `./restart-backend.sh` startet diesen Prozess samt integrierter TCP-Anbindung neu. Dabei werden Live-Verbindungen kurz unterbrochen. Ein separat laufender API-Server bleibt aktiv. Der Windows-Neustart mit Übergabe pausierter Pendelaufträge ist unter Linux nicht verfügbar.

## Laufzeitarchitektur

Die [Entwicklerdoku zur Telemetry.dll](docs/MOD.md) beschreibt den gesamten spielinternen Teil der Mod, den Austausch mit Python, die Fahrregelung und den Build.

### Komponentendiagramm

Alle Komponenten laufen auf demselben Windows-Rechner. **BepInEx lädt die Mod direkt in den Spielprozess.** Webserver und API laufen jeweils in einem eigenen Python-Prozess.

```mermaid
flowchart TB
    UI["Browser<br/>gleisplan.html + JavaScript"]
    Web["Gleisplan-Webserver<br/>gleisplan.py · Port 65004"]
    API["Telemetrie- und Steuerungs-API<br/>server.py · Port 65003"]

    subgraph Game["Spielprozess · InfiniteRails.exe"]
        Mod["IMod<br/>Telemetry.dll"]
        Unity["Unity-Spielwelt<br/>Züge, Gleise und Weichen"]
        Mod <-->|"C# · Zustand lesen und Befehle ausführen"| Unity
    end

    UI -->|"HTTP GET · Oberfläche, Plan und Live-Daten"| Web
    Web -->|"HTTP GET · Live-Daten"| API
    UI -->|"HTTP POST · Steuerbefehle"| API
    API <-->|"Windows Named Pipe"| Mod
```

Die **HTTP-Pfeile** zeigen vom Aufrufer zum Ziel. Beim Lesen von Live-Daten vermittelt der Webserver. Beim Stellen einer Weiche spricht der Browser die API direkt an. Über die **Pipe** sendet die Mod den Spielzustand an die API und erhält in der Antwort gegebenenfalls einen Befehl.

### Verbindungsaufbau und Endpunkte

Das System hat drei lokale Prozesse und einen Browser-Client. Die Pfeile zeigen jeweils, **wer eine Verbindung oder Anfrage startet**. Die Antwort kommt über dieselbe Verbindung zurück.

```text
Browser (gleisplan.html)
  |
  +-- GET  /plan, /trains, /switches, ... --> gleisplan.py :65004
  |                                              |
  |                                              +-- /plan liest Spielstand
  |                                              |
  |                                              +-- Live-GETs an :65003
  |
  +-- POST /api/v1/{switches,drive,shuttle} -> server.py :65003
                                                  |
                                             Pipe-Server
                                                  ^
                                                  | verbindet sich
                                             Pipe-Client
                                                  |
                                     InfiniteRails.exe (Telemetry.dll)
```

Beide HTTP-Server binden an `127.0.0.1`. Das Spiel spricht ausschließlich über die Windows Named Pipe `\\.\pipe\InfiniteRailsExtended` mit der API.

| Komponente | Einstieg im Code | Verantwortlich für |
| --- | --- | --- |
| Browser | [gleisplan.html](frontend/gleisplan.html) · `plan()`, `update()`, `switches()`, `observeBlocks()` | Plan und Live-Daten abrufen, zusammenführen und zeichnen. Ausstehende Befehle anhand ihrer `nonce` verfolgen. |
| Webserver | [gleisplan.py](backend/gleisplan.py) · `Handler.do_GET()` | HTML und JavaScript ausliefern, Spielstand lesen, Live-Anfragen weiterleiten. |
| API | [server.py](backend/server.py) · `Api`, `receive()`, `reply()` | Letzten Spielzustand halten, HTTP-Anfragen bearbeiten und Befehle mit dem Plugin austauschen. |
| IMod-Plugin | [Telemetry.cs](plugin/Telemetry.cs) · `OnLoad()`, `Send()`, `Update()`, `Apply()` | Spielzustand aus Unity lesen, Daten übertragen und eingehende Befehle im Spiel prüfen und ausführen. |

## Lesepfad · Wie entsteht die Karte?

### Gespeicherte Geometrie

Das [Weichenverzeichnis](docs/WEICHEN.md) erklärt die Koordinatenberechnung und listet für die Welt „Fungaming?!“ die Plankürzel, Anschlüsse und technischen IDs auf. Es beschreibt auch, wo der Generator eigene Anzeigenamen speichert.

```text
gleisplan.html   plan()                    beim Start und alle 15 Sekunden
                   |
                 GET /plan
                   |
gleisplan.py     Handler.do_GET()
                   +-- current()           Welt anhand von Player.log auswählen
                         +-- network()     world.json und Weltdaten auswerten
                               +-- topology.trace()   Gleisverbindungen verfolgen
                               +-- sectors.markers()  Melder im Plan verorten
```

`current()` gleicht Name und Seed des letzten Ladeeintrags mit den lokalen Welten ab. Fehlt der Eintrag, verwendet es die zuletzt geänderte `world.json`. [topology.py](backend/topology.py) fasst zusammenhängende Gleisstücke bis zur nächsten Weiche oder zum Gleisende zusammen. Der Browser übernimmt einen neuen Plan, wenn sich `worldId` oder `saved` ändert.

### Live-Zustand

`Telemetry.Update()` legt den aktuellen Zustand in `latest` ab. Der Hintergrundthread `Send()` übernimmt ihn per `Interlocked.Exchange`, sendet eine JSON-Zeile und wartet auf eine Antwortzeile. Ein neuer Zustand kann einen noch ungesendeten überschreiben. Der Datenstrom eignet sich deshalb für die aktuelle Anzeige, aber nicht als vollständiges Ereignisprotokoll.

In [server.py](backend/server.py) liest der Thread `receive()` die Pipe und ersetzt `snapshot = (stamp, trains, switches)`. `stamp` ist die lokale Empfangszeit aus `time.monotonic()`. Das Netzwerk steckt intern in `switches["_network"]`. Die HTTP-Handler lesen diesen Speicherstand unabhängig vom Empfangsthread.

| GET am Webserver | GET an der API | Was der Browser erhält |
| --- | --- | --- |
| `/plan` | lokal berechnet | Gespeicherte Geometrie, Gleis-IDs, Weichen und Melder |
| `/trains` | `/api/v1/trains` | Züge mit ihren Fahrzeugen |
| `/switches` | `/api/v1/switches` | Weichenstellungen, Führerstände, Steuerfreigabe, letztes Ergebnis und Pendelstatus |
| `/network` | `/api/v1/network` | Aktuelles Gleisnetz aus dem Plugin mit Welt-ID |
| `/observation` | `/api/v1/observation` | Aus Netz, Zügen und Meldern berechnete Blockbelegung |

Für `/observation` ordnet [sectors.py](backend/sectors.py) mit `for_world()` die gespeicherten Melder dem Netz zu. [observation.py](backend/observation.py) berechnet mit `observe()` die Belegung. Diese Auswertung erteilt keine Fahrfreigaben.

**Wichtig beim Debuggen** — Die GETs laufen unabhängig voneinander und können unterschiedliche Zeitpunkte abbilden. Die UI vergleicht die `worldId` von Plan und Weichendaten beziehungsweise Beobachtung. Die Zugliste selbst enthält keine übergeordnete Welt-ID.

## Schreibpfad · Eine Weiche stellen

Der Browser sendet Schreibzugriffe direkt an Port 65003. Die API prüft `Origin`, `Host` und `X-Rails-Key`. Den Schlüssel liefert `GET /switches` bei aktivierter Steuerung. Das folgende Beispiel zeigt den erfolgreichen Ablauf. Der GET-Proxy auf Port 65004 ist im letzten Schritt zusammengefasst.

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as server.py
    participant Game as Telemetry.dll
    UI->>API: POST /api/v1/switches
    API->>API: issue() prüft und speichert command
    API-->>UI: 202 mit nonce
    Game->>API: Send() liefert nächsten Snapshot
    API-->>Game: reply() liefert command mit nonce
    Game->>Game: Update() ruft Apply() auf
    Game->>API: Späterer Snapshot mit result
    API-->>Game: Leere Antwort bei Leerlauf
    UI->>API: GET /switches über Port 65004
    API-->>UI: result mit nonce und status
```

Beispiel für die Nutzdaten von `setTarget(p, target, expected)` mit fiktiven IDs und gekürzter `nonce`:

```json
{"worldId":42,"id":"17","expected":0,"target":1}
```

| Schritt | Daten | Bedeutung |
| --- | --- | --- |
| HTTP-Antwort | `{"message":"abc123"}` | HTTP 202 bestätigt die Annahme durch `issue()`. |
| Spätere Antwort von `GET /switches` | `{"result":{"nonce":"abc123","status":"ok"}}` | Ausschnitt der Spielrückmeldung. Die UI ordnet das Ergebnis über dieselbe `nonce` zu. |

**Warum kann ein Befehl hängen bleiben?** Die API hat genau einen Platz für `command`. Unter `lock` koordiniert sie HTTP-Anfragen und Pipe-Antworten. Erst wenn das Plugin einen Snapshot mit `duplex=true` sendet, kann `reply()` den Auftrag zurückgeben. Bis zur passenden Rückmeldung oder zum Ablauf nach 2,5 Sekunden kann derselbe Auftrag erneut übertragen werden. Im Plugin verhindert `lastNonce` die direkte Wiederholung. `Send()` übergibt den Auftrag über `pending` an den Unity-Thread.

| Antwort beim Weichen-POST | Im Code prüfen |
| --- | --- |
| `400 invalid` | Feldtypen und Zielstellung gegen `counts[id]` prüfen. |
| `403` | Browser-Herkunft, Zielhost und Schlüssel in `Api.do_POST()` prüfen. |
| `409 stale` | Welt oder aktuelle Stellung weicht von `worldId` beziehungsweise `expected` ab. |
| `409 busy` / `409 occupied` | Ein Auftrag ist offen oder der Pendelbetrieb reserviert die Weiche. |

## Pendelbetrieb · Wer trifft die Fahrentscheidung?

Bei `POST /api/v1/shuttle` mit `preview` oder `start` erzeugt `shuttle_request()` ein [Shuttle](backend/shuttle.py) aus Anfrage, Live-Daten und `gleisplan.current()`. Dabei importiert **server.py das Modul gleisplan.py direkt**. Der Plan wird in diesem Fall im API-Prozess gelesen. Nur `start` speichert den Auftrag für die weitere Ausführung.

Bei jedem neuen Duplex-Paket läuft im API-Prozess folgender Aufrufpfad:

```text
receive() -> reply() -> dispatch()
                          +-- Welt und Steuerfreigabe prüfen
                          +-- Ergebnis des letzten Auftrags auswerten
                          +-- Shuttle.step() aufrufen, wenn kein Auftrag offen ist
                          +-- ggf. enqueue() für den nächsten Befehl
```

Für die Fahrwegsuche ist `route()` in [shuttle.py](backend/shuttle.py) der Einstieg. Bei fehlender Bestätigung prüft `dispatch()` den letzten Befehl und kann den Pendelbetrieb pausieren. Manuelle Fahrbefehle kommen über `/api/v1/drive` und nutzen denselben Platz für `command`.

### Pendelbetrieb ab 0.11.0

Die Vorschau prüft alle Teilstrecken einschließlich Auslauf. Beim nächsten Halt nutzt der Zug den vorab geprüften Fahrweg und bestimmt die Lage des gesamten Zuges anhand der Achsen. Der Bremsbeginn im letzten Abschnitt berücksichtigt den gemessenen Auslauf früherer Halte desselben Auftrags.

Der Aufenthalt beginnt mit dem gesicherten Stillstand. Die Automatik wartet die eingestellte Zeit und fährt bei freiem Fahrweg und geschlossenen Türen weiter. Sie sendet keine Türbefehle und löst keinen Fahrgastwechsel aus. Manuell geöffnete Türen müssen vor Abfahrt wieder geschlossen werden.

Bei einem Verbindungsabbruch bremst die Mod nach Ablauf der Steuerfreigabe. Die API fordert beim Wiederverbinden in derselben Welt einen Stopp an. Prüfe vor **Fortsetzen** Position und Zustand. Eine geänderte Welt verwirft die Aufträge.

Im Gleisplan zeigt **Betriebsprotokoll · Live** die letzten 150 Ereignisse des API-Prozesses, gefiltert nach der aktuellen Welt. Mit **Nur Weichen** oder einem Suchbegriff wie `F75` oder `W64` lassen sich einzelne Vorgänge verfolgen. Die lesbare Datei `logs/betrieb.log` enthält auch alle zehn Sekunden einen Zwischenstand bei aktiven Fahrten. PowerShell zeigt neue Zeilen mit `Get-Content .\logs\betrieb.log -Encoding utf8 -Tail 30 -Wait` an.

Manuelle Weichenbefehle aus dem Gleisplan und automatische Aufträge werden mit Sollstellung und Rückmeldung erfasst. **Im Spiel beobachtet** bezeichnet einen Wechsel zwischen zwei Telemetriepaketen ohne passende Bestätigung. Dabei sind Urheber und mögliche weitere Wechsel zwischen den Paketen unbekannt.

Die API schreibt Zustandswechsel in `logs/pendelbetrieb.jsonl`. Bei Störungen enthält der Eintrag auch Achsen, Fahrweg, Weichenstellungen, Reservierungen und andere Fahrzeuge. Die Dateien bleiben lokal. Nach 5 MB beginnt eine neue Datei, bis zu vier Vorgänger bleiben erhalten.

## Tests

Im Hauptverzeichnis mit PowerShell ausführen. Die beiden Servertests verwenden eigene Ports und Pipes.

```powershell
python tests/test_observation.py
python tests/test_shuttle.py
python tests/test_diagnostics.py
python tests/test_server.py
python tests/test_control.py
```

Mit `./plugin/build.ps1 -BuildOnly` lässt sich die DLL ohne Installation in das Spiel kompilieren.

## Wo ändere oder prüfe ich etwas?

| Aufgabe | Einstieg |
| --- | --- |
| Kartenanzeige und Bedienung ändern | [gleisplan.html](frontend/gleisplan.html) |
| Manuell platzierte Weichen auf den Tafeln ändern | [tafel.js](frontend/tafel.js) |
| Automatische Anordnung ändern | [generator.js](frontend/generator.js) |
| Plugin nach C#-Änderungen neu bauen | Bei geschlossenem Spiel in PowerShell `./plugin/build.ps1` ausführen. [Das Skript](plugin/build.ps1) kompiliert gegen die DLLs aus `ExtendedGame` und startet den Spielabgleich zur Installation. |
| Plan fehlt oder zeigt eine alte Strecke | [Gespeicherten Plan prüfen](http://127.0.0.1:65004/plan) und Weltname sowie Speicherzeit vergleichen. |
| Live-Anzeige fehlt | [API-Status prüfen](http://127.0.0.1:65003/api/v1/status). Bei `live: false` fehlen aktuelle Daten. Die Grenze liegt bei drei Sekunden, für Netz und Blockbeobachtung bei 1,5 Sekunden. |
| Steuerung fehlt | In [den Weichendaten](http://127.0.0.1:65004/switches) `control` prüfen und `worldId` mit dem Plan vergleichen. |
