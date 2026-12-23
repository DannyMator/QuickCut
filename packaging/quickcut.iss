; Inno Setup script for QuickCut. Built by build.ps1:
;   ISCC.exe /DAppVersion=1.2.3 packaging\quickcut.iss
; Input:  build\dist\QuickCut (PyInstaller), build\deps\licenses (fetch_deps.py)
; Output: dist\QuickCut-Setup-<version>.exe

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (build.ps1 does this)
#endif
#define AppName "QuickCut"
#define AppExe "QuickCut.exe"
#define SrcDir "..\build\dist\QuickCut"
#define DepsDir "..\build\deps"

[Setup]
; Never change AppId: it's how Windows recognises upgrades of the same app.
AppId={{77A9B691-E244-4F01-AFBA-08B4C34A2D61}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Per-user install by default (no admin prompt); the dialog lets admins install for everyone.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=QuickCut-Setup-{#AppVersion}
SetupIconFile=..\quickcut\resources\quickcut.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "assoc"; Description: "Open .qcut project files with QuickCut"; GroupDescription: "File types:"

[InstallDelete]
; Upgrades: remove the previous version's runtime first, so no stale DLLs are left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "{#DepsDir}\licenses\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#DepsDir}\licenses\LGPL-3.0.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; HKA = current user for a per-user install, all users for an admin install.
Root: HKA; Subkey: "Software\Classes\.qcut"; ValueType: string; ValueName: ""; ValueData: "QuickCut.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.qcut\OpenWithProgids"; ValueType: string; ValueName: "QuickCut.Project"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\QuickCut.Project"; ValueType: string; ValueName: ""; ValueData: "QuickCut project"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\QuickCut.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\QuickCut.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".qcut"; ValueData: ""; Flags: uninsdeletekey

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Preview frames are only a cache. Settings, logs and your projects are kept.
Type: filesandordirs; Name: "{localappdata}\QuickCut\cache"
