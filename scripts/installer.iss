; Instalator (Inno Setup 7). Uruchamia go scripts\zbuduj_instalator.ps1, który podaje AppName, AppVer, Exe, Root, Out.
; Pełny instalator ma w środku także czytnik zdjęć (homr na procesor, folder Reader). -Small w skrypcie = bez niego.
; Bez uprawnień administratora: program trafia do profilu użytkownika. Nie rusza projektów w Dokumentach.
#ifndef AppName
  #error Uruchom scripts\zbuduj_instalator.ps1
#endif

[Setup]
AppId={{6E0B8B6A-3B0C-4B57-9C55-6B1F0A7E2D41}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher={#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Out}
#ifdef Reader
OutputBaseFilename={#AppName}-{#AppVer}-setup
#else
OutputBaseFilename={#AppName}-{#AppVer}-small-setup
#endif
; Program otwarty z ostatniego okna instalatora dziedziczyłby jego blokadę skrótów folderów, a czytnik zakłada taki skrót przy
; pobieraniu (błąd „os error 448”). Instalator nie ma praw administratora, więc blokada niczego tu nie chroni.
RedirectionGuard=no
SetupIconFile={#Root}\altextractor\app\theme\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto
#ifdef LicensePl
LicenseFile={#LicenseEn}
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
#ifdef LicensePl
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"; LicenseFile: "{#LicensePl}"
#else
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; aktualizacja: stare biblioteki programu nie mogą zostać obok nowych
Type: filesandordirs; Name: "{app}\_internal"
#ifdef Reader
Type: filesandordirs; Name: "{app}\tools\omr\homr"
Type: filesandordirs; Name: "{app}\tools\python"
#endif

[Files]
Source: "{#Exe}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Root}\docs\user_guide_pl.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#Root}\docs\user_guide_en.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#Root}\licenses\*"; DestDir: "{app}\licenses"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Root}\tools\lilypond\*"; DestDir: "{app}\tools\lilypond"; Excludes: "\share\doc\*,\share\man\*,\share\info\*"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Root}\tools\fluidsynth\*"; DestDir: "{app}\tools\fluidsynth"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Root}\tools\ffmpeg\bin\ffmpeg.exe"; DestDir: "{app}\tools\ffmpeg\bin"; Flags: ignoreversion
Source: "{#Root}\tools\soundfonts\MuseScore_General.sf3"; DestDir: "{app}\tools\soundfonts"; Flags: ignoreversion
Source: "{#Root}\tools\uv\uv.exe"; DestDir: "{app}\tools\uv"; Flags: ignoreversion
#ifdef Reader
; czytnik zdjęć (homr, AGPL-3.0, bez zmian) i jego Python
Source: "{#Reader}\omr\homr\*"; DestDir: "{app}\tools\omr\homr"; Excludes: "__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Reader}\python\cpython-3.12-windows-x86_64-none\*"; DestDir: "{app}\tools\python\cpython-3.12-windows-x86_64-none"; Excludes: "__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
; biblioteka Microsoftu, której czytnik potrzebuje, a czysty Windows jej nie ma
Source: "{#Exe}\_internal\PySide6\MSVCP140*.dll"; DestDir: "{app}\tools\python\cpython-3.12-windows-x86_64-none"; Flags: ignoreversion
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; silnik odczytu pobrany przez program (nie ma go na liście plików instalatora)
Type: filesandordirs; Name: "{app}\tools\omr"
Type: filesandordirs; Name: "{app}\tools\python"
Type: filesandordirs; Name: "{app}\tools\_cache"
Type: filesandordirs; Name: "{app}\tools\_tmp"
