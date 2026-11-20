#define MyAppName "School Management System"
#define MyAppVersion "1.0.0"
#define MyAppExeName "SchoolManagement.exe"

[Setup]
AppId={{A71C9420-5821-4D12-9E31-52A8B6C71045}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\SchoolManagement
DefaultGroupName=School Management System
OutputDir=installer
OutputBaseFilename=SchoolManagement-Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
Uninstallable=yes

[Files]
Source: "dist\SchoolManagement\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\School Management System"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\School Management System"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch School Management System"; Flags: postinstall nowait skipifsilent