#ifndef BundleDir
  #error Supply BundleDir using build.py.
#endif
#ifndef AppVersion
  #error Supply AppVersion using build.py.
#endif

[Setup]
AppId=local.localshift.windows
AppName=LocalShift
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\LocalShift
DefaultGroupName=LocalShift
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
SetupIconFile=..\..\assets\LocalShift.ico
UninstallDisplayIcon={app}\LocalShift.exe
OutputBaseFilename=LocalShift-{#AppVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\LocalShift"; Filename: "{app}\LocalShift.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\LocalShift"; Filename: "{app}\LocalShift.exe"; WorkingDir: "{app}"; Tasks: desktopicon
