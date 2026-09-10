#ifndef AppVersion
  #error AppVersion must come from src/models.py
#endif

[Setup]
AppId={{7866DC25-391C-4B55-AC64-735139C652D8}
AppName=Project Manage Local
AppVersion={#AppVersion}
AppPublisher=imbingo
DefaultDirName={localappdata}\Programs\ProjectManageLocal
DefaultGroupName=Project Manage Local
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename={#ArtifactName}_Setup
SetupIconFile=assets\project_manage.ico
UninstallDisplayIcon={app}\ProjectManageLocal.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
AppMutex=imbingo.ProjectManageLocal

[Files]
Source: "dist\{#ArtifactName}.exe"; DestDir: "{app}"; DestName: "ProjectManageLocal.exe"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\Project Manage Local"; Filename: "{app}\ProjectManageLocal.exe"; IconFilename: "{app}\ProjectManageLocal.exe"
Name: "{group}\Project Manage Local"; Filename: "{app}\ProjectManageLocal.exe"; IconFilename: "{app}\ProjectManageLocal.exe"

[Run]
Filename: "{app}\ProjectManageLocal.exe"; Description: "Start Project Manage Local"; Flags: nowait postinstall skipifsilent

[Code]
procedure RegisterExtraCloseApplicationsResources;
begin
  RegisterExtraCloseApplicationsResource(False, ExpandConstant('{localappdata}\Programs\Project_Manage_LocalV3.6.1\Project_Manage_LocalV3.6.1.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Link: String;
  Shell, Shortcut: Variant;
begin
  if (CurStep = ssPostInstall) and
     (CompareText(ExpandConstant('{app}'), ExpandConstant('{localappdata}\Programs\ProjectManageLocal')) = 0) then begin
    // Remove only the supported legacy shortcut with its exact expected target.
    Link := ExpandConstant('{autodesktop}\Project Manage Local V3.6.1.lnk');
    if FileExists(Link) then begin
      Shell := CreateOleObject('WScript.Shell');
      Shortcut := Shell.CreateShortcut(Link);
      if CompareText(Shortcut.TargetPath, ExpandConstant('{localappdata}\Programs\Project_Manage_LocalV3.6.1\Project_Manage_LocalV3.6.1.exe')) = 0 then
        DeleteFile(Link);
    end;
  end;
end;
