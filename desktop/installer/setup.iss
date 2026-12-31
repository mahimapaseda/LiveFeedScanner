; From desktop/:  ISCC /DVersion=2.0.0-beta installer\setup.iss
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{5E0B7C1E-2B0D-4A5C-9E53-6B1B9C0E7A41}
AppName=LiveFeed Dashboard
AppVersion={#Version}
DefaultDirName={autopf}\LiveFeedDashboard
DefaultGroupName=LiveFeed Dashboard
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=LiveFeedDashboard-Setup-{#Version}
SetupIconFile=..\ui\icon.ico
UninstallDisplayIcon={app}\LiveFeedDashboard.exe
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
WizardStyle=modern

[Tasks]
Name: autostart; Description: "Start with Windows, full screen"
Name: desktopicon; Description: "Desktop icon"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\LiveFeedDashboard\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Dirs]
; Products, settings and history. Kept when the program is removed. Every user of this PC runs the same line.
Name: "{commonappdata}\LiveFeedScanner"; Permissions: users-modify; Flags: uninsneveruninstall; Check: IsAdminInstallMode

[Icons]
Name: "{group}\LiveFeed Dashboard"; Filename: "{app}\LiveFeedDashboard.exe"
Name: "{autodesktop}\LiveFeed Dashboard"; Filename: "{app}\LiveFeedDashboard.exe"; Tasks: desktopicon
Name: "{autostartup}\LiveFeed Dashboard"; Filename: "{app}\LiveFeedDashboard.exe"; Parameters: "--fullscreen"; Tasks: autostart

[Run]
Filename: "{app}\LiveFeedDashboard.exe"; Description: "Start LiveFeed Dashboard"; Flags: nowait postinstall skipifsilent

[Code]
function HasWebView: Boolean;
var
  Version: String;
  Key: String;
begin
  Key := 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result := RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\' + Key, 'pv', Version)
    or RegQueryStringValue(HKCU, 'Software\' + Key, 'pv', Version);
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  if not HasWebView then
    SuppressibleMsgBox('LiveFeed Dashboard needs the Microsoft Edge WebView2 Runtime, which this PC does not have. ' +
      'Install it from Microsoft (free), then start LiveFeed Dashboard.', mbInformation, MB_OK, IDOK);
end;
