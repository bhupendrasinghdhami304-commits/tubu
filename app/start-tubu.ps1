param([switch]$Hidden)
$ErrorActionPreference = 'SilentlyContinue'
$app = Split-Path -Parent $MyInvocation.MyCommand.Path
$ollamaUrl = 'http://127.0.0.1:11434/api/version'
$healthUrl = 'http://127.0.0.1:8787/api/health'

function Test-Up([string]$u) {
  try {
    $r = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
    return ($r.StatusCode -eq 200)
  } catch { return $false }
}

# 1) hidden model engine (Ollama) - no window, no UI needed
if (-not (Test-Up $ollamaUrl)) {
  $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
  if (Test-Path $ollama) { Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden }
  for ($i = 0; $i -lt 40; $i++) { if (Test-Up $ollamaUrl) { break }; Start-Sleep -Milliseconds 500 }
}

# 2) TuBu backend (chat brain + scheduler + voice)
if (-not (Test-Up $healthUrl)) {
  $py = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\pythonw.exe'
  $srv = Join-Path $app 'backend\server.py'
  if ((Test-Path $py) -and (Test-Path $srv)) {
    Start-Process -FilePath $py -ArgumentList "`"$srv`"" -WorkingDirectory (Join-Path $app 'backend') -WindowStyle Hidden
  }
  for ($i = 0; $i -lt 60; $i++) { if (Test-Up $healthUrl) { break }; Start-Sleep -Milliseconds 300 }
}

# 3) TuBu desktop app (Electron)
$electron = Join-Path $app 'node_modules\electron\dist\electron.exe'
if (Test-Path $electron) {
  $argsList = @('.')
  if ($Hidden) { $argsList += '--hidden' }
  Start-Process -FilePath $electron -ArgumentList $argsList -WorkingDirectory $app
} else {
  Start-Process 'http://127.0.0.1:8787/'
}
