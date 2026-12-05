$ErrorActionPreference = "Stop"

$projectDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcherPath = Join-Path $projectDirectory "start_vision_eagle.ps1"
$pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
$pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
$startupDirectory = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupDirectory "VisionEagle.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)

if (-not (Test-Path $launcherPath)) {
    throw "Could not find the VisionEagle startup launcher: $launcherPath"
}
if (-not $pythonCommand -and -not $pyLauncher) {
    throw "Python was not found. Install Python before configuring automatic startup."
}

$powershellPath = (Get-Command powershell.exe -ErrorAction Stop).Source
$shortcut.TargetPath = $powershellPath
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $launcherPath + '"'
$shortcut.WorkingDirectory = $projectDirectory
$shortcut.Save()

Write-Host "VisionEagle will start automatically when you sign in to Windows."
Write-Host "The app page will open once the server is ready."
Write-Host "To remove auto-start, delete this shortcut: $shortcutPath"
