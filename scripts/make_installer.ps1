# 生成 Assistant 桌宠安装包。
# 流程: 先执行 build_exe.ps1 产出 dist\Assistant,再用 Inno Setup 编译 installer.iss。
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot

# 1) 打包程序本体
& (Join-Path $PSScriptRoot "build_exe.ps1")

# 2) 定位 ISCC(优先 Program Files,其次用户目录,再次 PATH)
$Iscc = @(
    "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Iscc) {
    $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($cmd) { $Iscc = $cmd.Source }
}
if (-not $Iscc) {
    throw "未找到 Inno Setup。安装: winget install JRSoftware.InnoSetup"
}

# 3) 编译安装包(版本号与 Assistant.py 联动)
$Version = (Select-String -LiteralPath (Join-Path $Root "src\python\Assistant.py") `
    -Pattern '^__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "安装包版本: $Version"
$Iss = Join-Path $PSScriptRoot "installer.iss"
& $Iscc "/DMyAppVersion=$Version" $Iss
if ($LASTEXITCODE -ne 0) { throw "安装包编译失败" }

$Setup = Get-ChildItem (Join-Path $Root "dist") -Filter "Assistant-Setup-*.exe" |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
Write-Host ""
Write-Host ("安装包完成: {0}  ({1:N0} MB)" -f $Setup.FullName, ($Setup.Length / 1MB))
