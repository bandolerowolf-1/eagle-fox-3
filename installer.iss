; Instalador de EAGLE FOX para Windows (Inno Setup 6). Primero ejecuta build_windows.bat
[Setup]
AppName=EAGLE FOX
AppVersion=0.2.0
AppPublisher=Tu Nombre
DefaultDirName={autopf}\EAGLE FOX
DefaultGroupName=EAGLE FOX
OutputBaseFilename=EAGLE-FOX-Setup-0.2.0
SetupIconFile=eagle-fox.ico
UninstallDisplayIcon={app}\EAGLE-FOX.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "dist\EAGLE-FOX\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\EAGLE FOX"; Filename: "{app}\EAGLE-FOX.exe"
Name: "{autodesktop}\EAGLE FOX"; Filename: "{app}\EAGLE-FOX.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; Flags: unchecked

[Run]
Filename: "{app}\EAGLE-FOX.exe"; Description: "Abrir EAGLE FOX"; Flags: nowait postinstall skipifsilent
