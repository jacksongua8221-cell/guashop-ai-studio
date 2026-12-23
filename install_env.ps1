$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location -LiteralPath $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  Write-Host "正在创建瓜瓜带货大师独立虚拟环境 .venv ..."
  python -m venv .venv
}

& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
  Write-Host "默认源网络波动，正在切换国内阿里云 PyPI 镜像重试 ..."
  & ".venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
}
Write-Host "依赖安装完成，可双击「启动工作台.cmd」直接运行瓜瓜带货大师。"
