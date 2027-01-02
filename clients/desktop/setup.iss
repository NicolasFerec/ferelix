#define Version GetEnv("VERSION")
#define Arch GetEnv("DESKTOP_ARCH")
[Setup]
AppId=FerelixDesktop
AppName=Ferelix Desktop
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\Ferelix Desktop
PrivilegesRequired=lowest
#if Arch == "arm64"
ArchitecturesAllowed=arm64
#else
ArchitecturesAllowed=x64compatible
#endif
Compression=lzma2/fast
SolidCompression=yes
OutputDir=dist
OutputBaseFilename=Ferelix-Desktop-{#Version}-{#Arch}
SetupIconFile=..\..\windows\Ferelix.ico
UninstallDisplayIcon={app}\Ferelix.exe
CloseApplications=yes
[Files]
Source: "dist\decoder.marker"; Flags: dontcopy nocompression solidbreak
Source: "libmpv-2.dll"; DestDir: "{app}"; Flags: ignoreversion
#if Arch == "x64"
Source: "libmpv-v3.dll"; DestDir: "{app}"; Flags: ignoreversion
#endif
Source: "dist\host.marker"; Flags: dontcopy nocompression solidbreak
Source: "src-tauri\target\release\ferelix-desktop.exe"; DestDir: "{app}"; DestName: "Ferelix.exe"; Flags: ignoreversion
Source: "dist\updates.der"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\ui.marker"; Flags: dontcopy nocompression solidbreak
Source: "dist\version.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "ui\*"; DestDir: "{app}\ui"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{userprograms}\Ferelix Desktop"; Filename: "{app}\Ferelix.exe"
[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    FileCopy(ExpandConstant('{srcexe}'), ExpandConstant('{app}\base.bin'), False);
end;
[UninstallDelete]
Type: files; Name: "{app}\base.bin"
