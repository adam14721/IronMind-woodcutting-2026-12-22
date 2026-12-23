# Starts RSProx so that the RuneLite it launches includes the IronMind Live Skill Recorder.
#
# How: JAVA_TOOL_OPTIONS adds dist\skill-recorder-3.jar as a Java agent, but only to the
# programs started from this script (RSProx, its launcher and its RuneLite). The agent
# just makes the jar visible to RuneLite, which loads the recorder as a built-in plugin.
# RSProx still launches and connects the client itself, so login works as normal.
# Your normal RuneLite, started from the Jagex launcher, is not affected.
#
# Use: close RSProx first, then run this, then launch RuneLite from RSProx as usual.

$jar = Join-Path $PSScriptRoot "dist\skill-recorder-3.jar"
$rsprox = Join-Path $env:LOCALAPPDATA "RSProx\RSProx.exe"

if (-not (Test-Path $jar)) { Write-Host "Missing $jar. Build it first (see README.md)."; exit 1 }
if (-not (Test-Path $rsprox)) { Write-Host "Can't find $rsprox"; exit 1 }

$running = Get-CimInstance Win32_Process -Filter "Name='java.exe'" |
    Where-Object { $_.ExecutablePath -like "*RSProx*" }
if ($running) {
    $msg = "RSProx is already running.`n`nClose RSProx and its RuneLite, then run this again."
    Write-Host $msg
    (New-Object -ComObject WScript.Shell).Popup($msg, 0, "Skill Recorder", 48) | Out-Null
    exit 1
}

# The quotes let Java read a folder name with spaces in it.
$env:JAVA_TOOL_OPTIONS = '-javaagent:"' + $jar + '"'
Start-Process -FilePath $rsprox -WorkingDirectory (Split-Path $rsprox)
Write-Host "RSProx started with the recorder. Launch RuneLite from it as usual."
