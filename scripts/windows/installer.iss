[Setup]
AppId={{B31ABF4F-C8FF-417E-87DB-265888D72165}
AppName={APP_DISP_NAME}
AppVersion={APP_VERSION}
AppVerName={APP_NAME}
AppPublisher={APP_AUTHOR}
AppPublisherURL={APP_URL}
WizardStyle=classic
DefaultDirName={autopf}\{APP_NAME}
DefaultGroupName={APP_DISP_NAME}
UninstallDisplayIcon={app}\{APP_NAME}.exe
Compression=lzma2
LZMAUseSeparateProcess=yes
SolidCompression=yes
ShowLanguageDialog=no
VersionInfoVersion={APP_VERSION_NUMERIC}
VersionInfoCompany={APP_AUTHOR}
VersionInfoCopyright=(c) 2021 {APP_AUTHOR}
VersionInfoProductName={APP_DISP_NAME}
VersionInfoProductVersion={APP_VERSION_NUMERIC}
VersionInfoProductTextVersion={APP_VERSION}
ArchitecturesAllowed={INNO_ARCH}
ArchitecturesInstallIn64BitMode={INNO_ARCH}
SourceDir={APP_SRC}
ChangesAssociations=yes
; Qt's own: Windows 10 1809
MinVersion=10.0.17763

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

; What the version before had and this one may not: an old package's metadata is
; read as if it were this one's. Never {app} itself, which can hold portable_data.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\libVLC"
Type: filesandordirs; Name: "{app}\libmpv"

[Files]
; ignoreversion: without it a file whose version is the installed one's is left as
; it was. GridPlayer.exe, all of the app's code in it, says only X.Y.Z, and
; libmpv-2.dll says 2.0.0.0 whatever it is.
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion;

[Icons]
Name: "{group}\{APP_DISP_NAME}"; Filename: "{app}\{APP_NAME}.exe"; AppUserModelID: "{APP_ID}"
Name: "{group}\{cm:UninstallProgram,{APP_NAME}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{APP_DISP_NAME}"; Filename: "{app}\{APP_NAME}.exe"; AppUserModelID: "{APP_ID}"; Tasks: desktopicon

[Run]
Filename: "{app}\{APP_NAME}.exe"; Flags: nowait postinstall skipifsilent 64bit; Description: "{cm:LaunchProgram,{APP_NAME}}"

[Registry]
{APP_FILE_ASSOCIATIONS}
Root: HKCR; SubKey: "Local Settings\Software\Microsoft\Windows\Shell\MuiCache"; ValueType: string; ValueName: "{app}\{APP_NAME}.exe.FriendlyAppName"; ValueData: "{APP_DISP_NAME}"; Flags: uninsdeletevalue
Root: HKCR; SubKey: "Local Settings\Software\Microsoft\Windows\Shell\MuiCache"; ValueType: string; ValueName: "{app}\{APP_NAME}.exe.ApplicationCompany"; ValueData: "{APP_AUTHOR}"; Flags: uninsdeletevalue
