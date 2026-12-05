; Installer for the native Lighthouse client on Windows (Inno Setup 6).
; Build:  iscc /DAppVersion=0.7.1 /DSourceDir=C:\path\to\Lighthouse-native-win64 /DOutDir=C:\out Lighthouse.iss
; Asks at start whether to install for all users (Program Files, administrator) or only for the current user.
; Silent installs: /ALLUSERS or /CURRENTUSER.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\Lighthouse-native-win64"
#endif
#ifndef OutDir
  #define OutDir "."
#endif

[Setup]
AppId={{6B0F3C1E-4C61-4F3B-9A52-1D6E0A9C7B31}
AppName=Lighthouse
AppVersion={#AppVersion}
AppVerName=Lighthouse {#AppVersion}
AppPublisher=Lighthouse
AppPublisherURL=https://github.com/douggreenak/Lighthouse
AppSupportURL=https://github.com/douggreenak/Lighthouse/issues
AppUpdatesURL=https://github.com/douggreenak/Lighthouse/releases
DefaultDirName={autopf}\Lighthouse
DefaultGroupName=Lighthouse
PrivilegesRequired=lowest
; the first page asks: install for all users (needs administrator) or just for me
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\Lighthouse.exe
UninstallDisplayName=Lighthouse
SetupIconFile=Lighthouse.App\Lighthouse.ico
OutputDir={#OutDir}
OutputBaseFilename=Lighthouse-{#AppVersion}-win64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Lighthouse"; Filename: "{app}\Lighthouse.exe"
Name: "{autodesktop}\Lighthouse"; Filename: "{app}\Lighthouse.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Lighthouse.exe"; Description: "Start Lighthouse"; Flags: nowait postinstall skipifsilent
