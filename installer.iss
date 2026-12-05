; 매출 전표기 설치 프로그램 (Inno Setup 6). .github/workflows/build-windows.yml 이 만들어요.
; 집에서 만들 때: build_fast.bat 으로 dist\SalesSlip\ (폴더형) 를 만든 뒤
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Version must match version_info.txt (tests/test_installer.py checks it).
#define AppVer "1.1.0"

[Setup]
AppId={{6C2F4E1A-8B3D-4F7A-9E25-5A1D0C7B3E94}
AppName=매출 전표기
AppVersion={#AppVer}
AppVerName=매출 전표기 {#AppVer}
AppPublisher=Jinix
AppCopyright=© 2026 Jinix
VersionInfoCompany=Jinix
VersionInfoDescription=매출 전표기 설치
VersionInfoProductName=매출 전표기
VersionInfoVersion={#AppVer}.0
; No administrator needed (school PCs): installs for this user in
; %LOCALAPPDATA%\Programs\SalesSlip, where the app may write its data folder.
PrivilegesRequired=lowest
DefaultDirName={autopf}\SalesSlip
DefaultGroupName=매출 전표기
DisableProgramGroupPage=yes
UninstallDisplayName=매출 전표기
UninstallDisplayIcon={app}\SalesSlip.exe
SetupIconFile=assets\icon.ico
OutputDir=dist
OutputBaseFilename=SalesSlip_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
#ifdef KOREAN
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로 가기 만들기"; GroupDescription: "바로 가기:"

[Files]
; Folder build (PyInstaller --onedir): starts much faster than the one-file exe
; on slow eMMC laptops, because nothing is unpacked at every start.
Source: "dist\SalesSlip\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Basic ad pictures for the customer screen, copied only on the first install
; (when the ads folder does not exist yet). They can be deleted in that folder
; and a later update never puts them back. Kept on uninstall like the sales data.
Source: "assets\ads\*"; DestDir: "{app}\data\ads"; Flags: onlyifdoesntexist uninsneveruninstall; Check: FirstAds
; "the basic ads were put in" mark (app/ui/customer.py BASIC_MARK): ads deleted before the first start stay deleted
Source: "assets\ads_basic_v2.txt"; DestDir: "{app}\data"; Flags: onlyifdoesntexist uninsneveruninstall; Check: FirstAds

[Icons]
Name: "{autoprograms}\매출 전표기"; Filename: "{app}\SalesSlip.exe"
Name: "{autodesktop}\매출 전표기"; Filename: "{app}\SalesSlip.exe"; Tasks: desktopicon
Name: "{autoprograms}\매출 전표기 광고 사진 폴더"; Filename: "{app}\data\ads"

[Run]
Filename: "{app}\SalesSlip.exe"; Description: "매출 전표기 바로 실행하기"; Flags: nowait postinstall skipifsilent
; Update from inside the program (/UPDATE=1, silent): start the new version again.
; No postinstall flag, so it also runs when Setup is silent.
Filename: "{app}\SalesSlip.exe"; Parameters: "--updated"; Flags: nowait; Check: IsUpdate

; The data folder ({app}\data: sales, backups) is made by the app, so the
; uninstaller leaves it alone and no sale is ever lost.

[Code]
var
  AdsExisted: Boolean;

const
  RunningMutex = 'SalesSlip_Running_6C2F4E1A';   { app/updater.py MUTEX }

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function InitializeSetup: Boolean;
var
  Waited: Integer;
begin
  { started by the program's [업데이트 하기]: wait (max 60 s) until it has closed }
  if IsUpdate then
  begin
    Waited := 0;
    while CheckForMutexes(RunningMutex) and (Waited < 60000) do
    begin
      Sleep(500);
      Waited := Waited + 500;
    end;
  end;
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { just before the files are copied: was there an ads folder already? }
  if CurStep = ssInstall then
    AdsExisted := DirExists(ExpandConstant('{app}\data\ads'));
end;

function FirstAds: Boolean;
begin
  Result := not AdsExisted;
end;
