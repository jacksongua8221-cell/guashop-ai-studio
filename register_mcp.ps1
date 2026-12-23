$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) {
  $parent = Split-Path -Parent $root
  $found = Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $cand = Join-Path $_.FullName '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $cand) { $cand }
  } | Select-Object -First 1
  if ($found) { $py = $found } else { $py = 'python' }
}
$srv = Join-Path $root 'mcp_server.py'
if (Get-Command codex -ErrorAction SilentlyContinue) {
  codex mcp remove guashop 2>$null | Out-Null
  codex mcp add guashop -- $py $srv
  Write-Host "[OK] Registered global MCP: guashop -> $py $srv"
} else {
  Write-Host "[INFO] MCP stdio command: `"$py`" `"$srv`""
}
