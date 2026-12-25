; Windows x64 online installer for the accepted Studio 1.1 payload.
[Setup]
AppId=AutoDriveStudioR1
AppName=AutoDrive R1 Studio
AppVersion=1.1
DefaultDirName={localappdata}\AutoDriveStudio
DefaultGroupName=AutoDrive R1 Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=AutoDrive_Studio_R1_1_Windows_Setup
Compression=lzma2
SolidCompression=yes
Uninstallable=yes
[Files]
Source: "payload\AutoDrive_R1_Studio\*"; DestDir: "{app}\AutoDrive_R1_Studio"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "AutoDriveStudio.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\AutoDrive R1 Studio"; Filename: "{app}\AutoDriveStudio.exe"
Name: "{autodesktop}\AutoDrive R1 Studio"; Filename: "{app}\AutoDriveStudio.exe"
[Run]
Filename: "{app}\AutoDriveStudio.exe"; Description: "Launch AutoDrive R1 Studio (first launch downloads dependencies)"; Flags: nowait postinstall skipifsilent
