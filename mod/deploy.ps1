$gameDir = $env:STS2_GAME_DIR

if ([string]::IsNullOrWhiteSpace($gameDir)) {
    $localPropsPath = Join-Path $PSScriptRoot 'local.props'
    if (-not (Test-Path -LiteralPath $localPropsPath)) {
        throw "Game directory not configured. Set STS2_GAME_DIR or create '$localPropsPath'."
    }

    [xml]$localProps = Get-Content -LiteralPath $localPropsPath -Raw
    $gameDirNode = $localProps.SelectSingleNode('/Project/PropertyGroup/STS2_GAME_DIR')
    if ($null -eq $gameDirNode -or [string]::IsNullOrWhiteSpace($gameDirNode.InnerText)) {
        throw "STS2_GAME_DIR is missing from '$localPropsPath'."
    }

    $gameDir = $gameDirNode.InnerText.Trim()
}

$gameDir = [System.IO.Path]::GetFullPath($gameDir)
if (-not (Test-Path -LiteralPath $gameDir -PathType Container)) {
    throw "Game directory does not exist: $gameDir"
}

$gameProcesses = Get-Process -Name 'SlayTheSpire2' -ErrorAction SilentlyContinue
if ($gameProcesses) {
    $processIds = ($gameProcesses | ForEach-Object { $_.Id }) -join ', '
    Write-Warning "Slay the Spire 2 is running (PID $processIds). Close the game before deploying."
    exit 1
}

Push-Location $PSScriptRoot
try {
    & dotnet build -c Release "-p:STS2_GAME_DIR=$gameDir"
    if ($LASTEXITCODE -ne 0) {
        throw "dotnet build failed with exit code $LASTEXITCODE."
    }

    $projectPath = Join-Path $PSScriptRoot 'Sts2RlBridge.csproj'
    $targetPathOutput = & dotnet msbuild $projectPath -nologo -getProperty:TargetPath -p:Configuration=Release "-p:STS2_GAME_DIR=$gameDir"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not resolve the Release target path (exit code $LASTEXITCODE)."
    }

    $assemblyPath = [string]($targetPathOutput | Select-Object -Last 1)
    if ([string]::IsNullOrWhiteSpace($assemblyPath)) {
        throw 'MSBuild returned an empty Release target path.'
    }

    $assemblyPath = $assemblyPath.Trim()
    if (-not (Test-Path -LiteralPath $assemblyPath -PathType Leaf)) {
        throw "Build output DLL was not found: $assemblyPath"
    }
}
finally {
    Pop-Location
}

$deployDir = Join-Path $gameDir 'mods\Sts2RlBridge'
$manifestPath = Join-Path $PSScriptRoot 'Sts2RlBridge.json'
New-Item -ItemType Directory -Path $deployDir -Force | Out-Null
Copy-Item -LiteralPath $assemblyPath -Destination $deployDir -Force
Copy-Item -LiteralPath $manifestPath -Destination $deployDir -Force

foreach ($fileName in @('Sts2RlBridge.dll', 'Sts2RlBridge.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $deployDir $fileName) -PathType Leaf)) {
        throw "Deployment failed; expected file is missing: $(Join-Path $deployDir $fileName)"
    }
}

$logPath = Join-Path $env:APPDATA 'SlayTheSpire2\logs\godot.log'
Write-Host "Deployed Sts2RlBridge to: $deployDir"
Write-Host "Game log: $logPath"
Write-Host "Tail with: Get-Content -LiteralPath `"$logPath`" -Wait -Tail 30"
