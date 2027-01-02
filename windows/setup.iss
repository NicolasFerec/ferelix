#ifndef Arch
#define Arch "x64"
#endif
#ifndef Version
#define Version "0.0.0-alpha.1"
#endif
#define Bundle "versions\" + Version
#define Host Bundle + "\python\pythonw.exe"
#define Args "-I -B -m ferelix_host"
[Setup]
AppId=Ferelix.Server
AppName=Ferelix Server
AppPublisher=Ferelix
AppVersion={#Version}
DefaultDirName={autopf}\Ferelix
DisableDirPage=no
DisableProgramGroupPage=yes
MinVersion=10.0.22000
#if Arch == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
#endif
PrivilegesRequired=admin
AllowUNCPath=no
AllowNetworkDrive=no
SetupIconFile=Ferelix.ico
UninstallDisplayIcon={app}\{#Bundle}\Ferelix.ico
WizardStyle=modern
OutputDir=output
OutputBaseFilename=Ferelix-Server-{#Version}-win-{#Arch}
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no
#ifdef Signed
SignTool=ferelix
SignedUninstaller=yes
#endif
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
[CustomMessages]
en.Network=Network access
fr.Network=Accès au réseau
en.Help=Choose the web port and whether other devices on your private network can access Ferelix.
fr.Help=Choisissez le port web et autorisez les autres appareils de votre réseau privé à accéder à Ferelix.
en.Allow=Allow private network access after local administrator setup
fr.Allow=Autoriser le réseau privé après création locale du compte administrateur
en.Open=Open Ferelix
fr.Open=Ouvrir Ferelix
en.Purge=Also delete accounts, history, settings and cached data? Your media files will be kept.
fr.Purge=Supprimer aussi les comptes, historiques, réglages et caches ? Vos fichiers médias seront conservés.
en.Error=Could not start Ferelix. Check the port, active streams and service logs in ProgramData\Ferelix\logs.
fr.Error=Impossible de démarrer Ferelix. Vérifiez le port, les lectures et les journaux dans ProgramData\Ferelix\logs.
en.Invalid=Choose a port between 1024 and 65535.
fr.Invalid=Choisissez un port entre 1024 et 65535.
en.Unsafe=Choose a dedicated local folder under a protected directory such as Program Files.
fr.Unsafe=Choisissez un dossier local dédié dans un emplacement protégé comme Program Files.
[Files]
Source: "prepare.py"; Flags: dontcopy
; Keep the large runtimes in independent solid blocks for incremental updates.
Source: "cache\ffmpeg.marker"; Flags: dontcopy nocompression solidbreak
Source: "dist\ffmpeg\*"; DestDir: "{app}\versions\{#Version}\ffmpeg"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "cache\python.marker"; Flags: dontcopy nocompression solidbreak
Source: "dist\python\*"; DestDir: "{app}\versions\{#Version}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "cache\dotnet.marker"; Flags: dontcopy nocompression solidbreak
Source: "ferelix_host\*.py"; DestDir: "{app}\{#Bundle}\server\ferelix_host"; Flags: ignoreversion
Source: "sitecustomize.py"; DestDir: "{app}\{#Bundle}\server"; Flags: ignoreversion
Source: "Ferelix.ico"; DestDir: "{app}\{#Bundle}"; Flags: ignoreversion
Source: "cache\app.marker"; Flags: dontcopy nocompression solidbreak
Source: "dist\server\*"; DestDir: "{app}\versions\{#Version}\server"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\*"; DestDir: "{app}\versions\{#Version}"; Flags: ignoreversion
[UninstallDelete]
Type: files; Name: "{app}\install.lock"
Type: files; Name: "{app}\host-error.log"
Type: filesandordirs; Name: "{app}\updates"
[Icons]
Name: "{autoprograms}\Ferelix Server"; Filename: "{app}\{#Host}"; Parameters: "{#Args}"; IconFilename: "{app}\{#Bundle}\Ferelix.ico"
[Run]
Filename: "{app}\{#Host}"; Parameters: "{#Args}"; Description: "{cm:Open}"; Flags: postinstall nowait skipifsilent runasoriginaluser
[Code]
var Failure: Integer;
function GetCustomSetupExitCode: Integer;
begin
  Result := Failure;
end;

var
  Network: TInputQueryWizardPage;
  Allow: TNewCheckBox;
  Purge: Boolean;

procedure InitializeWizard;
var
  Port, Lan: Cardinal;
begin
  if not RegQueryDWordValue(HKLM, 'Software\Ferelix', 'Port', Port) then Port := 8659;
  if not RegQueryDWordValue(HKLM, 'Software\Ferelix', 'Lan', Lan) then Lan := 1;
  Network := CreateInputQueryPage(wpSelectDir, CustomMessage('Network'), '', CustomMessage('Help'));
  Network.Add('Port HTTP', False);
  Network.Values[0] := IntToStr(Port);
  Allow := TNewCheckBox.Create(Network);
  Allow.Parent := Network.Surface;
  Allow.Top := Network.Edits[0].Top + Network.Edits[0].Height + ScaleY(16);
  Allow.Width := Network.SurfaceWidth;
  Allow.Caption := CustomMessage('Allow');
  Allow.Checked := Lan = 1;
end;

function NextButtonClick(Page: Integer): Boolean;
var Port: Integer;
begin
  Result := True;
  if Page = Network.ID then begin
    Port := StrToIntDef(Network.Values[0], 0);
    Result := (Port >= 1024) and (Port <= 65535);
    if not Result then MsgBox(CustomMessage('Invalid'), mbError, MB_OK);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer; Runtime: String;
begin
  Result := '';
  // Extract the same embedded interpreter and wheels that Setup installs.
  // ExtractTemporaryFiles keeps the literal {app} prefix below the private temp dir.
  Runtime := '{app}\{#Bundle}\python';
  ExtractTemporaryFile('prepare.py');
  ExtractTemporaryFiles(Runtime + '\*');
  Runtime := ExpandConstant('{tmp}\') + Runtime;
  if not Exec(Runtime + '\python.exe', '-I -B "' + ExpandConstant('{tmp}\prepare.py') + '" "' +
    ExpandConstant('{app}') + '" "' + ExpandConstant('{commonappdata}\Ferelix') + '"',
    Runtime, SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := CustomMessage('Unsafe');
end;

procedure CurStepChanged(Step: TSetupStep);
var Code: Integer;
begin
  if Step = ssPostInstall then begin
    Failure := 1;
    if not Exec(ExpandConstant('{app}\{#Host}'), '{#Args} apply ' + IntToStr(StrToInt(Network.Values[0])) +
        ' ' + IntToStr(Ord(Allow.Checked)) + ' ' +
        IntToStr(Ord(ExpandConstant('{param:Preview|0}') = '1')), '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then begin
      if Code = 2 then Failure := 2;
      RaiseException(CustomMessage('Error'));
    end;
    // A missing cache only costs a full download on the next upgrade.
    if ForceDirectories(ExpandConstant('{app}\updates')) then
      FileCopy(ExpandConstant('{srcexe}'), ExpandConstant('{app}\updates\base.bin'), False);
    Failure := 0;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Code: Integer; Exe: String;
begin
  if Step = usUninstall then begin
    Purge := SuppressibleMsgBox(CustomMessage('Purge'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
    if RegQueryStringValue(HKLM, 'Software\Ferelix', 'Active', Exe) then
      if not Exec(Exe, '{#Args} uninstall', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
        RaiseException(CustomMessage('Error'));
  end;
  if (Step = usPostUninstall) and Purge then begin
    DeleteFile(ExpandConstant('{commonappdata}\Ferelix\database\ferelix.db'));
    DeleteFile(ExpandConstant('{commonappdata}\Ferelix\database\ferelix.db-shm'));
    DeleteFile(ExpandConstant('{commonappdata}\Ferelix\database\ferelix.db-wal'));
    DeleteFile(ExpandConstant('{commonappdata}\Ferelix\backups\pre-update.db'));
    DelTree(ExpandConstant('{commonappdata}\Ferelix\config'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Ferelix\images'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Ferelix\logs'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Ferelix\metadata'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Ferelix\thumbnails'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Ferelix\transcode'), True, True, True);
  end;
end;
