# Infinite Rails Extended TCP

Die Mod verwendet die offizielle Mod-API des Spiels. [mod.json](../infinity-rails-extended/mod.json) legt ID, Version und API-Version fest. Der Spielprozess lädt `ExtendedTcp.dll`.

## Verbindung zum Kartenserver

1. Die Mod öffnet auf `127.0.0.1:65005` einen lokalen TCP-Endpunkt und erzeugt pro Spielstart einen Sitzungsschlüssel. Der Pfad steht im Spielprotokoll unter `session key file`.
2. [tcp_bridge.py](../backend/tcp_bridge.py) liest den Schlüssel aus `ModData/local.rails.extended.tcp/session.key` im Datenverzeichnis des Spiels. Nach der Anmeldung bestätigt die Mod die Protokollversion.
3. Bei geladener Welt sendet die Mod JSON-Zeilen mit Zügen, Weichen und Netz. Der Client antwortet auf jeden Datensatz innerhalb von drei Sekunden mit einer Leerzeile oder einem Befehl.
4. Die [Webapp](../webapp/README.md) erhält die Daten über den Kartenserver. Fahr- und Weichenbefehle sendet sie an die lokale HTTP-API auf Port 65003.

Nur ein TCP-Client kann verbunden sein. Wer den Schlüssel besitzt, kann bei aktiver Steuerfreigabe im Einzelspieler Befehle senden. Die Schlüsseldatei privat halten.

## Befehle und Rückmeldungen

Bei `switches.control == true` kann der Client eine Weiche mit Welt-ID, Gleis-ID, erwarteter Stellung und Zielstellung anfordern. Die `nonce` ordnet die spätere Rückmeldung in `switches.result` dem Auftrag zu. `expires` begrenzt seine Gültigkeit.

Die Fernsteuerung einer Lok verwendet die Sitzung des Führerstands. Während der Fahrt muss der Client sie regelmäßig per `pulse` erneuern. Bleibt die Erneuerung aus, bremst die Mod nach etwa vier bis fünf Sekunden. Vor dem Trennen anhalten und den Stillstand im Spiel prüfen.

## Einstieg in den Quellcode

| Aufgabe | Dateien |
| --- | --- |
| Lebenszyklus und TCP-Verbindung | [ExtendedTcpMod.cs](../infinity-rails-extended/ExtendedTcpMod.cs), [LocalEndpoint.cs](../infinity-rails-extended/LocalEndpoint.cs) |
| Spielzustand und Gleisnetz | [Telemetrie](../infinity-rails-extended/ExtendedTcpMod.Telemetry.cs), [Netz](../infinity-rails-extended/ExtendedTcpMod.Network.cs), [Welt](../infinity-rails-extended/ExtendedTcpMod.World.cs), [Beladung](../infinity-rails-extended/ExtendedTcpMod.Load.cs) |
| Befehle und Fahrregelung | [Commands](../infinity-rails-extended/ExtendedTcpMod.Commands.cs), [Driving](../infinity-rails-extended/ExtendedTcpMod.Driving.cs) |
| Fahrwegplanung und Reservierungen | [shuttle.py](../backend/shuttle.py) im Python-Backend |

## Build und Installation

Im Verzeichnis `infinity-rails-extended` den Pfad zur installierten Spielversion angeben. Ohne Argument sucht das Buildskript unter `ExtendedGame/InfiniteRails_Data/Managed`.

```powershell
python build.py "Pfad/zum/Spiel/InfiniteRails_Data/Managed"
python test_tcp.py
```

Der Windows-Test prüft die TCP-Kommunikation mit Testdaten. Die [Installationsanleitung](../infinity-rails-extended/README.md#installation) beschreibt das Entpacken von `dist/ExtendedTcp.zip`. [Protokoll und Beispiele](../infinity-rails-extended/docs/openapi/README.md) erläutern die Nachrichtenfelder.
