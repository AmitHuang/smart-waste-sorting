param([string]$Python = "$PSScriptRoot\.venv\Scripts\python.exe")
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    # Qt 的打包探测对中文解释器路径兼容较差，使用本机独立构建环境。
    $buildEnvironment = Join-Path $env:LOCALAPPDATA 'WasteSortingBuild'
    & $Python -m venv $buildEnvironment
    if ($LASTEXITCODE -ne 0) { throw '创建构建环境失败' }
    $buildPython = Join-Path $buildEnvironment 'Scripts\python.exe'
    & $buildPython -m pip install -r requirements-local.txt pyinstaller==6.11.1 backports.tarfile
    if ($LASTEXITCODE -ne 0) { throw '安装构建依赖失败' }
    & $buildPython -m PyInstaller --noconfirm --clean --onedir --windowed --name WasteSorting --collect-data ultralytics --collect-submodules ultralytics --hidden-import backports.tarfile --exclude-module tkinter --exclude-module tensorboard --exclude-module pytest desktop_launcher.py
    if ($LASTEXITCODE -ne 0) { throw '打包失败' }
    Copy-Item -LiteralPath '.\dist\WasteSorting\WasteSorting.exe' -Destination '.\WasteSorting.exe' -Force
    Copy-Item -LiteralPath '.\dist\WasteSorting\_internal' -Destination '.' -Recurse -Force
    Write-Output '完成：双击项目根目录的 WasteSorting.exe。'
} finally {
    Pop-Location
}
