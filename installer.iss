#ifndef BuildDir
  #define BuildDir "dist\LuminaReader"
#endif

[Setup]
AppId={{8F4B2C1A-9D3E-4A7B-B6C5-1E2F3A4B5C6D}
AppName=Lumina Reader
AppVersion=1.11.0
AppPublisher=Lumina
DefaultDirName={autopf}\Lumina Reader
DefaultGroupName=Lumina Reader
UninstallDisplayIcon={app}\LuminaReader.exe
SetupIconFile=assets\icons\app_icon.ico
OutputDir=release
OutputBaseFilename=LuminaReader_Setup_v1.11.0
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Lumina Reader"; Filename: "{app}\LuminaReader.exe"
Name: "{autodesktop}\Lumina Reader"; Filename: "{app}\LuminaReader.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LuminaReader.exe"; Description: "{cm:LaunchProgram,Lumina Reader}"; Flags: nowait postinstall skipifsilent