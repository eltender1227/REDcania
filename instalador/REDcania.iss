; Instalador de REDcania para Windows (64 bits), con Inno Setup 6.
; Whisper (subtitulos con IA) es un componente OPCIONAL.
; Compilar:  ISCC.exe /DVersion=1.0 REDcania.iss   (antes, PyInstaller deja todo en ..\build\windows\dist)

#ifndef Version
  #define Version "1.0"
#endif
#define Raiz AddBackslash(SourcePath) + ".."
#define Dist Raiz + "\build\windows\dist"

[Setup]
AppId={{6E2A4C1D-8B3F-4E7A-9C21-5D0F3A7B9E44}
AppName=REDcania
AppVersion={#Version}
AppVerName=REDcania {#Version}
AppPublisher=eltender1227
AppPublisherURL=https://eltender1227.github.io/REDcania/
AppSupportURL=https://github.com/eltender1227/REDcania/issues
AppUpdatesURL=https://github.com/eltender1227/REDcania/releases
DefaultDirName={autopf}\REDcania
DefaultGroupName=REDcania
DisableProgramGroupPage=yes
DisableDirPage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#SourcePath}salida
OutputBaseFilename=REDcania-{#Version}-windows-x64-instalador
SetupIconFile={#Raiz}\REDcania.ico
UninstallDisplayIcon={app}\REDcania.exe
UninstallDisplayName=REDcania {#Version}
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
ChangesAssociations=yes
VersionInfoVersion={#Version}
VersionInfoDescription=Instalador de REDcania

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Types]
Name: "completa"; Description: "Instalación completa (con subtítulos con IA)"
Name: "basica"; Description: "Instalación básica (sin Whisper, ocupa ~250 MB menos)"
Name: "personalizada"; Description: "Personalizada"; Flags: iscustom

[Components]
Name: "programa"; Description: "REDcania (reproductor, VLC y conversor FFmpeg)"; Types: completa basica personalizada; Flags: fixed
Name: "whisper"; Description: "Subtítulos con IA (Whisper) — opcional, funciona sin internet"; Types: completa

[Tasks]
Name: "escritorio"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "asociar"; Description: "Abrir los archivos .camrec con REDcania"; GroupDescription: "Archivos:"

[Files]
Source: "{#Dist}\REDcania\*"; DestDir: "{app}"; Components: programa; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Dist}\whisper\*"; DestDir: "{app}\whisper"; Components: whisper; Flags: ignoreversion

[InstallDelete]
; si se reinstala sin Whisper, se quita el que hubiera
Type: filesandordirs; Name: "{app}\whisper"; Components: not whisper

[Icons]
Name: "{autoprograms}\REDcania"; Filename: "{app}\REDcania.exe"
Name: "{autodesktop}\REDcania"; Filename: "{app}\REDcania.exe"; Tasks: escritorio

[Registry]
Root: HKA; Subkey: "Software\Classes\.camrec\OpenWithProgids"; ValueType: string; ValueName: "REDcania.camrec"; ValueData: ""; Flags: uninsdeletevalue; Tasks: asociar
Root: HKA; Subkey: "Software\Classes\.camrec"; ValueType: string; ValueName: ""; ValueData: "REDcania.camrec"; Flags: uninsdeletevalue; Tasks: asociar
Root: HKA; Subkey: "Software\Classes\REDcania.camrec"; ValueType: string; ValueName: ""; ValueData: "Grabación de Camtasia (.camrec)"; Flags: uninsdeletekey; Tasks: asociar
Root: HKA; Subkey: "Software\Classes\REDcania.camrec\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\REDcania.exe,0"; Tasks: asociar
Root: HKA; Subkey: "Software\Classes\REDcania.camrec\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\REDcania.exe"" ""%1"""; Tasks: asociar

[Run]
Filename: "{app}\REDcania.exe"; Description: "{cm:LaunchProgram,REDcania}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\REDcania\cache"
