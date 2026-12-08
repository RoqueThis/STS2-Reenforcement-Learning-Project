param(
    [string]$ServerHost = '127.0.0.1',
    [int]$Port = 15600,
    [string]$Token = $env:STS2RL_TOKEN,
    [string]$ReplayPath,
    [string]$RecordPath,
    [switch]$Shutdown
)

$ErrorActionPreference = 'Stop'
if ($ReplayPath -and $RecordPath) {
    throw 'Specify ReplayPath or RecordPath, not both.'
}

$client = [System.Net.Sockets.TcpClient]::new()
$client.ReceiveTimeout = 120000
$client.SendTimeout = 10000
try {
    $client.Connect($ServerHost, $Port)
    $stream = $client.GetStream()
    $writer = [System.IO.StreamWriter]::new($stream, [System.Text.UTF8Encoding]::new($false), 1024, $true)
    $writer.AutoFlush = $true
    $reader = [System.IO.StreamReader]::new($stream, [System.Text.Encoding]::UTF8, $false, 1024, $true)

    function Send-Request($request, [switch]$AllowError) {
        $writer.WriteLine(($request | ConvertTo-Json -Compress -Depth 20))
        $raw = $reader.ReadLine()
        if ($null -eq $raw) { throw 'The bridge disconnected.' }
        $message = $raw | ConvertFrom-Json
        if (-not $AllowError -and $message.type -eq 'error') {
            throw "Bridge error: $($message.message)"
        }
        return [pscustomobject]@{ Raw = $raw; Message = $message }
    }

    function Start-Battle([string]$seed) {
        $result = Send-Request @{ type = 'start_combat'; seed = $seed }
        if ($result.Message.type -ne 'state' -or $result.Message.phase -ne 'player_turn') {
            throw "Unexpected initial state for seed $seed."
        }
        $expected = @(
            'CARD.BASH',
            'CARD.DEFEND_IRONCLAD', 'CARD.DEFEND_IRONCLAD', 'CARD.DEFEND_IRONCLAD', 'CARD.DEFEND_IRONCLAD',
            'CARD.STRIKE_IRONCLAD', 'CARD.STRIKE_IRONCLAD', 'CARD.STRIKE_IRONCLAD',
            'CARD.STRIKE_IRONCLAD', 'CARD.STRIKE_IRONCLAD'
        ) | Sort-Object
        $actual = @($result.Message.deck | Sort-Object)
        if (($actual -join ',') -cne ($expected -join ',') -or @($result.Message.player.potions).Count -ne 0) {
            throw "Seed $seed did not start with the expected Ironclad deck and no potions."
        }
        return $result
    }

    function Play-Battle([string]$seed, [switch]$Lose, [switch]$CheckInvalid) {
        $result = Start-Battle $seed
        if ($CheckInvalid) {
            $invalid = Send-Request @{ type = 'action'; action = @{ type = 'play_card'; card_index = -1 } } -AllowError
            if ($invalid.Message.type -ne 'error') { throw 'Invalid card index was not rejected.' }
            $restart = Send-Request @{ type = 'start_combat'; seed = $seed } -AllowError
            if ($restart.Message.type -ne 'error') { throw 'An active battle was unexpectedly restarted.' }
            $unchanged = Send-Request @{ type = 'get_state' }
            if ($unchanged.Raw -cne $result.Raw) { throw 'A rejected request changed the battle state.' }
        }
        $states = [System.Collections.Generic.List[string]]::new()
        $actions = [System.Collections.Generic.List[object]]::new()
        $states.Add($result.Raw)
        $state = $result.Message
        for ($step = 0; $step -lt 100 -and $state.phase -eq 'player_turn'; $step++) {
            $choice = $null
            if (-not $Lose) {
                $choice = $state.legal_actions | Where-Object {
                    $_.type -eq 'play_card' -and $null -ne $_.target_index
                } | Select-Object -First 1
                if ($null -eq $choice) {
                    $choice = $state.legal_actions | Where-Object { $_.type -eq 'play_card' } | Select-Object -First 1
                }
            }
            if ($null -eq $choice) { $choice = @{ type = 'end_turn' } }
            $actions.Add($choice)
            $result = Send-Request @{ type = 'action'; action = $choice }
            if ($result.Message.type -ne 'state') { throw 'An action did not return combat state.' }
            $states.Add($result.Raw)
            $state = $result.Message
        }
        $expectedPhase = if ($Lose) { 'combat_lost' } else { 'combat_won' }
        if ($state.phase -ne $expectedPhase) {
            throw "Seed $seed ended with '$($state.phase)', expected '$expectedPhase'."
        }
        Write-Host "Seed $seed : $($state.encounter), $($state.phase), $($actions.Count) actions."
        return [pscustomobject]@{ seed = $seed; states = $states.ToArray(); actions = $actions.ToArray() }
    }

    function Replay-Battle($trace) {
        if (@($trace.states).Count -ne @($trace.actions).Count + 1) {
            throw 'Replay has an invalid number of states.'
        }
        $result = Start-Battle $trace.seed
        if ($result.Raw -cne $trace.states[0]) { throw "Replay diverged at the initial state for $($trace.seed)." }
        for ($i = 0; $i -lt @($trace.actions).Count; $i++) {
            $result = Send-Request @{ type = 'action'; action = $trace.actions[$i] }
            if ($result.Raw -cne $trace.states[$i + 1]) {
                throw "Replay diverged after action $($i + 1) for $($trace.seed)."
            }
        }
        Write-Host "Replay matched $(@($trace.actions).Count) actions for seed $($trace.seed)."
    }

    $hello = @{ type = 'hello'; protocol_version = 1 }
    if (-not [string]::IsNullOrEmpty($Token)) { $hello.token = $Token }
    $helloResult = Send-Request $hello
    if ($helloResult.Message.type -ne 'hello_ok') { throw 'Handshake failed.' }

    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    do {
        $status = (Send-Request @{ type = 'status' }).Message
        if ($status.type -ne 'status_ok' -or -not $status.on_main_thread) {
            throw 'Main-thread dispatch check failed.'
        }
        if ($status.ready) { break }
        Start-Sleep -Seconds 1
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $status.ready) { throw 'Timed out waiting for game startup.' }
    $changedSpeed = Send-Request @{ type = 'set_speed'; time_scale = 2 }
    if ($changedSpeed.Message.type -ne 'ok' -or $changedSpeed.Message.time_scale -ne 2) {
        throw 'Speed control failed.'
    }
    $null = Send-Request @{ type = 'set_speed'; time_scale = $status.time_scale }

    if ($ReplayPath) {
        $record = Get-Content -LiteralPath $ReplayPath -Raw | ConvertFrom-Json
        if ($record.format -ne 1 -or $record.game_version -ne $helloResult.Message.game_version) {
            throw 'Replay format or game version does not match.'
        }
        Replay-Battle $record.trace
        if ($Shutdown) {
            $stop = Send-Request @{ type = 'shutdown' }
            if ($stop.Message.type -ne 'ok') { throw 'Shutdown was not acknowledged.' }
            Write-Host 'Shutdown acknowledged.'
        }
        return
    }

    $trace = Play-Battle 'TEST1' -CheckInvalid
    $record = (Send-Request @{ type = 'get_replay' }).Message
    if ($record.type -ne 'replay' -or @($record.trace.states).Count -ne @($trace.states).Count) {
        throw 'The bridge did not return a complete replay.'
    }
    for ($i = 0; $i -lt @($trace.states).Count; $i++) {
        if ($record.trace.states[$i] -cne $trace.states[$i]) { throw "Recorded state $i did not match." }
    }
    Replay-Battle $record.trace
    $other = Play-Battle 'TEST3'
    if (($trace.states[0] | ConvertFrom-Json).encounter -eq ($other.states[0] | ConvertFrom-Json).encounter) {
        throw 'The two test seeds did not produce different encounters.'
    }
    $third = Play-Battle 'TEST14'
    $encounters = @(
        ($trace.states[0] | ConvertFrom-Json).encounter
        ($other.states[0] | ConvertFrom-Json).encounter
        ($third.states[0] | ConvertFrom-Json).encounter
    ) | Select-Object -Unique
    if (@($encounters).Count -ne 3) { throw 'The three test seeds did not produce distinct encounters.' }
    $null = Play-Battle 'TEST1' -Lose
    $null = Play-Battle 'TEST3'

    if (-not $RecordPath) {
        $directory = Join-Path $PSScriptRoot 'replays'
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
        $RecordPath = Join-Path $directory ("test-{0}-{1}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid().ToString('N'))
    }
    if (Test-Path -LiteralPath $RecordPath) { throw "Refusing to overwrite replay: $RecordPath" }
    [System.IO.File]::WriteAllText(
        [System.IO.Path]::GetFullPath($RecordPath),
        ($record | ConvertTo-Json -Depth 20),
        [System.Text.UTF8Encoding]::new($false))
    Write-Host "All deterministic bridge tests passed. Replay: $RecordPath"
    if ($Shutdown) {
        $stop = Send-Request @{ type = 'shutdown' }
        if ($stop.Message.type -ne 'ok') { throw 'Shutdown was not acknowledged.' }
        Write-Host 'Shutdown acknowledged.'
    }
}
finally {
    $client.Dispose()
}
