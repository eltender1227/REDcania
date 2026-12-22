; Instalador de REDcania para Windows (64 bits), con Inno Setup 6.
; Whisper (subtitulos con IA) es un componente OPCIONAL.
; Compilar 64 bits:  ISCC.exe /DVersion=1.0 REDcania.iss            (usa ..\build\windows\dist)
; Compilar 32 bits:  ISCC.exe /DVersion=1.0 /DArq=x86 REDcania.iss  (usa ..\build\windows32\dist)

#ifndef Version
  #define Version "1.0"
#endif
#define Raiz AddBackslash(SourcePath) + ".."
#ifndef Arq
  #define Arq "x64"
#endif
#if Arq == "x86"
  #define Dist Raiz + "\build\windows32\dist"
#else
  #define Dist Raiz + "\build\windows\dist"
#endif

[Setup]
AppId={{6E2A4C1D-8B3F-4E7A-9C21-5D0F3A7B9E44}
AppName=REDcania
AppVersion={#Version}
AppVerName=REDcania {#Version} ({#Arq})
AppPublisher=eltender1227
AppPublisherURL=https://eltender1227.github.io/REDcania/
AppSupportURL=https://github.com/eltender1227/REDcania/issues
AppUpdatesURL=https://github.com/eltender1227/REDcania/releases
DefaultDirName={autopf}\REDcania
DefaultGroupName=REDcania
DisableProgramGroupPage=yes
; Inno la oculta por defecto: asi la imagen de la caja sale al empezar y al terminar
DisableWelcomePage=no
DisableDirPage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
#if Arq == "x64"
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
OutputDir={#SourcePath}salida
OutputBaseFilename=REDcania-{#Version}-windows-{#Arq}-instalador
SetupIconFile={#SourcePath}caja.ico
WizardImageFile={#SourcePath}imagen_grande.bmp
WizardSmallImageFile={#SourcePath}imagen_pequena.bmp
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
