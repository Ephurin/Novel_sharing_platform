param([Parameter(Mandatory = $true)][string]$Batch, [int]$Rounds = 3, [string]$Extra = '', [switch]$DryRun)
# Runs scripts/run_ai_campaign.py from this worktree with the disposable-stack environment.
# The demo password is read from the seed into an env var only and is masked in the transcript.
$wt = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $env:LOCALAPPDATA 'ephurin-test-venv'
$git = Get-ChildItem "$env:LOCALAPPDATA\GitHubDesktop\app-*\resources\app\git\cmd\git.exe" | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
$env:PATH = "$(Split-Path $git);$venv\Scripts;$env:PATH"
$env:GIT_EXECUTABLE = $git
$env:BASE_MONGODB_URI = 'mongodb://[::1]:27017'
$env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUTF8 = '1'
$env:LIVE_FREE_TIER_ENABLED = 'false'; $env:LIVE_UPSTREAM_FORWARDING = 'false'; $env:PAYMENT_GATEWAY = 'mock'
$env:EPHURIN_ALLOW_TEST_DB_MUTATIONS = '1'
$seed = Get-Content (Join-Path $wt 'backend\src\scripts\seed-sample-stories.ts') -Raw
$env:EPHURIN_E2E_DEMO_PASSWORD = [regex]::Match($seed, "bcrypt\.hash\((['""])([^'""]+)\1").Groups[2].Value
Set-Location $wt
$evidence = Join-Path $wt 'docs\development\AI-TEST-2026-12-03'
if ($DryRun) { $evidence = Join-Path $env:TEMP ('ai-test-dryrun-' + (Get-Date -Format 'HHmmss')); $env:AI_TEST_EVIDENCE_DIR = $evidence }
New-Item -ItemType Directory -Force $evidence | Out-Null
$log = Join-Path $evidence "campaign-$Batch.log"
if ($Batch -eq 'smoke' -or $Batch -eq 'hold') {
  $script = if ($Batch -eq 'smoke') { 'scripts\ai_stack_smoke.py' } else { 'scripts\ai_hold_stack.py' }
  & "$venv\Scripts\python.exe" -u $script *>&1 | ForEach-Object { "$_".Replace($env:EPHURIN_E2E_DEMO_PASSWORD, '***').Replace($env:USERPROFILE, '~') }
  Remove-Item Env:\EPHURIN_E2E_DEMO_PASSWORD
  return
}
$argsList = @('-u', 'scripts\run_ai_campaign.py', $Batch, '--rounds', "$Rounds")
if ($Extra) { $argsList += $Extra.Split(' ') }
& "$venv\Scripts\python.exe" @argsList *>&1 | ForEach-Object { "$_".Replace($env:EPHURIN_E2E_DEMO_PASSWORD, '***').Replace($env:USERPROFILE, '~') } | Tee-Object -FilePath $log
"EXIT=$LASTEXITCODE"
if (-not $DryRun) { & "$venv\Scripts\python.exe" scripts\build_ai_test_report.py } else { "dry run evidence: $evidence"; Remove-Item Env:\AI_TEST_EVIDENCE_DIR }
Remove-Item Env:\EPHURIN_E2E_DEMO_PASSWORD
