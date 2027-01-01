# Hilfsprogramme für Infinity Rails Extended

Alle Beispiele gehen davon aus, dass PowerShell im Ordner `tools` geöffnet ist. Vom Projektverzeichnis aus gelangst du mit `Set-Location .\tools` dorthin.

| Skript | Zweck | Datenquelle |
| --- | --- | --- |
| `inspect-game.ps1` | Klassen und Felder untersuchen | Installierte Spielversion |
| `rails.py` | Fahrzeugdaten und Logmeldungen verfolgen | Spielstände und `Player.log` |
| `Server-Neustart.ps1` | Backend bei laufendem Spiel neu starten | Extended-Spielinstanz und lokaler Server |

Die ersten beiden Skripte lesen ausschließlich Daten. Der Serverneustart kann den laufenden Python-Server beenden und ersetzen.

## Spielstruktur untersuchen

`inspect-game.ps1` liest die Metadaten von `InfiniteRails_Data\Managed\Assembly-CSharp.dll`. Es gibt die Modulkennung (MVID), Felder und Eigenschaften mit öffentlichem Getter für ausgewählte Klassen aus. Dazu gehören die Zug-, Signal- und Industrieverwaltung sowie Welt-, Zeit- und Wetterdaten. Nach einem Spielupdate kannst du die Ausgabe mit einer früheren Version vergleichen.

Verwende Windows PowerShell 5.1 für die verwendete .NET-Framework-Funktion `ReflectionOnlyLoadFrom`.

```powershell
# Standardpfad E:\SteamLibrary\steamapps\common\Infinite Rails
.\inspect-game.ps1

# Beispiel für einen anderen Installationsordner
.\inspect-game.ps1 -GameDir 'D:\SteamLibrary\steamapps\common\Infinite Rails'
```

## Spielstände und Logmeldungen auslesen

`rails.py` benötigt Python 3 und verwendet nur die Standardbibliothek. Es sucht unter `%USERPROFILE%\AppData\LocalLow\Intolm\InfiniteRails\Worlds` nach der zuletzt geänderten `world.json` aller Welten.

```powershell
# Letzten Spielstand einmal ausgeben
python .\rails.py

# Änderungen verfolgen, mit Strg+C beenden
python .\rails.py --watch
```

Die Ausgabe enthält Speicherzeitpunkt, Weltname, Geschwindigkeit als internen Rohwert und Fahrzeuganzahl je Zug. Für jedes Fahrzeug erscheinen ID, Kartenabschnitt, lokale Position, Bremsluftdruck, Kraftstoff, Batteriestand und Motortemperatur.

Mit `--watch` prüft das Skript einmal pro Sekunde, ob sich der neueste Spielstand geändert hat. Fahrzeugwerte aktualisieren sich erst beim Speichern. Zusätzlich zeigt es neue Zeilen aus `Player.log` mit `[TRAIN MANAGER]`, `[PLAYER POSITIONS]` oder `World saved` an.

## Extended-Server neu starten

`Server-Neustart.ps1` verbindet einen neuen Python-Server mit dem laufenden Spiel. Das Spiel bleibt geöffnet.

### Voraussetzungen

- Genau eine Instanz der Datei `ExtendedGame\InfiniteRails.exe` aus dem Projektverzeichnis muss laufen. Fehlt diese Datei, bricht bereits die Pfadprüfung ab.
- Gib die Fernsteuerung ab und warte, bis alle ausstehenden Befehle abgeschlossen sind.
- Pausiere alle automatisierten Fahrten und warte auf die Bremsbestätigung. Die betroffenen Züge müssen mit voller Bremse und ohne Antriebsleistung stehen.

```powershell
# Voraussetzungen prüfen, ohne den Server zu beenden
.\Server-Neustart.ps1 -Check

# Neustart ausführen
.\Server-Neustart.ps1
```

Alternativ kannst du im Projektverzeichnis `restart-backend.cmd` starten.

Das Skript prüft den Prozess auf `127.0.0.1:65003` und testet, ob sich die Backend-Module laden lassen. Bei einem unbekannten Prozess auf diesem Port bricht es ab. Ist der Port frei, startet es den Server direkt und verbindet ihn mit dem Spiel.

Bei einem erkannten Server speichert das Skript vor dem Neustart den Übergabezustand in einer temporären JSON-Datei. Danach beendet es den bisherigen Server und startet den neuen mit der Prozess-ID des Spiels und der Übergabedatei. Die Wiederherstellung der pausierten Aufträge hängt unter anderem davon ab, dass Spielwelt und Routen weiterhin passen. Prüfe nach dem Neustart die Aufträge, bevor du die Fahrten fortsetzt.
