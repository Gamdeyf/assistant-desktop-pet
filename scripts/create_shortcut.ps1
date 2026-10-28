# 在桌面创建 Assistant V0.1 快捷方式。
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Exe = Join-Path $Root "dist\Assistant\Assistant.exe"
$Icon = Join-Path $Root "assets\assistant.ico"

if (-not (Test-Path -LiteralPath $Exe)) {
    throw "找不到 $Exe，请先运行 scripts\build_exe.ps1"
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$LinkPath = Join-Path $Desktop "Assistant V0.1.lnk"

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($LinkPath)
$Shortcut.TargetPath = $Exe
$Shortcut.WorkingDirectory = Split-Path -Parent $Exe
$Shortcut.IconLocation = "$Icon,0"
$Shortcut.Description = "Assistant 桌宠 V0.1"
$Shortcut.Save()

Write-Host "快捷方式已创建: $LinkPath"
