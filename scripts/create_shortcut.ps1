# 在桌面创建 Assistant 快捷方式(源码版,无控制台窗口)。
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $Root "scripts\run_hidden.vbs"
$Wscript = Join-Path $env:SystemRoot "System32\wscript.exe"
$Icon = Join-Path $Root "assets\assistant_v2.ico"

if (-not (Test-Path -LiteralPath $Launcher)) {
    throw "找不到 $Launcher"
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$LinkPath = Join-Path $Desktop "Assistant V0.5.lnk"
foreach ($old in @("Assistant V0.1.lnk", "Assistant V0.2.lnk", "Assistant V0.3.lnk", "Assistant V0.4.lnk")) {
    Remove-Item -LiteralPath (Join-Path $Desktop $old) -Force -ErrorAction SilentlyContinue
}

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($LinkPath)
$Shortcut.TargetPath = $Wscript
$Shortcut.Arguments = "`"$Launcher`""
$Shortcut.WorkingDirectory = $Root
$Shortcut.IconLocation = "$Icon,0"
$Shortcut.Description = "Assistant 桌宠 V0.5 (源码版)"
$Shortcut.Save()

Write-Host "快捷方式已创建: $LinkPath"
