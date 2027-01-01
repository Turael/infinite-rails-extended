param([switch]$Check)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$exe = (Resolve-Path '.\ExtendedGame\InfiniteRails.exe').Path
$games = @(Get-Process -Name InfiniteRails -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe })
if ($games.Count -ne 1) { throw 'Genau ein laufendes Extended-Spiel erforderlich.' }
$game = $games[0]
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 65003 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $gameId = $game.Id
    $parent = (Get-CimInstance Win32_Process -Filter "ProcessId=$gameId").ParentProcessId
    if ($owner.Name -ne 'python.exe' -or
        !(($owner.CommandLine -match '\s(?:backend[\\/])?server\.py\s+--play\s*$' -and $parent -eq $owner.ProcessId) -or
          ($owner.CommandLine -match "\s(?:backend[\\/])?server\.py\s+--attach\s+$gameId(?:\s+--restore\s+.+)?\s*$"))) {
        throw 'Unbekannter Prozess auf Port 65003. Kein Neustart.'
    }
    $process = Get-Process -Id $owner.ProcessId
    $python = $process.Path
} else {
    $python = (Get-Command python.exe).Source
}
Set-Location backend
& $python -c 'import server, shuttle, observation, gleisplan, sectors, restart'
if ($LASTEXITCODE) { throw 'Servercode konnte nicht geladen werden.' }
$handover = Join-Path ([IO.Path]::GetTempPath()) ("rails-" + [guid]::NewGuid() + ".json")
if ($listener) {
    if ($Check) { & $python restart.py }
    else { & $python restart.py $handover }
    if ($LASTEXITCODE) { throw 'Neustart abgebrochen. Der bisherige Server bleibt aktiv.' }
}
if ($game.HasExited) { throw 'Spiel wurde beendet.' }
if ($Check) { Write-Host "Pruefung OK. Spiel $($game.Id), kein Neustart ausgefuehrt."; exit 0 }
if ($listener) {
    Stop-Process -InputObject $process -ErrorAction Stop
    $process.WaitForExit()
}
if (Test-Path -LiteralPath $handover) {
    & $python server.py --attach $game.Id --restore $handover
} else {
    & $python server.py --attach $game.Id
}
exit $LASTEXITCODE
