# 앱 종료를 기다렸다가 사이드바 트리를 적용한다. 앱 밖 프로세스로 띄운다(세션이 앱과 같이 죽기 때문).
# 실행: Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "<이 파일>" -Moves "<moves.json 절대경로>"' }
# 결과 로그: 이 파일 옆 apply-tree.log
param([Parameter(Mandatory = $true)][string]$Moves)
$dir = $PSScriptRoot
$log = Join-Path $dir 'apply-tree.log'
function L($m) { "$(Get-Date -Format 'HH:mm:ss') $m" | Out-File -Append -Encoding utf8 $log }
function AppUp { @(Get-Process claude -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*\AnthropicClaude\app-*' }).Count -gt 0 }

L 'start, waiting for desktop app exit (max 30 min)'
$deadline = (Get-Date).AddMinutes(30)
while ((Get-Date) -lt $deadline -and (AppUp)) { Start-Sleep -Seconds 1 }
if (AppUp) { L 'TIMEOUT app still running, no apply'; exit 2 }
L 'app exited, settle until 2s calm'
$calm = 0; $n = 0
while ($calm -lt 4 -and $n -lt 20) { $n++; Start-Sleep -Milliseconds 500; if (AppUp) { $calm = 0 } else { $calm++ } }
if (AppUp) { L 'app came back, no apply'; exit 3 }

$out = & python -I (Join-Path $dir 'session_tree_apply.py') $Moves --apply 2>&1
$code = $LASTEXITCODE
$out | ForEach-Object { L $_ }
L "apply exit=$code"
