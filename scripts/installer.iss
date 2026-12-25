; Assistant 桌宠 Inno Setup 安装脚本
; 用法: powershell -ExecutionPolicy Bypass -File scripts\make_installer.ps1
; 用户级安装(无需管理员),程序与数据同目录可写,与便携版行为一致

#define MyAppName "Assistant 桌宠"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppExe "Assistant.exe"

[Setup]
AppId={{8F3A6D2C-7B41-4E58-9C0D-5A2B1E6F4D90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Assistant
DefaultDirName={localappdata}\Programs\Assistant
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=Assistant-Setup-{#MyAppVersion}
SetupIconFile=..\assets\assistant_v2.ico
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExe}

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"
Name: "autostart"; Description: "开机自动运行桌宠"

[Files]
Source: "..\dist\Assistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; 开机自启(HKCU,卸载时自动清理)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "Assistant"; \
    ValueData: """{app}\{#MyAppExe}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "立即运行 {#MyAppName}"; \
    Flags: nowait postinstall skipifsilent

[Code]
// 卸载时询问是否一并删除个人数据(配置/皮肤/记忆/日志);静默卸载默认保留
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) then
  begin
    if (ExpandConstant('{silent}') = '1') then
      Exit;
    if MsgBox('是否同时删除个人数据(皮肤、设置、记忆等)?' #13#10 +
              '选择"否"将保留 data 目录。', mbConfirmation, MB_YESNO) = IDYES then
    begin
      if not DelTree(ExpandConstant('{app}\data'), True, True, True) then
        Log('部分数据文件删除失败(可能被占用)');
    end;
  end;
end;
