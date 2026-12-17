#define MyAppName "TypingContext"
#define MyAppVersion "0.7.4"
#define MyAppPublisher "TypingContext"
#define MyAppExeName "TypingContext.exe"

[Setup]
AppId={{5A08D20B-76C8-4F26-91F1-44C8190D74E9}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\TypingContext
DefaultGroupName=TypingContext
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no
OutputDir=dist
OutputBaseFilename=TypingContext-Setup-0.7.4
SetupIconFile=assets\typing_context.ico
UninstallDisplayIcon={app}\TypingContext.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{userstartmenu}\Programs\Layout Keeper"
Type: files; Name: "{autodesktop}\Layout Keeper.lnk"
Type: files; Name: "{app}\LayoutKeeper.exe"

[Files]
Source: "dist\TypingContext.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\TypingContext"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\TypingContext"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,TypingContext}"; Flags: nowait postinstall skipifsilent
