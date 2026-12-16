; Atlas Installer Script

#define MyAppName "Atlas"

#ifndef MyAppVersion
  #define MyAppVersion ExecAndGetFirstLine("python", "-c ""import os, sys; sys.path.insert(0, os.path.abspath('../src')); from atlas.args import VERSION; print(VERSION)""", SourcePath)
#endif
#if MyAppVersion == ""
  #define MyAppVersion ExecAndGetFirstLine("py", "-3 -c ""import os, sys; sys.path.insert(0, os.path.abspath('../src')); from atlas.args import VERSION; print(VERSION)""", SourcePath)
#endif
#if MyAppVersion == ""
  #error "Could not resolve MyAppVersion from pyproject.toml; ensure Python 3.12+ is on PATH."
#endif

#define MyAppPublisher "JunimoByte"
#define MyAppURL "https://junimobyte.github.io/atlas-website/"

; Select the PyInstaller output and installer architecture from the file that
; actually exists in dist. Refuse an ambiguous directory rather than package
; the wrong architecture.
#ifexist "..\dist\Atlas-x64-Portable.exe"
  #ifexist "..\dist\Atlas-x32-Portable.exe"
    #error "Both x32 and x64 builds exist in dist. Keep only the release to package."
  #endif
  #define MyAppArch "x64"
  #define MyAppSourceExe "Atlas-x64-Portable.exe"
  #define MyAppExeName "Atlas-x64.exe"
  #define MyAppIs64Bit 1
#else
  #ifexist "..\dist\Atlas-x32-Portable.exe"
    #define MyAppArch "x32"
    #define MyAppSourceExe "Atlas-x32-Portable.exe"
    #define MyAppExeName "Atlas-x32.exe"
    #define MyAppIs64Bit 0
  #else
    #error "Build Atlas with pyinstaller main.spec before compiling the installer."
  #endif
#endif

[Setup]
AppId={{27AD91DA-5BAA-4318-AD23-53E47A279351}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}

; Installer icon
SetupIconFile=..\assets\icons\Icon.ico

; Prompt to close running Atlas before overwriting the executable
CloseApplications=yes

#if MyAppIs64Bit
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif

DisableProgramGroupPage=yes
PrivilegesRequired=lowest

OutputBaseFilename=Atlas-{#MyAppArch}-Setup
; Inno Setup creates this directory when it does not already exist.
OutputDir=..\dist
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppSourceExe}"; DestDir: "{app}"; DestName: "{#MyAppExeName}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
