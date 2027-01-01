# Infinite Rails Extended · Migration von Python zu Java

**Stand 26.12.2026 · Entwurf zur Entscheidung**

## Ziel und Empfehlung

Wir portieren die beiden Python-Server schrittweise nach Java. Die C#-Mod, die Browseroberfläche und die Spielstände bleiben kompatibel. Der erste Meilenstein ist ein Java-Prototyp, der aufgezeichnete Spielzustände einliest und die Fahrwege von Route 4 korrekt berechnet. Bis zur Freigabe steuert ausschließlich das bisherige Backend das Spiel.

Der Nutzen soll sich an reproduzierbaren Ergebnissen zeigen. Wir messen Antwortzeiten, Speicherbedarf und Aufwand für die Installation. Eine höhere Geschwindigkeit ist eine zu prüfende Hypothese. Neue Betriebsfunktionen und Änderungen der Fahrregeln erhalten eigene Tests und getrennte Änderungen.

## Was heute zusammenarbeitet

| Bestandteil | Aufgabe | Ziel in Java |
|---|---|---|
| [server.py](../backend/server.py) und [tcp_bridge.py](../backend/tcp_bridge.py) | HTTP-API, TCP-Verbindung, Befehle und Bestätigungen | Transport und Befehlsverarbeitung trennen |
| [gleisplan.py](../backend/gleisplan.py) und [topology.py](../backend/topology.py) | Spielstand, Gleisgeometrie, Webserver | Spielstandleser und Webserver |
| [sectors.py](../backend/sectors.py) und [observation.py](../backend/observation.py) | Haltepunkte, Sektoren, Fahrzeugbelegung und Schutzbereiche | Netzmodell und Belegungsprüfung |
| [shuttle.py](../backend/shuttle.py) | Rechtsverkehr, Fahrwege, Reservierungen und Pendelbetrieb | Fahrwegplanung und zustandsbehaftete Betriebssteuerung |
| [local_http.py](../backend/local_http.py) | Gemeinsames HTTP-Verhalten | Gemeinsame HTTP-Konfiguration |
| [TCP-Mod](MOD.md) | Spielzustand und Ausführung der Befehle | Bleibt in C# |
| [Webapp](../webapp/README.md) | Gleisplan und Bedienung | Weiterverwenden |

Die Python-Hilfsprogramme unter [tools](../tools) separat prüfen. Ziel ist ein normaler Spielbetrieb ohne Python-Installation. Entwicklerwerkzeuge dürfen zunächst Python benötigen.

## Technische Entscheidungen für den Prototyp

- **JDK 21, Gradle Wrapper und JUnit 5** als Ausgangspunkt. Der aktuell über PATH gefundene Compiler meldet Java 8 (1.8.0_211). Das Projekt erhält eine eigene JDK-Konfiguration, damit andere lokale Java-Projekte unverändert bleiben.
- **Jackson** für JSON und **Javalin** für HTTP und SSE in kleinen Tests prüfen. TCP über die Java-Standardbibliothek anbinden.
- **Ein Java-Projekt unter java/** mit zwei separat startbaren Betriebsarten für API und Gleisplan. Der Gleisplan soll bei geschlossenem Spiel weiterlaufen. Eine gemeinsame Windows-Distribution mit eigener Laufzeit über jpackage ist der letzte Schritt.
- **Ein zentraler Ablauf für Steuerentscheidungen** verwaltet Reservierungen, Sitzungen und offene Befehle. Langsame Geometrie- und Fahrwegsuchen arbeiten außerhalb dieses Ablaufs auf unveränderlichen Datenständen. Vor der Übernahme Welt, Netz, Zugposition, Steuerfreigabe und zwischenzeitlichen Not-Aus erneut prüfen.
- **Datentypen bewusst wählen.** Port- und Linknummern als long verarbeiten, Gleis-IDs einschließlich negativer Bestandteile als Zeichenketten erhalten. Für Zeitlimits eine monotone Uhr verwenden. Die Uhr in Tests austauschbar machen.

## Schnittstellen, die stabil bleiben müssen

| Schnittstelle | Abnahmekriterium |
|---|---|
| TCP auf 127.0.0.1:65005 | Java meldet sich als Client mit dem Sitzungsschlüssel an. Pro JSON-Datensatz innerhalb von drei Sekunden eine Antwortzeile liefern. Teilnachrichten, große Netze und erneutes Verbinden testen. |
| API auf 127.0.0.1:65003 | Unter /api/v1 die GET-Routen status, trains, vehicles, switches, observation und network sowie POST für switches, drive und shuttle erhalten. |
| Gleisplan auf 127.0.0.1:65004 | Webapp, statische Dateien, `/plan` und den SSE-Stream `/api/v1/events` testen. |
| Schreibzugriffe | Lokale Bindung, Host, Origin, X-Rails-Key, Welt-ID und Steuerfreigabe wie bisher prüfen. Auch Ablehnungen, Fehlertexte und HTTP-Statuscodes vergleichen. |
| Telemetrie | Die bisherigen Fristen von 3 s für den Live-Status und 1,5 s für Netz und Beobachtung erhalten. Steuerbefehle nur auf ausreichend aktuellen Daten ausführen. |
| Fernsteuerung | Sitzungskennung, pulse, nonce, receipts, Ablaufzeiten und Befehlsbündel gegen die [Mod-Dokumentation](MOD.md) und den C#-Code testen. Die Frist der Mod beträgt zunächst 5 s, nach einem gültigen pulse 4 s. |

Die Browseradresse bleibt für lokale Einstellungen gleich. Testserver verwenden eigene Ports und passende Testwerte für Host und Origin.

## Etappen und Freigabekriterien

### 1. Referenzdaten und Testumgebung

- [ ] Die bestehenden Testsuiten ausführen und Ergebnisse dokumentieren.
- [ ] Kleine, reproduzierbare Testdaten für Welt, Netz, Fahrzeuge, Detektoren und Weichen erzeugen. Zusammengehörige Daten aus demselben Aktualisierungszyklus sichern. Keine API-Schlüssel, vollständigen privaten Spielstände oder aktiven Sitzungsdaten einchecken.
- [ ] Eingaben, Zeitverlauf, erwartete Antworten und Steuerentscheidungen getrennt speichern. Zufällige Kennungen konsistent ersetzen, Reihenfolge und Zuordnung der Befehle erhalten.
- [ ] Java-Projekt anlegen und einen isolierten TCP-Test mit einem simulierten Plugin durchführen.

**Freigabe** erfolgt, wenn ein zweiter Entwickler die Tests ohne laufendes Spiel reproduzieren kann und der Windows-Transport einmal erfolgreich getestet wurde.

### 2. Gleisnetz und Fahrwegplanung ohne Spielbetrieb

- [ ] Spielstand, Kurven, Höhen, Weichenpfade und Haltepunkte einlesen. Geometrie aus dem Spielstand mit der Live-Topologie über stabile IDs verbinden.
- [ ] Sektoren, Belegungen, entgleiste Fahrzeuge und unvollständige Meldungen abbilden.
- [ ] Richtungsregeln, kürzeste zulässige Wege, Bahnsteigauslauf sowie feste Kreuzungen portieren. Mehrfach besuchte Stationen anhand ihrer Position im Umlauf unterscheiden.

**Freigabe** erfolgt, wenn Route 4 in beiden Richtungen die erwarteten Gleise und Weichen verwendet und alle unten genannten negativen Fahrwegtests bestehen.

### 3. Webserver und lesende API

- [ ] Gleisplan zunächst gegen die Python-API betreiben. Danach die Java-API mit aufgezeichneten Daten auf Testports starten.
- [ ] JSON-Feldnamen, Typen, fehlende Werte, Fehlerantworten und Datenalter automatisch vergleichen.
- [ ] Gleisplan, Suche und Live-Anzeige im Browser testen. Offlinebetrieb, Weltwechsel und erneutes Laden einschließen.

**Freigabe** erfolgt, wenn die Webapp ohne Anpassung an den Datenformaten funktioniert und veraltete Daten keine Steuerfreigabe vortäuschen.

### 4. Steuerung und Pendelbetrieb im Simulator

- [ ] Manuelle Fahrt, Weichenbefehle, Bestätigungen, Abbruch, Not-Aus und Rückgabe der Steuerung portieren.
- [ ] Pendelbetrieb mit Aufenthalt, Türen, Richtungswechsel, Bremsweg, Reservierungen und Vorrangregeln abbilden.
- [ ] Beide Implementierungen mit denselben aufgezeichneten Zuständen und derselben simulierten Zeit ausführen. Java-Befehle zunächst nur protokollieren.
- [ ] Fehlende Bestätigungen, verspätete Nachrichten, TCP-Abbruch während einer Fahrt und Not-Aus während einer laufenden Fahrwegsuche erzwingen.

**Freigabe** erfolgt, wenn jede abweichende Steuerentscheidung erklärt und geprüft ist. Eine ungeklärte Freigabe eines belegten Abschnitts, ein doppelter Befehl oder ein verspäteter Not-Aus blockiert die Umstellung.

### 5. Kontrollierter Test am Spiel

- [ ] Eine Kopie der Testwelt verwenden. Nur ein Backend darf mit der Mod verbunden sein und Befehle senden.
- [ ] Erst Telemetrie lesen, danach eine Weiche, eine Lok, einen vollständigen Umlauf und schließlich zwei konkurrierende Pendelzüge testen.
- [ ] Antwortzeiten der TCP-Verbindung, Zeitabstände zwischen Steuerimpulsen, Fahrwegplanung, CPU und Speicher bei identischen Szenarien messen. Median, 95. Perzentil und längste Pause für beide Backends dokumentieren.
- [ ] Wiederanbindung an das laufende Spiel sowie Rückkehr zu Python praktisch erproben.

**Freigabe** erfolgt nach einem vollständigen Umlauf einschließlich Zwischenhalten, einem Mehrzugtest ohne unzulässige Freigaben und einem erfolgreichen Rückfalltest.

### 6. Windows-Paket und Umschaltung

- [ ] [Extended.cmd](../Extended.cmd) behält den Spielstart über Steam. [Gleisplan.cmd](../Gleisplan.cmd) startet den unabhängigen Webserver oder öffnet den laufenden Plan.
- [ ] Beim Wechsel des Backends fremde Prozesse auf Port 65003 unangetastet lassen.
- [ ] Wiederanbindung an die laufende TCP-Mod unterstützen. Backend-Auswahl für die Übergangszeit an einer Stelle bündeln.
- [ ] Paket mit eigener Laufzeit auf einem Windows-System ohne installiertes Python oder JDK testen. Installationsanleitung und Rückfallweg aktualisieren.

**Freigabe** erfolgt, wenn sich beide Dienste über die gewohnten Startdateien bedienen lassen. Die Python-Version bis zur Abnahme der Java-Version als ausführbaren Rückfallstand behalten.

## Abnahmeszenarien aus dem Betrieb

### Route 4 als Referenzfall

Für den geprüften Netzstand vom 26.12.2026 gilt folgender Umlauf. Die Entfernungen sind gerundete Vergleichswerte zwischen den Detektoren. Die erste Fahrt ab einer abweichenden Lokposition kann kürzer oder länger sein.

| Von | Nach | Länge | Erwartung |
|---|---|---:|---|
| Dortmund 74000 | Bochum 86327 | 4.329 m | Erster Zwischenhalt |
| Bochum 86327 | Essen 20396 | 7.194 m | Über W61, W79 und die feste Kreuzung W81 |
| Essen 20396 | Bochum 53934 | 7.189 m | Rückfahrt über W80 und W63 |
| Bochum 53934 | Dortmund 74000 | 4.341 m | Danach beginnt der Umlauf erneut |

Für automatische Vergleiche die technischen IDs aus dem Testdatensatz verwenden. Plankürzel wie W81 können sich nach Umbauten ändern. Die Tabelle dokumentiert die Fahrwegplanung. Eine vollständige Fahrt im Spiel ist eine eigene Abnahme.

| Testfall | Erwartetes Verhalten |
|---|---|
| Zwei Züge über verschiedene Pfade derselben festen Kreuzung | Nur ein Zug erhält die gemeinsame Konfliktzone. Kein Stellbefehl an die Kreuzung, kein Wechsel zwischen den Pfaden. |
| Unbekanntes oder gesperrtes Gleisstück | Keine automatische Durchfahrt. |
| Gegenverkehr in Bochum | Ein gesicherter, wartender Zug darf nur vorausliegende Reservierungen abgeben. Ein Zug im Gefahrenbereich behält seinen Schutz. |
| Entferntes Gleis wird ergänzt oder entfernt | Unbetroffene Pendelzüge fahren weiter. |
| Verbindung im geplanten Fahrweg fällt aus | Betroffener Auftrag pausiert. Andere Fahrten separat bewerten. |
| Not-Aus während einer Routenberechnung | Das verspätete Ergebnis darf keinen neuen Auftrag starten. |
| Abbruch und Wiederanbindung | Keine Übernahme alter Fahrbefehle oder fremder Sitzungen. |

## Rückkehr zu Python

1. Im Spiel Züge zum Stillstand bringen, Pendelaufträge beenden und Fernsteuerung abgeben. Bei Verbindungsfehlern den tatsächlichen Stillstand im Spiel prüfen.
2. Java-Dienste kontrolliert beenden und prüfen, ob beide HTTP-Ports und die TCP-Verbindung zur Mod frei sind.
3. Den zuvor getesteten Python-Stand einschließlich passender Startskripte auswählen. Spielstand und Browserprofil unverändert lassen.
4. Falls nötig das Spiel über [Extended.cmd](../Extended.cmd) starten und die Welt laden. [Gleisplan.cmd](../Gleisplan.cmd) starten und den Kartenstream öffnen.
5. Welt-ID, Live-Status, Lokpositionen und Weichen prüfen. Pendelaufträge nach neuer Fahrwegprüfung einzeln starten.

## Erster Arbeitsschritt

Die bestehende Referenz mit diesen Befehlen im Projektverzeichnis prüfen.

~~~powershell
python backend/tests/test_crossing.py
python backend/tests/test_diagnostics.py
python backend/tests/test_tcp_snapshot.py
python backend/tests/test_observation.py
python backend/tests/test_shuttle.py
python backend/tests/test_server.py
python backend/tests/test_control.py
~~~

Anschließend einen Testdatensatz für Route 4 und einen zweiten für die konkurrierenden Fahrten an W81 erstellen. Erst nach dem ersten Vergleich zwischen Java und Python den Aufwand für die restlichen Etappen schätzen.
