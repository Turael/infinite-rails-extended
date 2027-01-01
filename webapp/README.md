# Infinity Rails

## Start unter Windows

Im Projektverzeichnis `Gleisplan.cmd` starten. Die SPA öffnet sich auf [127.0.0.1:65004](http://127.0.0.1:65004/). Mit `Gleisplan.cmd --no-browser` bleibt das Browserfenster geschlossen. Ein zweiter Start verwendet den vorhandenen Kartenserver. Läuft dort noch die alte Oberfläche, zuerst deren Serverfenster schließen.

Der Python-Server lädt die zuletzt gespielte Welt über `/plan`. Auch ohne laufendes Spiel lässt sich der gespeicherte Gleisplan betrachten. Die Anzeige der Spielzeit, Fahrzeuge und Signalzustände braucht aktuelle Telemetrie.

## Datenquellen und Bedienung

- Die Webapp öffnet einen SSE-Stream über `/api/v1/events`. Der Kartenserver bevorzugt die vorhandene Extended-API auf Port 65003. Fehlt diese, verbindet er sich bei aktivem Browser mit der lokal installierten Extended-TCP-Mod auf Port 65005 und startet die kompatible Steuerungs-API auf 65003 für die Dauer der Verbindung. Die TCP-Mod akzeptiert einen Client zur Zeit.
- Für die Steam-Version mit Extended TCP das Spiel wie gewohnt starten. `Extended.cmd` ist der alternative Start der separaten Spielkopie mit der Pipe-Mod. Dessen Abgleich kann die lokal installierte Mod ändern. Die beiden Steuerungen nicht parallel betreiben.
- Die Steuerung benötigt eine freigegebene Einzelspielerwelt, aktuelle Telemetrie und dieselbe Welt im Spielstand. Die reguläre Oberfläche sendet Befehle direkt an die lokale API. Bei Verlust der Verbindung bleiben die zuletzt bestätigten Positionen sichtbar. Vor dem Schließen oder Neuladen bei Fernsteuerung den Zug anhalten und den Stillstand prüfen.
- Das Mausrad zoomt am Zeiger. Ziehen verschiebt die Karte. Ein Klick öffnet Details. Ein Doppelklick verfolgt einen Zug oder schaltet eine freigegebene Weiche. Rechtsklick öffnet das Kontextmenü. Die Heimatposition lässt sich auf freier Kartenfläche setzen.
- `Strg + K` öffnet die Suche. `Strg + Umschalt + D` schaltet die Diagnose ein. Unter Einstellungen lassen sich einzelne technische Ebenen aktivieren.

## Entwicklung

Voraussetzungen sind Python 3.12 unter Windows, Node.js 24 x64 und pnpm 10. Das Startskript bevorzugt eine vorhandene lokale Installation unter `.tools/node_modules`. Für die aktuelle Arbeitskopie in PowerShell im Verzeichnis `webapp`:

```powershell
$env:Path = "$pwd\.tools\node_modules\node-win-x64\bin;$pwd\.tools\node_modules\.bin;" + $env:Path
pnpm.cmd install --frozen-lockfile
pnpm.cmd dev
```

Der Entwicklungsserver auf `127.0.0.1:3000` leitet Spielstand und SSE an den laufenden Kartenserver weiter. Im Entwicklungsmodus ist die Steuerung standardmäßig gesperrt. Zum expliziten Aktivieren den TCP-Kartenserver mit `--web-dev` starten und vor dem Nuxt-Start `$env:NUXT_PUBLIC_DRIVE_DEV = 'true'` setzen. Bei einer separaten Pipe-API muss auch diese mit `--web-dev` laufen.

## Build und Prüfung

- `pnpm.cmd check`, `pnpm.cmd lint` und `pnpm.cmd exec prettier --check app nuxt.config.ts package.json` prüfen den Quellcode. `pnpm.cmd format` schreibt Formatierungsänderungen.
- `python ../backend/web_build.py` prüft Inhalts-Hashes, installiert bei geänderten Abhängigkeiten über das Lockfile und baut nur bei Bedarf. Der geprüfte Build liegt in `.published`. Ein fehlgeschlagener Build wird nicht veröffentlicht.
- Zur manuellen Abnahme Gesamtansicht, Weichensuche, Kameraposition, Theme, Ebenen und Detailpanels mit einem Spielstand prüfen. Bei Live-Daten zusätzlich Welt-ID, Anzahl der Züge, Blockbelegung und Verhalten nach Verbindungsverlust prüfen. Schalt- und Fahrbefehle nur in einem dafür vorgesehenen Spielbetrieb testen.

Gleisbild, Fahrwegplanung, Automatisierung und die zusätzlichen Verwaltungsseiten sind für spätere Ausbaustufen vorgesehen.
