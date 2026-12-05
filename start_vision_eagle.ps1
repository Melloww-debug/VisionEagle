$ErrorActionPreference = "Stop"

$projectDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonCandidates = @()
$pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
$pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
$instanceDirectory = Join-Path $projectDirectory "instance"
$stdoutPath = Join-Path $instanceDirectory "startup-output.log"
$stderrPath = Join-Path $instanceDirectory "startup-error.log"
$serverUrl = "http://127.0.0.1:5000/"

if ($pythonCommand) {
    $resolvedPython = & $pythonCommand.Source -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $pythonCandidates += ($resolvedPython | Select-Object -Last 1).Trim()
    }
}

if ($pyLauncher) {
    foreach ($line in (& $pyLauncher.Source -0p 2>$null)) {
        if ($line -match '([A-Za-z]:\\.*\\python\.exe)\s*$') {
            $pythonCandidates += $Matches[1]
        }
    }
}

$pythonPath = $null
foreach ($candidate in ($pythonCandidates | Select-Object -Unique)) {
    if (-not (Test-Path $candidate)) {
        continue
    }

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $candidate -c "import flask, cv2, mediapipe" 2>$null | Out-Null
    $dependencyCheckSucceeded = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $previousErrorActionPreference
    if ($dependencyCheckSucceeded) {
        $pythonPath = $candidate
        break
    }
}

if (-not $pythonPath) {
    throw "No Python installation has VisionEagle's required packages. Install requirements.txt, then sign in again."
}

$pythonwPath = Join-Path (Split-Path -Parent $pythonPath) "pythonw.exe"
if (Test-Path $pythonwPath) {
    $pythonPath = $pythonwPath
}

if (-not (Test-Path $instanceDirectory)) {
    New-Item -ItemType Directory -Path $instanceDirectory | Out-Null
}

try {
    $response = Invoke-WebRequest -Uri $serverUrl -TimeoutSec 2 -UseBasicParsing
    if ($response.StatusCode -eq 200) {
        Start-Process $serverUrl
        exit 0
    }
}
catch [System.Net.WebException] {
}

$server = Start-Process `
    -FilePath $pythonPath `
    -ArgumentList "app.py" `
    -WorkingDirectory $projectDirectory `
    -WindowStyle Minimized `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -PassThru

$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
    if ($server.HasExited) {
        throw "VisionEagle stopped during startup. See $stderrPath and $stdoutPath for details."
    }

    try {
        $response = Invoke-WebRequest `
            -Uri $serverUrl `
            -TimeoutSec 2 `
            -UseBasicParsing
        if ($response.StatusCode -eq 200) {
            Start-Process $serverUrl
            exit 0
        }
    }
    catch [System.Net.WebException] {
        Start-Sleep -Seconds 2
    }

    Start-Sleep -Milliseconds 500
}

throw "VisionEagle did not become ready within 120 seconds. See $stderrPath and $stdoutPath for details."
