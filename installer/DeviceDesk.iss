; Installer di DeviceDesk (Inno Setup 6)
#define AppName "DeviceDesk"
#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif

[Setup]
AppId={{6F1C2B7E-4E0A-4C5B-9C1D-DE51CE0DE5C1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
CloseApplications=yes
RestartApplications=no
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\DeviceDesk.exe
SetupIconFile=..\devicedesk.ico
OutputDir=..\dist
OutputBaseFilename=DeviceDesk_Setup_{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un'icona sul desktop"; GroupDescription: "Icone:"

[Files]
Source: "..\dist\DeviceDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\DeviceDesk.exe"
Name: "{group}\Disinstalla {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\DeviceDesk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DeviceDesk.exe"; Description: "Avvia {#AppName}"; Flags: nowait postinstall skipifsilent runasoriginaluser
; dopo un aggiornamento automatico (installazione silenziosa) riapre DeviceDesk
Filename: "{app}\DeviceDesk.exe"; Flags: nowait runasoriginaluser; Check: WizardSilent
