; Windows installer (per user, no administrator rights needed).
; Build:  ISCC /DAppVersion=1.0.0 packaging\installer.iss
; Installing over an older version closes it, uninstalls it in view, and keeps papers and settings.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define Exe "arXiv to you.exe"
#define Id "6B0A4B7E-3C0B-4B52-9D0F-7C1D0E5B2A61"
[Setup]
AppId={{{#Id}}
AppName=arXiv to you
AppVersion={#AppVersion}
AppPublisher=Yulun Li
AppPublisherURL=https://github.com/yunyu97/arxiv-to-you
DefaultDirName={autopf}\arXiv to you
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=lowest
OutputDir=..\installer
OutputBaseFilename=arXivToYou-windows-setup
SetupIconFile=..\arxivtoyou\assets\icon.ico
UninstallDisplayIcon={app}\{#Exe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[Files]
Source: "..\dist\arXiv to you\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\arXiv to you"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\arXiv to you"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Exe}"; Description: "Open arXiv to you"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  AppKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#Id}}_is1';
var
  Page: TOutputProgressWizardPage;
  OldVersion, OldFolder, OldUninstaller, Startup, Removed: String;

procedure FindOld;
begin
  OldVersion := ''; OldFolder := ''; OldUninstaller := '';
  if RegQueryStringValue(HKCU, AppKey, 'UninstallString', OldUninstaller) then begin
    OldUninstaller := RemoveQuotes(OldUninstaller);
    if not RegQueryStringValue(HKCU, AppKey, 'DisplayVersion', OldVersion) then OldVersion := '(unknown)';
    RegQueryStringValue(HKCU, AppKey, 'InstallLocation', OldFolder);
  end;
  if not RegQueryStringValue(HKCU, RunKey, 'arXiv to you', Startup) then Startup := '';
end;

{ A single-file copy that starts with Windows from somewhere outside the installed folder. }
function PortableCopy: String;
var
  P: Integer;
begin
  Result := Startup;
  P := Pos('.exe', Lowercase(Result));
  if P = 0 then Result := '' else Result := RemoveQuotes(Copy(Result, 1, P + 3) + '"');
  if (Result <> '') and (Result[1] = '"') then Delete(Result, 1, 1);
  if (CompareText(ExtractFileName(Result), '{#Exe}') <> 0) or not FileExists(Result) or
     (CompareText(ExtractFileDir(Result), RemoveBackslash(OldFolder)) = 0) or
     (CompareText(ExtractFileDir(Result), RemoveBackslash(ExpandConstant('{app}'))) = 0) then Result := '';
end;

procedure InitializeWizard;
begin
  FindOld;
  Page := CreateOutputProgressPage('Removing the older version',
    'The older arXiv to you is uninstalled before the new one is installed. Your papers and settings are kept.');
end;

function UpdateReadyMemo(Space, NewLine, UserInfo, Dir, SetupType, Components, Group, Tasks: String): String;
begin
  Result := '';
  if OldUninstaller <> '' then
    Result := 'Older version to uninstall first:' + NewLine + Space + 'arXiv to you ' + OldVersion + NewLine +
      Space + 'Your papers and settings are kept.' + NewLine + NewLine;
  Result := Result + 'New version to install:' + NewLine + Space + 'arXiv to you {#AppVersion}' + NewLine + NewLine + Dir;
  if Tasks <> '' then Result := Result + NewLine + NewLine + Tasks;
end;

procedure Step(Text, Detail: String; Position: Integer);
begin
  Log(Text + ' ' + Detail);
  Page.SetText(Text, Detail);
  Page.SetProgress(Position, 4);
  if not WizardSilent then Sleep(700);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code, I: Integer;
  Portable, Mode: String;
begin
  Result := '';
  FindOld;
  Portable := PortableCopy;
  if (OldUninstaller = '') and (Portable = '') then begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#Exe}"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    exit;
  end;
  Page.Show;
  try
    Step('Closing the older arXiv to you…', '', 1);
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#Exe}"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(500);
    if OldUninstaller <> '' then begin
      Step('Uninstalling version ' + OldVersion + '…', OldFolder, 2);
      if FileExists(OldUninstaller) then begin
        { /SILENT shows the uninstaller's own progress window }
        if WizardSilent then Mode := '/VERYSILENT' else Mode := '/SILENT';
        if not Exec(OldUninstaller, Mode + ' /SUPPRESSMSGBOXES /NORESTART', '', SW_SHOW, ewWaitUntilTerminated, Code) then
          Code := -1;
        for I := 1 to 60 do begin
          if not RegKeyExists(HKCU, AppKey) and not FileExists(AddBackslash(OldFolder) + '{#Exe}') and
             not FileExists(OldUninstaller) then break;
          Sleep(500);
        end;
        if RegKeyExists(HKCU, AppKey) or FileExists(AddBackslash(OldFolder) + '{#Exe}') then begin
          Result := 'Version ' + OldVersion + ' could not be uninstalled. Remove it under Settings > Apps > Installed apps, then run this again.';
          exit;
        end;
      end;
      Removed := 'Version ' + OldVersion + ' was uninstalled first. ';
    end;
    if Portable <> '' then
      if SuppressibleMsgBox('There is also an older single-file copy of arXiv to you here:' + #13#10#13#10 + Portable + #13#10#13#10 +
         'Delete it? Your papers and settings are kept either way.', mbConfirmation, MB_YESNO, IDNO) = IDYES then begin
        Step('Deleting the older single-file copy…', Portable, 3);
        if DeleteFile(Portable) then Removed := Removed + 'The older single-file copy was deleted. ';
      end;
    Step('The older version is gone. Your papers and settings were kept.', '', 4);
    if not WizardSilent then Sleep(900);
  finally
    Page.Hide;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { uninstalling also removed "start with the computer"; put it back, pointing at the new version }
  if (CurStep = ssPostInstall) and (Startup <> '') then
    RegWriteStringValue(HKCU, RunKey, 'arXiv to you', '"' + ExpandConstant('{app}\{#Exe}') + '" --background');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and (Removed <> '') then
    WizardForm.FinishedLabel.Caption := 'arXiv to you {#AppVersion} is installed.' + #13#10#13#10 + Removed +
      'Your papers and settings were kept.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
begin
  if CurUninstallStep = usUninstall then begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#Exe}"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    RegDeleteValue(HKCU, RunKey, 'arXiv to you');
  end;
end;
