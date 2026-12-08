param(
    [switch]$Visible,
    [double]$TimeScale = 0,
    [int]$Port = 15600
)

$ErrorActionPreference = 'Stop'
if (Get-Process -Name 'SlayTheSpire2' -ErrorAction SilentlyContinue) {
    throw 'Slay the Spire 2 is already running. Close it before starting a bridge instance.'
}
if (-not (Get-Process -Name 'steam' -ErrorAction SilentlyContinue)) {
    throw 'Steam is not running. Start Steam before launching the game.'
}
if ($Port -lt 1 -or $Port -gt 65535) {
    throw 'Port must be between 1 and 65535.'
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use."
}
if ($TimeScale -eq 0) {
    if ($Visible) { $TimeScale = 1 } else { $TimeScale = 8 }
}
if ($TimeScale -lt 0.1 -or $TimeScale -gt 20 -or [double]::IsNaN($TimeScale)) {
    throw 'TimeScale must be between 0.1 and 20.'
}

$gameDir = $env:STS2_GAME_DIR
if ([string]::IsNullOrWhiteSpace($gameDir)) {
    $propsPath = Join-Path $PSScriptRoot 'local.props'
    if (-not (Test-Path -LiteralPath $propsPath -PathType Leaf)) {
        throw "Set STS2_GAME_DIR or create '$propsPath'."
    }
    [xml]$props = Get-Content -LiteralPath $propsPath -Raw
    $node = $props.SelectSingleNode('/Project/PropertyGroup/STS2_GAME_DIR')
    if ($null -eq $node -or [string]::IsNullOrWhiteSpace($node.InnerText)) {
        throw "STS2_GAME_DIR is missing from '$propsPath'."
    }
    $gameDir = $node.InnerText.Trim()
}

$exe = Join-Path $gameDir 'SlayTheSpire2.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "Game executable not found: $exe"
}

$env:SteamAppId = '2868840'
$env:SteamGameId = '2868840'
$env:STS2RL_ENABLED = '1'
$env:STS2RL_BIND_ADDRESS = '127.0.0.1'
$env:STS2RL_PORT = $Port.ToString()
$env:STS2RL_TIME_SCALE = $TimeScale.ToString([Globalization.CultureInfo]::InvariantCulture)
$arguments = @()
if (-not $Visible) { $arguments += '--headless' }
$startArgs = @{ FilePath = $exe; WorkingDirectory = $gameDir; PassThru = $true }
if ($arguments.Count -gt 0) { $startArgs.ArgumentList = $arguments }
$game = Start-Process @startArgs

$deadline = [DateTime]::UtcNow.AddSeconds(60)
while ([DateTime]::UtcNow -lt $deadline) {
    $game.Refresh()
    if ($game.HasExited) {
        throw "The game exited before the bridge started. Check $env:APPDATA\SlayTheSpire2\logs\godot.log."
    }
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -eq $game.Id }
    if ($listener) {
        Write-Host "Bridge listening on 127.0.0.1:$Port (game PID $($game.Id), time scale $TimeScale)."
        Write-Host "Game log: $env:APPDATA\SlayTheSpire2\logs\godot.log"
        return
    }
    Start-Sleep -Seconds 1
}
throw "Bridge did not start in 60 seconds. Game PID $($game.Id) may still be running; check the game log."
