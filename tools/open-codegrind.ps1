<#
  Opens CodeGrind from your GitHub Codespace: wakes the codespace if it is stopped,
  waits until the app answers, then opens it in your browser.
  Needs the GitHub CLI (gh) signed in with the "codespace" permission:
      gh auth refresh -h github.com -s codespace
  Used by the CodeGrind desktop shortcut. Works in Windows PowerShell 5.1 and PowerShell 7.
#>
param(
  [string]$Repo = 'amine-telouani/code-grind',
  [switch]$NoOpen   # check everything but don't open the browser (for testing)
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { $Host.UI.RawUI.WindowTitle = 'CodeGrind' } catch {}

function Fail([string]$msg) {
  Write-Host ''
  Write-Host $msg -ForegroundColor Red
  if (-not $NoOpen) { Read-Host 'Press Enter to close' | Out-Null }
  exit 1
}

function Invoke-GhCli([string[]]$ghArgs) {
  $out = & gh @ghArgs 2>&1
  if ($LASTEXITCODE -ne 0) {
    $text = ($out | Out-String).Trim()
    if ($text -match 'codespace" scope|needs the "codespace"') {
      Fail "The GitHub CLI needs permission to manage codespaces. Run this once, then try again:`n    gh auth refresh -h github.com -s codespace"
    }
    if ($text -match 'auth login|not logged') { Fail "Sign the GitHub CLI in first:`n    gh auth login -s codespace" }
    Fail "GitHub CLI error: $text"
  }
  return ($out | Out-String).Trim()
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Fail 'The GitHub CLI (gh) is not installed. Get it from https://cli.github.com' }

Write-Host 'CodeGrind' -ForegroundColor Yellow
Write-Host 'Looking for your codespace...'
$list = @(Invoke-GhCli @('codespace', 'list', '-R', $Repo, '--json', 'name,state,displayName') | ConvertFrom-Json)
$cs = $list | Where-Object { $_.displayName -eq 'codegrind' } | Select-Object -First 1
if (-not $cs) { $cs = $list | Select-Object -First 1 }

if (-not $cs) {
  Write-Host 'No codespace yet: creating one (the first build takes a few minutes)...'
  $name = (Invoke-GhCli @('codespace', 'create', '-R', $Repo, '-b', 'main', '-m', 'basicLinux32gb', '--idle-timeout', '30m', '--display-name', 'codegrind')).Split("`n")[-1].Trim()
} else {
  $name = $cs.name
  if ($cs.state -ne 'Available') {
    Write-Host "Waking up the codespace (it was $($cs.state.ToLower()))..."
    Invoke-GhCli @('api', '-X', 'POST', "user/codespaces/$name/start") | Out-Null
  }
}

# wait for the codespace itself
$deadline = (Get-Date).AddMinutes(10)
do {
  $state = Invoke-GhCli @('api', "user/codespaces/$name", '--jq', '.state')
  if ($state -eq 'Available') { break }
  if ($state -in @('Failed', 'Deleted', 'Unavailable')) { Fail "The codespace is $state. Open https://github.com/codespaces to check on it." }
  Write-Host "  codespace: $state..."
  Start-Sleep -Seconds 4
} while ((Get-Date) -lt $deadline)
if ($state -ne 'Available') { Fail 'The codespace did not start within 10 minutes. Try again, or open it from https://github.com/codespaces' }

# wait for the app; private ports accept the GitHub token in the X-Github-Token header
$app = "https://$name-5173.app.github.dev/"
$token = Invoke-GhCli @('auth', 'token')
Write-Host 'Waiting for the app to start...'
$ready = $false
$deadline = (Get-Date).AddMinutes(3)
do {
  try {
    $r = Invoke-WebRequest -Uri ($app + 'api/health') -Headers @{ 'X-Github-Token' = $token } -UseBasicParsing -TimeoutSec 10 -MaximumRedirection 0
    if ($r.StatusCode -eq 200 -and $r.Content -match '"ok"') { $ready = $true; break }
  } catch {}
  Start-Sleep -Seconds 3
} while ((Get-Date) -lt $deadline)

if (-not $ready) {
  Write-Host 'The app did not answer yet. Opening it anyway; if the page shows an error, wait a few seconds and refresh.' -ForegroundColor Yellow
} else {
  Write-Host 'Ready.' -ForegroundColor Green
}
if ($NoOpen) { Write-Host "App address: $app"; exit ([int](-not $ready)) }
Start-Process $app
Write-Host "Opened $app"
Write-Host 'The codespace stops by itself after 30 minutes without use.'
Start-Sleep -Seconds 4
